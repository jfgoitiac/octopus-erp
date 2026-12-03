import { expect, test } from '@playwright/test';
import { alAlcance, sinScrollHorizontal, tokenDePrueba } from './ayudas';

const cuentas = {
  count: 2, next: null, previous: null,
  results: [
    {
      tipo: 'representante', id: 7, cedula: 'V9927649', nombre: 'Rosa', apellido: 'Peña',
      telefono: '04141234567', saldo_usd: '19.50', saldo_cantina_usd: '12.00',
      saldo_libreria_usd: '7.50', dias_deuda_mas_antigua: 30,
      alumnos: [{ nombre: 'Andrea Paola', apellido: 'Gauna Hernández' }],
    },
    {
      tipo: 'personal', id: 9, cedula: '', nombre: 'José', apellido: 'Goitia',
      telefono: '', saldo_usd: '15.00', saldo_cantina_usd: '15.00',
      saldo_libreria_usd: '0.00', dias_deuda_mas_antigua: 19, alumnos: [],
    },
  ],
};

const plantillas = [
  {
    id: 1, nombre: 'Recordatorio amable de consumo', tipo: 'recordatorio', activa: true,
    predeterminada: true, area_cxc: 'todas',
    cuerpo: 'Hola {{titular.nombre}}, tiene pendiente {{deuda.total}}.',
  },
];

test.beforeEach(async ({ page }) => {
  await page.addInitScript(token => sessionStorage.setItem('octopus_access_token', token), tokenDePrueba('administrador'));
  await page.route('**/mock-api/api/**', async route => {
    const ruta = new URL(route.request().url()).pathname.replace(/^\/mock-api\/api\//, '');
    let body = [];
    if (ruta === 'cantina/cxc/cuentas/') body = cuentas;
    else if (ruta === 'cantina/tasa-vigente/') body = { valor_bs: '100.00' };
    else if (ruta === 'cantina/apertura-caja/') body = { apertura: null };
    else if (ruta.startsWith('cantina/cxc/buscar/')) body = [];
    else if (ruta === 'notificaciones/plantillas-whatsapp-cxc/') body = plantillas;
    else if (ruta === 'notificaciones/plantillas-whatsapp-cxc/variables/') body = [
      { token: '{{titular.nombre}}', boton: '+ Nombre del titular' },
      { token: '{{deuda.total}}', boton: '+ Deuda total' },
    ];
    else if (ruta === 'notificaciones/cobro-cxc-whatsapp/previsualizar/') body = {
      mensaje: 'Hola Rosa Peña, tiene pendiente REF. 19,50 (Bs. 1.950,00).',
      telefono: '+584141234567', telefono_valido: true, monto_total: '19.50',
      saldo_cantina: '12.00', saldo_libreria: '7.50', dias_atraso: 30, envio_reciente: false,
    };
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
});

test('cuentas y modal de recordatorio son alcanzables y no desbordan', async ({ page }, testInfo) => {
  const errores = [];
  page.on('pageerror', error => errores.push(error.message));
  page.on('console', mensaje => { if (mensaje.type() === 'error') errores.push(mensaje.text()); });
  await page.goto('/cantina/cuentas');
  await expect(page.getByRole('heading', { name: 'Cuentas por cobrar' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'WhatsApp a Rosa Peña' }).first()).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Sin teléfono para José Goitia' }).first()).toBeDisabled();
  await sinScrollHorizontal(page);

  await page.getByRole('button', { name: 'WhatsApp a Rosa Peña' }).first().click();
  await expect(page.getByRole('heading', { name: 'Recordatorio de pago por WhatsApp' })).toBeVisible();
  await alAlcance(page, page.getByRole('button', { name: 'Abrir WhatsApp' }));
  await sinScrollHorizontal(page);
  await page.screenshot({ path: `.impeccable/review/recordatorios-${testInfo.project.name}.png` });
  expect(errores).toEqual([]);
});

test('gestión de plantillas conserva acciones accesibles', async ({ page }) => {
  await page.goto('/cantina/recordatorios');
  await expect(page.getByRole('heading', { name: 'Plantillas de recordatorio' })).toBeVisible();
  await page.getByRole('button', { name: 'Nueva plantilla' }).click();
  await expect(page.getByRole('heading', { name: 'Nueva plantilla' })).toBeVisible();
  await alAlcance(page, page.getByRole('button', { name: 'Guardar plantilla' }));
  await sinScrollHorizontal(page);
});
