#!/bin/bash
set -e

# Parametrizable para reusar este mismo script en un ambiente de staging:
#   REPO=/var/www/octopus-staging SERVICE=octopus-staging BRANCH=mi-rama ./deploy.sh
# Sin overrides, se comporta exactamente igual que antes (producción: rama
# main, REPO/SERVICE de producción). Ver STAGING.md para el diseño completo
# de aislamiento (BD, Redis, media, dominio, systemd, SMTP/Drive de prueba).
PROD_REPO_DEFAULT="/var/www/octopus"
PROD_SERVICE_DEFAULT="octopus"
REPO="${REPO:-$PROD_REPO_DEFAULT}"
SERVICE="${SERVICE:-$PROD_SERVICE_DEFAULT}"
BRANCH="${BRANCH:-main}"
BACKEND="$REPO/octopus-api"
FRONTEND="$REPO/octopus-frontend"
FRONTEND_BUILD="$FRONTEND/dist-build"
VENV="$BACKEND/venv/bin"

# ── Guardas de aislamiento staging/producción ─────────────────────
# Evita el error clásico de "olvidé pasar una de las dos variables" que
# terminaría reiniciando el servicio de producción con el checkout de
# staging, o viceversa. REPO y SERVICE deben estar de acuerdo: los dos
# apuntando a staging, o los dos a producción — nunca uno de cada uno.
repo_es_staging=false
service_es_staging=false
case "$REPO" in *staging*) repo_es_staging=true ;; esac
case "$SERVICE" in *staging*) service_es_staging=true ;; esac
if [ "$repo_es_staging" != "$service_es_staging" ]; then
    echo "✗ ERROR: REPO ($REPO) y SERVICE ($SERVICE) no coinciden en ambiente."
    echo "  Deben ser ambos de staging (contener 'staging') o ambos de producción."
    exit 1
fi
# Desplegar una rama distinta de main SOLO está permitido contra un destino
# identificado explícitamente como staging. No basta con que REPO/SERVICE no
# sean los valores por defecto: un nombre alternativo de producción no debe
# convertirse en escape accidental de esta guarda.
if [ "$BRANCH" != "main" ] && [ "$repo_es_staging" != true ]; then
    echo "✗ ERROR: BRANCH=$BRANCH solo puede desplegarse con REPO/SERVICE de staging."
    echo "  Usa nombres que contengan 'staging', p. ej. REPO=/var/www/octopus-staging SERVICE=octopus-staging."
    exit 1
fi

verificar_servicio_activo() {
    local servicio="$1"
    local etiqueta="$2"
    if sudo systemctl is-active --quiet "$servicio"; then
        echo "   ✓ $etiqueta activo"
    else
        echo "   ✗ ERROR: $etiqueta no arrancó" >&2
        exit 1
    fi
}

echo "═══════════════════════════════════════"
echo "  OCTOPUS — Deploy $(date '+%Y-%m-%d %H:%M:%S') [$SERVICE] rama:$BRANCH"
echo "═══════════════════════════════════════"

# ── 1. Git pull ──────────────────────────────────────────────────
echo ""
echo "▶ Actualizando código (rama $BRANCH)..."
cd "$REPO"
# Un servidor puede quedar en HEAD detached o en una rama anterior después de
# una intervención manual. Seleccionar la rama solicitada evita que `pull`
# actualice un checkout distinto de main sin que el deploy lo advierta.
git fetch origin "$BRANCH"
if git show-ref --verify --quiet "refs/heads/$BRANCH"; then
    git switch "$BRANCH"
else
    git switch --track -c "$BRANCH" "origin/$BRANCH"
fi
git pull --ff-only origin "$BRANCH"

# ── 1b. Frontend y sitio — build ANTES de tocar la base de datos ──
# Si el build falla, el deploy se detiene sin migraciones a medias. Y si una
# migración falla después, el frontend nuevo ya está compilado (antes un fallo
# de migración dejaba servido el dist/ viejo, sin los módulos nuevos).
echo ""
echo "▶ Instalando dependencias Node..."
cd "$FRONTEND"
npm ci --silent

echo "▶ Compilando frontend..."
# Nunca compilar dentro de dist/: Vite vacía outDir al comenzar y Nginx sirve
# esa carpeta en vivo. Eso dejaba ventanas donde los chunks no existían y,
# después del deploy, rompía pestañas abiertas que aún referenciaban el hash
# anterior. El build se prepara fuera del directorio publicado.
rm -rf "$FRONTEND_BUILD"
npm run build -- --outDir "$FRONTEND_BUILD"

# Comprobación de humo: el build debe incluir los módulos recientes. Se busca
# el texto de la sección del menú en los bundles; si falta, el dist/ no es el
# del código recién descargado (build viejo, caché o rama equivocada).
echo "▶ Verificando que el build incluya el módulo Auditoría Cantina..."
if ! grep -rqs "Auditoría Cantina" "$FRONTEND_BUILD/assets"; then
    echo "✗ ERROR: el build no contiene 'Auditoría Cantina'. Revisa la rama ($BRANCH) y el build." >&2
    exit 1
fi
echo "   ✓ Build verificado"

# El POS debe conservar dos destinos de cámara separados: códigos de barras
# para productos y QR para tarjetas prepago. Esta comprobación evita publicar
# un dist viejo aunque el `git pull` o la instalación se hayan completado.
echo "▶ Verificando lector móvil de Cantina..."
for texto in "Escanear producto con cámara" "Escanear tarjeta con cámara"; do
    if ! grep -rqs "$texto" "$FRONTEND_BUILD/assets"; then
        echo "✗ ERROR: el build no contiene '$texto'. Revisa la rama ($BRANCH) y el build." >&2
        exit 1
    fi
done
echo "   ✓ Lector móvil verificado"

# ── 2. Backend — dependencias y migraciones ──────────────────────
echo ""
echo "▶ Instalando dependencias Python..."
"$VENV/pip" install -r "$BACKEND/requirements.txt" --quiet

# Sin estas librerías el Web Push (portal de representantes) queda apagado en
# silencio: se verifica aquí para que un fallo de instalación no pase inadvertido.
echo "▶ Verificando librerías de notificaciones push..."
"$VENV/python" -c "import pywebpush, py_vapid, http_ece" || {
    echo "✗ pywebpush/py-vapid/http-ece no están instalados. Revisa el pip install (¿falta build-essential/python3-dev?)." >&2
    exit 1
}

# Genera el par VAPID en .env solo si faltan las dos claves (nunca sobrescribe
# uno existente: cambiarlo invalida las suscripciones push de todos).
echo "▶ Verificando claves VAPID del push..."
"$VENV/python" "$BACKEND/manage.py" generar_vapid

# Informe (no bloquea el deploy): dice si el push y los avisos están en condiciones de salir.
"$VENV/python" "$BACKEND/manage.py" diagnosticar_notificaciones || true

echo "▶ Verificando postgresql-client (pg_dump, requerido para el respaldo de BD)..."
if ! command -v pg_dump &> /dev/null; then
    sudo apt-get install -y postgresql-client
fi

echo "▶ Aplicando migraciones..."
"$VENV/python" "$BACKEND/manage.py" migrate --noinput

# `migrate` puede terminar sin error si se ejecutó contra otra configuración
# o si una app quedó fuera del despliegue. Bloquear el reinicio cuando Django
# todavía detecta migraciones pendientes evita servir código que espera columnas
# nuevas (por ejemplo, tarjeta_origen en los pagos de CxC).
echo "▶ Verificando que no queden migraciones pendientes..."
MIGRACIONES_PENDIENTES="$($VENV/python "$BACKEND/manage.py" showmigrations --plan | grep '^\[ \]' || true)"
if [ -n "$MIGRACIONES_PENDIENTES" ]; then
    echo "✗ ERROR: quedaron migraciones pendientes después de migrate:" >&2
    echo "$MIGRACIONES_PENDIENTES" >&2
    exit 1
fi
echo "   ✓ Esquema de base de datos actualizado"

echo "▶ Recolectando archivos estáticos..."
"$VENV/python" "$BACKEND/manage.py" collectstatic --noinput -v 0

# ── 3. Reiniciar backend ─────────────────────────────────────────
echo ""
echo "▶ Reiniciando backend ($SERVICE.service)..."
sudo systemctl restart "$SERVICE"
verificar_servicio_activo "$SERVICE" "Backend"

# ── 3b. Reiniciar Celery Worker y Beat ────────────────────────────
# Unidades systemd: ${SERVICE}-celery-worker y ${SERVICE}-celery-beat
# (ver octopus-api/ARRANQUE_CELERY.md para crearlas si aún no existen).
echo ""
echo "▶ Reiniciando Celery Worker ($SERVICE-celery-worker.service)..."
sudo systemctl restart "$SERVICE-celery-worker"
verificar_servicio_activo "$SERVICE-celery-worker" "Celery Worker"

echo "▶ Reiniciando Celery Beat ($SERVICE-celery-beat.service)..."
sudo systemctl restart "$SERVICE-celery-beat"
verificar_servicio_activo "$SERVICE-celery-beat" "Celery Beat"

echo "▶ Verificando Redis, Worker y Beat (solo lectura, no reinicia nada)..."
"$VENV/python" "$BACKEND/manage.py" verificar_celery

# ── 4. Publicar frontend y recargar Nginx ─────────────────────────
echo ""
echo "▶ Publicando frontend de forma atómica..."
mkdir -p "$FRONTEND/dist/assets"
# Los assets llevan hash y son inmutables. Se agregan los nuevos sin borrar
# los anteriores para que una pestaña abierta durante el deploy pueda terminar
# de cargar sus imports dinámicos. index.html se mueve al final: nunca puede
# apuntar a un chunk que todavía no haya sido publicado.
cp -a "$FRONTEND_BUILD/assets/." "$FRONTEND/dist/assets/"
find "$FRONTEND_BUILD" -mindepth 1 -maxdepth 1 \
    ! -name assets ! -name index.html \
    -exec cp -a {} "$FRONTEND/dist/" \;
cp "$FRONTEND_BUILD/index.html" "$FRONTEND/dist/.index.html.new"
mv -f "$FRONTEND/dist/.index.html.new" "$FRONTEND/dist/index.html"
rm -rf "$FRONTEND_BUILD"
echo "   ✓ Frontend publicado sin invalidar chunks anteriores"

echo "▶ Recargando Nginx..."
sudo systemctl reload nginx
verificar_servicio_activo nginx "Nginx"

echo ""
echo "═══════════════════════════════════════"
echo "  Deploy completado ✓"
echo "═══════════════════════════════════════"
