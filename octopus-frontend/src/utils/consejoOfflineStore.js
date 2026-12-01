/**
 * Almacén IndexedDB offline-first del Consejo de Evaluación Digital (Fase F6 + AUD-04/AUD-05).
 *
 * Seguridad y aislamiento:
 * - Nunca almacena tokens JWT ni credenciales sensibles.
 * - Todas las claves están aisladas por `userId` (y `sedeId` cuando aplica).
 * - Sin fallbacks hardcodeados de sede ('0'/'1'): busca por índice `userId + councilId`.
 * - Caducidad automática (TTL 24h) y purga explícita en AuthContext.logout().
 */

const DB_NAME = 'octopus_consejo_offline_v2';
const DB_VERSION = 1;
const STORE_INDEX = 'councils_index';
const STORE_SNAPSHOTS = 'snapshots';
const STORE_OUTBOX = 'outbox';
const TTL_MS = 24 * 60 * 60 * 1000;

function abrirDb() {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('IndexedDB no está disponible en este navegador.'));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_INDEX)) {
        db.createObjectStore(STORE_INDEX, { keyPath: 'key' });
      }
      if (!db.objectStoreNames.contains(STORE_SNAPSHOTS)) {
        const snapStore = db.createObjectStore(STORE_SNAPSHOTS, { keyPath: 'key' });
        snapStore.createIndex('user_council', ['userId', 'councilId'], { unique: false });
      }
      if (!db.objectStoreNames.contains(STORE_OUTBOX)) {
        const outStore = db.createObjectStore(STORE_OUTBOX, { keyPath: 'idempotency_key' });
        outStore.createIndex('user_council', ['userId', 'councilId'], { unique: false });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export function generarIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `op-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/** Índice mínimo de consejos autorizados para hidratación tras reload completamente offline (AUD-04). */
export async function guardarIndiceConsejosLocal({ userId, consejos, activoId = null }) {
  try {
    const db = await abrirDb();
    const uid = String(userId || 'anon');
    const tx = db.transaction(STORE_INDEX, 'readwrite');
    tx.objectStore(STORE_INDEX).put({
      key: `idx:${uid}`,
      userId: uid,
      consejos: Array.isArray(consejos) ? consejos : [],
      activoId: activoId ?? consejos?.[0]?.id ?? null,
      guardado_en: Date.now(),
      expira_en: Date.now() + TTL_MS,
    });
    return new Promise((resolve) => {
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
    });
  } catch {
    return false;
  }
}

export async function leerIndiceConsejosLocal({ userId }) {
  try {
    const db = await abrirDb();
    const uid = String(userId || 'anon');
    const tx = db.transaction(STORE_INDEX, 'readonly');
    const req = tx.objectStore(STORE_INDEX).get(`idx:${uid}`);
    return new Promise((resolve) => {
      req.onsuccess = () => {
        const rec = req.result;
        if (!rec || rec.expira_en < Date.now()) {
          resolve(null);
          return;
        }
        resolve(rec);
      };
      req.onerror = () => resolve(null);
    });
  } catch {
    return null;
  }
}

export async function guardarSnapshotLocal({ userId, sedeId, councilId, matriz }) {
  try {
    const db = await abrirDb();
    const uid = String(userId || 'anon');
    const cid = Number(councilId);
    const tx = db.transaction(STORE_SNAPSHOTS, 'readwrite');
    tx.objectStore(STORE_SNAPSHOTS).put({
      key: `${uid}:${cid}`,
      userId: uid,
      sedeId: String(sedeId ?? ''),
      councilId: cid,
      matriz,
      guardado_en: Date.now(),
      expira_en: Date.now() + TTL_MS,
    });
    return new Promise((resolve) => {
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
    });
  } catch {
    return false;
  }
}

/** Busca el snapshot por (userId, councilId) sin depender de sedes hardcodeadas (AUD-05). */
export async function leerSnapshotLocal({ userId, councilId }) {
  try {
    const db = await abrirDb();
    const uid = String(userId || 'anon');
    const cid = Number(councilId);
    const tx = db.transaction(STORE_SNAPSHOTS, 'readonly');
    const req = tx.objectStore(STORE_SNAPSHOTS).get(`${uid}:${cid}`);
    return new Promise((resolve) => {
      req.onsuccess = () => {
        const record = req.result;
        if (!record || record.expira_en < Date.now()) {
          resolve(null);
          return;
        }
        resolve(record);
      };
      req.onerror = () => resolve(null);
    });
  } catch {
    return null;
  }
}

export async function encolarOperacionOffline({ userId, sedeId, councilId, tipo, payload, baseVersion, resumen = '' }) {
  if (sedeId === null || sedeId === undefined || String(sedeId).trim() === '') {
    throw new Error('No se puede encolar una operación offline sin una sede válida.');
  }
  const db = await abrirDb();
  const uid = String(userId || 'anon');
  const cid = Number(councilId);
  const registro = {
    idempotency_key: generarIdempotencyKey(),
    userId: uid,
    sedeId: String(sedeId ?? ''),
    councilId: cid,
    tipo,
    payload,
    resumen,
    base_version: baseVersion ?? null,
    estado: 'pendiente',
    detalle: '',
    intentos: 0,
    creado_en: Date.now(),
    expira_en: Date.now() + TTL_MS,
  };
  const tx = db.transaction(STORE_OUTBOX, 'readwrite');
  tx.objectStore(STORE_OUTBOX).put(registro);
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve(registro);
    tx.onerror = () => reject(tx.error);
  });
}

export async function listarOutbox({ userId, councilId }) {
  try {
    const db = await abrirDb();
    const uid = String(userId || 'anon');
    const cid = Number(councilId);
    const tx = db.transaction(STORE_OUTBOX, 'readonly');
    const index = tx.objectStore(STORE_OUTBOX).index('user_council');
    const req = index.getAll([uid, cid]);
    return new Promise((resolve) => {
      req.onsuccess = () => {
        const ahora = Date.now();
        const items = (req.result || []).filter((i) => i.expira_en > ahora);
        items.sort((a, b) => a.creado_en - b.creado_en);
        resolve(items);
      };
      req.onerror = () => resolve([]);
    });
  } catch {
    return [];
  }
}

export async function eliminarOperacionOutbox(idempotencyKey) {
  try {
    const db = await abrirDb();
    const tx = db.transaction(STORE_OUTBOX, 'readwrite');
    tx.objectStore(STORE_OUTBOX).delete(idempotencyKey);
    return new Promise((resolve) => {
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
    });
  } catch {
    return false;
  }
}

export async function actualizarEstadoOutbox(idempotencyKey, { estado, detalle = '', baseVersion }) {
  try {
    const db = await abrirDb();
    const tx = db.transaction(STORE_OUTBOX, 'readwrite');
    const store = tx.objectStore(STORE_OUTBOX);
    const getReq = store.get(idempotencyKey);
    return new Promise((resolve) => {
      getReq.onsuccess = () => {
        const rec = getReq.result;
        if (!rec) {
          resolve(false);
          return;
        }
        rec.estado = estado;
        rec.detalle = detalle;
        if (baseVersion !== undefined) rec.base_version = baseVersion;
        rec.intentos = (rec.intentos || 0) + 1;
        store.put(rec);
      };
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
    });
  } catch {
    return false;
  }
}

export async function contarPendientesOfflineUsuario(userId) {
  try {
    const db = await abrirDb();
    const uid = String(userId || 'anon');
    const ahora = Date.now();
    const tx = db.transaction(STORE_OUTBOX, 'readonly');
    const req = tx.objectStore(STORE_OUTBOX).getAll();
    return new Promise((resolve) => {
      req.onsuccess = () => {
        const count = (req.result || []).filter(
          (i) => i.userId === uid && i.expira_en > ahora,
        ).length;
        resolve(count);
      };
      req.onerror = () => resolve(0);
    });
  } catch {
    return 0;
  }
}

export async function purgarDatosUsuarioOffline(userId = null) {
  try {
    const db = await abrirDb();
    const uid = userId ? String(userId) : null;
    const tx = db.transaction([STORE_INDEX, STORE_SNAPSHOTS, STORE_OUTBOX], 'readwrite');
    for (const storeName of [STORE_INDEX, STORE_SNAPSHOTS, STORE_OUTBOX]) {
      const store = tx.objectStore(storeName);
      if (!uid) {
        store.clear();
      } else {
        const req = store.openCursor();
        req.onsuccess = () => {
          const cursor = req.result;
          if (!cursor) return;
          if (cursor.value?.userId === uid) {
            cursor.delete();
          }
          cursor.continue();
        };
      }
    }
    return new Promise((resolve) => {
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
    });
  } catch {
    return false;
  }
}
