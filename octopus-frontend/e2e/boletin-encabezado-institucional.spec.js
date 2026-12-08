import { test, expect } from '@playwright/test';
import { simularApi, sinScrollHorizontal } from './ayudas';

// PNG válido de 1x1 (base64) usado para servir imágenes simuladas sin red externa
const PNG_BUFFER = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
);

const PERIODOS = [
  { id: 1, nombre: '2026-2027', estado: 'activo', sede: 1, sede_nombre: 'Sede Central' },
];

const LAPSOS = [
  {
    id: 10,
    nombre: '1er Lapso',
    periodo_escolar: '2026-2027',
    periodo_detalle: { id: 1, nombre: '2026-2027' },
    activo: true,
  },
];

const ALUMNOS = [
  {
    id: 101,
    nombre: 'Sofía',
    apellido: 'Martínez',
    cedula_escolar: '1123456789',
    grado_seccion: '3er Año A',
  },
];

const BOLETIN = {
  alumno: ALUMNOS[0],
  lapso: LAPSOS[0],
  materias: [
    {
      materia_id: 1,
      materia_nombre: 'Matemática',
      resultado: {
        fuente: 'plan',
        modalidad: 'numerica',
        estado: 'cerrado',
        definitiva: '18.00',
        aprobado: true,
        progreso: { evaluados: 4, esperados: 4, porcentaje: 100 },
      },
    },
    {
      materia_id: 2,
      materia_nombre: 'Castellano y Literatura',
      resultado: {
        fuente: 'plan',
        modalidad: 'numerica',
        estado: 'cerrado',
        definitiva: '17.00',
        aprobado: true,
        progreso: { evaluados: 4, esperados: 4, porcentaje: 100 },
      },
    },
  ],
  promedio_general: '17.50',
  asistencia: { dias_presentes: 44, total_dias: 46, ausencias: 2 },
  colegio: {
    nombre_colegio: 'U.E. Colegio Horizonte',
    rif: 'J-30123456-7',
    direccion: 'Av. Principal #10, Caracas',
    direccion_colegio: 'Av. Principal #10, Caracas',
    telefono: '0212-5551122',
    correo: 'contacto@horizonte.edu.ve',
    municipio: 'Chacao',
    estado: 'Miranda',
  },
};

async function configurarMockBoletin(page, { conBanner = true } = {}) {
  const baseMedia = 'http://localhost:5179/mock-api/media';
  await page.route('**/mock-api/media/**', (route) =>
    route.fulfill({ status: 200, contentType: 'image/png', body: PNG_BUFFER }),
  );

  return simularApi(page, 'director', (ruta) => {
    if (ruta.startsWith('secretaria/configuracion')) {
      return {
        nombre_colegio: 'U.E. Colegio Horizonte',
        rif: 'J-30123456-7',
        direccion_colegio: 'Av. Principal #10',
        municipio: 'Chacao',
        estado_colegio: 'Miranda',
        telefono_colegio: '0212-5551122',
        correo_colegio: 'contacto@horizonte.edu.ve',
        afiliacion_nombre: '',
        logo_colegio: `${baseMedia}/logo.png`,
        encabezado_personalizado: conBanner ? `${baseMedia}/encabezado.png` : null,
        pie_pagina_personalizado: conBanner ? `${baseMedia}/pie.png` : null,
      };
    }
    if (ruta.startsWith('academico/periodos-escolares')) return PERIODOS;
    if (ruta.startsWith('academico/lapsos')) return LAPSOS;
    if (ruta.startsWith('secretaria/alumnos')) return { results: ALUMNOS };
    if (ruta.startsWith('academico/boletin')) return BOLETIN;
    if (ruta.startsWith('multisede/sedes')) return [{ id: 1, nombre: 'Sede Central', activa: true }];
    return [];
  });
}

async function abrirVistaPreviaBoletin(page) {
  await page.goto('/boletin');
  await expect(page.locator('#boletin-periodo')).toHaveValue('1');

  const buscador = page.getByPlaceholder('Nombre o cédula escolar...');
  await expect(buscador).toBeVisible();
  await buscador.fill('Sofía');

  const opcionAlumno = page.getByRole('button', { name: /Sofía Martínez/i });
  await expect(opcionAlumno).toBeVisible();
  await opcionAlumno.click();

  const selectorLapso = page.locator('select').filter({ hasText: 'Seleccionar lapso' });
  await expect(selectorLapso.locator('option[value="10"]')).toBeAttached();
  await selectorLapso.selectOption('10');

  const btnVistaPrevia = page.getByRole('button', { name: /Vista previa/i });
  await expect(btnVistaPrevia).toBeEnabled();
  await btnVistaPrevia.click();
  await expect(page.getByText('BOLETÍN DE CALIFICACIONES')).toBeVisible();
}

test('Boletín con encabezado y pie personalizados cumple estándar responsive sin errores', async ({ page }) => {
  const errores = await configurarMockBoletin(page, { conBanner: true });
  await abrirVistaPreviaBoletin(page);

  const imgEncabezado = page.getByRole('img', { name: /Encabezado institucional de U\.E\. Colegio Horizonte/i });
  await expect(imgEncabezado).toBeVisible();
  const imgPie = page.getByRole('img', { name: /Pie de página institucional/i });
  await expect(imgPie).toBeVisible();

  const btnDescargar = page.getByRole('button', { name: /Descargar PDF/i });
  await expect(btnDescargar).toBeVisible();
  await expect(btnDescargar).toBeEnabled();

  // Verificar que el banner no desborda el ancho del viewport
  const anchoBanner = await imgEncabezado.evaluate((el) => ({
    right: el.getBoundingClientRect().right,
    width: el.getBoundingClientRect().width,
    viewport: window.innerWidth,
  }));
  expect(anchoBanner.width).toBeGreaterThan(0);
  expect(anchoBanner.right).toBeLessThanOrEqual(anchoBanner.viewport + 1);

  await sinScrollHorizontal(page);
  expect(errores, 'errores en consola/página').toEqual([]);
});

test('Boletín sin banner muestra encabezado estructurado con logo y sin scroll horizontal', async ({ page }) => {
  const errores = await configurarMockBoletin(page, { conBanner: false });
  await abrirVistaPreviaBoletin(page);

  const main = page.getByRole('main');
  await expect(main.getByText('U.E. Colegio Horizonte')).toBeVisible();
  await expect(main.getByText(/RIF: J-30123456-7/)).toBeVisible();
  await expect(main.getByRole('img', { name: /Logo de U\.E\. Colegio Horizonte/i })).toBeVisible();

  const btnDescargar = page.getByRole('button', { name: /Descargar PDF/i });
  await expect(btnDescargar).toBeVisible();
  await expect(btnDescargar).toBeEnabled();

  await sinScrollHorizontal(page);
  expect(errores, 'errores en consola/página').toEqual([]);
});
