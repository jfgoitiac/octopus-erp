import { expect, test } from '@playwright/test';
import { alAlcance, simularApi, sinScrollHorizontal } from './ayudas';

const PERIODO = { id: 1, nombre: '2026-2027', estado: 'activo' };
const GRADOS = [
  { id: 10, nombre: '1er Año A', codigo: '1A', activo: true },
  { id: 11, nombre: '2do Año B', codigo: '2B', activo: true },
];
const DOCENTES = [
  { id: 3, user_id: 18, nombre_completo: 'Ana Ruiz', especialidad: 'Matemática', activo: true },
  { id: 7, user_id: 22, nombre_completo: 'Luis Soto', especialidad: 'Orientación', activo: true },
  { id: 9, user_id: 25, nombre_completo: 'Carla Méndez', especialidad: 'Castellano', activo: true },
];

const CONFIG_INICIAL = {
  id: 1,
  persistida: true,
  sede_id: 1,
  nivel: 'media_general',
  titulo_encabezado: 'BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO',
  subtitulo_encabezado: 'Educación Media General',
  pie_pagina: 'Documento oficial sin enmendaduras.',
  firmante: {
    cargo: 'Director(a)',
    nombres: 'María Elena',
    apellidos: 'Pérez Gómez',
    cedula: 'V-12.345.678',
  },
  indicadores: {
    mostrar_inasistencias: true,
    mostrar_retardos: false,
    mostrar_observaciones: true,
    mostrar_posicion_seccion: true,
    mostrar_promedio_seccion: true,
  },
  actualizado_por_nombre: 'María Pérez',
  actualizado_en: '2026-12-04T20:00:00-04:00',
};

const MATERIAS_INICIALES = [
  {
    materia_id: 41,
    codigo: 'MAT-1A',
    nombre: 'Matemática',
    tipo_evaluacion: 'numerica',
    cuenta_para_promedio: true,
    docente_nombre: 'Ana Ruiz',
    orden: 1,
    visible: true,
    configurada: true,
  },
  {
    materia_id: 42,
    codigo: 'CAS-1A',
    nombre: 'Castellano',
    tipo_evaluacion: 'numerica',
    cuenta_para_promedio: true,
    docente_nombre: 'Carla Méndez',
    orden: 2,
    visible: true,
    configurada: true,
  },
  {
    materia_id: 43,
    codigo: 'ORI-1A',
    nombre: 'Orientación y Convivencia',
    tipo_evaluacion: 'literal',
    cuenta_para_promedio: false,
    docente_nombre: 'Luis Soto',
    orden: 3,
    visible: false,
    configurada: true,
  },
];

test('Fase 1: configuración global, orden de materias y profesores guía en los 4 viewports', async ({ page }) => {
  let configEstado = structuredClone(CONFIG_INICIAL);
  let materiasEstado = structuredClone(MATERIAS_INICIALES);
  let guiasEstado = [
    { id: 1, docente_id: 3, user_id: 18, nombre_completo: 'Ana Ruiz', especialidad: 'Matemática', es_principal: true, activo: true },
  ];
  let putsOrden = 0;

  const errores = await simularApi(page, 'secretaria', (ruta, req) => {
    if (ruta.startsWith('academico/periodos-escolares/')) return [PERIODO];
    if (ruta.startsWith('academico/secciones/')) return GRADOS;
    if (ruta.startsWith('academico/docentes/')) return DOCENTES;

    if (ruta.startsWith('academico/boletines/configuracion/')) {
      if (req.method() === 'PATCH') {
        const body = req.postDataJSON();
        configEstado = {
          ...configEstado,
          ...body,
          firmante: { ...configEstado.firmante, ...(body.firmante || {}) },
          indicadores: { ...configEstado.indicadores, ...(body.indicadores || {}) },
        };
      }
      return configEstado;
    }

    if (ruta.startsWith('academico/boletines/orden-materias/')) {
      if (req.method() === 'PUT') {
        putsOrden += 1;
        const body = req.postDataJSON();
        const mapa = new Map(materiasEstado.map((m) => [m.materia_id, m]));
        materiasEstado = body.materias.map((item, idx) => ({
          ...mapa.get(item.materia_id),
          orden: idx + 1,
          visible: item.visible,
        }));
      }
      return { periodo_id: 1, grado_id: 10, grado_nombre: '1er Año A', materias: materiasEstado };
    }

    if (ruta.startsWith('academico/boletines/profesores-guia/')) {
      if (req.method() === 'PUT') {
        const body = req.postDataJSON();
        const nuevaLista = [];
        if (body.principal_docente_id) {
          const doc = DOCENTES.find((d) => d.id === body.principal_docente_id);
          if (doc) nuevaLista.push({ id: 10, docente_id: doc.id, user_id: doc.user_id, nombre_completo: doc.nombre_completo, especialidad: doc.especialidad, es_principal: true, activo: true });
        }
        for (const idAd of body.adicionales_docente_ids || []) {
          const doc = DOCENTES.find((d) => d.id === idAd);
          if (doc) nuevaLista.push({ id: 10 + doc.id, docente_id: doc.id, user_id: doc.user_id, nombre_completo: doc.nombre_completo, especialidad: doc.especialidad, es_principal: false, activo: true });
        }
        guiasEstado = nuevaLista;
      }
      return { periodo_id: 1, grado_id: 10, guias: guiasEstado };
    }

    return undefined;
  });

  // 1. Navegar desde /boletin hacia /boletines/configuracion
  await page.goto('/boletin');
  const linkConfig = page.getByRole('link', { name: /Configurar boletines/i });
  await expect(linkConfig).toBeVisible();
  await linkConfig.click();
  await expect(page).toHaveURL(/\/boletines\/configuracion$/);

  // 2. Pestaña 1: Formato y firmante
  await expect(page.getByLabel('Título del encabezado', { exact: true })).toHaveValue(CONFIG_INICIAL.titulo_encabezado);
  await sinScrollHorizontal(page);

  await page.getByLabel('Nombres del firmante').fill('Carlos Alberto');
  const btnGuardarConfig = page.getByRole('button', { name: 'Guardar configuración' });
  await btnGuardarConfig.scrollIntoViewIfNeeded();
  await alAlcance(page, btnGuardarConfig);
  await btnGuardarConfig.click();

  const btnConfirmarConfig = page.getByRole('button', { name: 'Confirmar y guardar' });
  await alAlcance(page, btnConfirmarConfig);
  await btnConfirmarConfig.click();
  const toastConfig = page.getByText('Configuración del boletín guardada correctamente.');
  await expect(toastConfig).toBeVisible();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);

  // 3. Pestaña 2: Orden de materias (mover múltiples antes de guardar en un solo PUT)
  await page.getByRole('tab', { name: 'Orden de materias' }).click();
  await expect(page.getByText('Matemática')).toBeVisible();
  await sinScrollHorizontal(page);

  await page.getByRole('button', { name: /Subir Castellano/i }).click();
  await page.getByRole('button', { name: /Mostrar Orientación y Convivencia/i }).click();

  const btnGuardarOrden = page.getByRole('button', { name: 'Guardar orden' });
  await btnGuardarOrden.scrollIntoViewIfNeeded();
  await alAlcance(page, btnGuardarOrden);
  await btnGuardarOrden.click();
  const toastOrden = page.getByText('Orden de materias guardado correctamente.');
  await expect(toastOrden).toBeVisible();
  await page.locator('.Toastify__toast').evaluateAll((els) => els.forEach((el) => el.click()));
  await expect(page.locator('.Toastify__toast')).toHaveCount(0);
  expect(putsOrden).toBe(1);
  expect(materiasEstado.map((m) => m.materia_id)).toEqual([42, 41, 43]);
  expect(materiasEstado.every((m) => m.visible)).toBe(true);

  // 4. Pestaña 3: Profesores guía
  await page.getByRole('tab', { name: 'Profesores guía' }).click();
  await expect(page.getByLabel('Profesor guía principal')).toHaveValue('3');
  await sinScrollHorizontal(page);

  await page.getByLabel('Guía adicional: Luis Soto').check();
  const btnGuardarGuias = page.getByRole('button', { name: 'Guardar profesores guía' });
  await btnGuardarGuias.scrollIntoViewIfNeeded();
  await alAlcance(page, btnGuardarGuias);
  await btnGuardarGuias.click();

  const btnConfirmarGuias = page.getByRole('button', { name: 'Confirmar y guardar' });
  await alAlcance(page, btnConfirmarGuias);
  await btnConfirmarGuias.click();
  await expect(page.getByText('Profesores guía guardados correctamente.')).toBeVisible();
  expect(guiasEstado.map((g) => g.docente_id)).toEqual([3, 7]);

  await sinScrollHorizontal(page);
  expect(errores).toEqual([]);
});

test('Fase 1: rol no autorizado (docente) no accede a /boletines/configuracion', async ({ page }) => {
  const errores = await simularApi(page, 'docente');
  await page.goto('/boletines/configuracion');
  await expect(page).toHaveURL(/\/portal-docente/);
  expect(errores).toEqual([]);
});
