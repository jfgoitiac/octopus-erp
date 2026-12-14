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
    cuerpo: 'Hola {{titular.nombre}}.\n\nTienes los siguientes consumos pendientes:\n\n{{deuda.productos}}\n\n*Total pendiente: {{deuda.total_bs}}*',
  },
];

const mensajeBs = (
  'Hola Rosa Peña.\n\n'
  + 'Tienes los siguientes consumos pendientes:\n\n'
  + '*Librería*\n'
  + '• 2 × Cuaderno — Bs. 320,00\n'
  + '• 1 × Lápiz — Bs. 40,00\n\n'
  + '*Total pendiente: Bs. 360,00*'
);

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
      { token: '{{titular.nombre}}', etiqueta: 'Nombre del titular', boton: '+ Nombre del titular' },
      { token: '{{deuda.productos}}', etiqueta: 'Productos pendientes en bolívares (Bs.)', boton: '+ Productos pendientes (Bs.)' },
      { token: '{{deuda.total_bs}}', etiqueta: 'Total pendiente en bolívares (Bs.)', boton: '+ Total pendiente (Bs.)' },
      { token: '{{deuda.cantina_bs}}', etiqueta: 'Deuda de cantina en bolívares (Bs.)', boton: '+ Deuda cantina (Bs.)' },
      { token: '{{deuda.libreria_bs}}', etiqueta: 'Deuda de librería en bolívares (Bs.)', boton: '+ Deuda librería (Bs.)' },
      { token: '{{deuda.detalle_bs}}', etiqueta: 'Detalle por área en bolívares (Bs.)', boton: '+ Detalle por área (Bs.)' },
    ];
    else if (ruta === 'notificaciones/cobro-cxc-whatsapp/previsualizar/') body = {
      mensaje: mensajeBs,
      telefono: '+584141234567', telefono_valido: true, monto_total: '9.00',
      saldo_cantina: '0.00', saldo_libreria: '9.00',
      monto_total_bs: '360.00', saldo_cantina_bs: '0.00', saldo_libreria_bs: '360.00',
      monto_historico_disponible: true,
      dias_atraso: 30, envio_reciente: false,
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
  await expect(page.getByText(/Los precios corresponden al valor registrado cuando se realizó la compra/i)).toBeVisible();
  await expect(page.getByLabel('Mensaje')).toHaveValue(mensajeBs);
  await alAlcance(page, page.getByRole('button', { name: 'Abrir WhatsApp' }));
  await sinScrollHorizontal(page);
  await page.screenshot({ path: `.impeccable/review/recordatorios-${testInfo.project.name}.png` });
  expect(errores).toEqual([]);
});

test('gestión de plantillas conserva acciones accesibles', async ({ page }) => {
  const errores = [];
  page.on('pageerror', error => errores.push(error.message));
  page.on('console', mensaje => { if (mensaje.type() === 'error') errores.push(mensaje.text()); });
  await page.goto('/cantina/recordatorios');
  await expect(page.getByRole('heading', { name: 'Plantillas de recordatorio' })).toBeVisible();
  await expect(page.getByText(/Los precios corresponden al valor registrado cuando se realizó la compra/i)).toBeVisible();
  await page.getByRole('button', { name: 'Nueva plantilla' }).click();
  await expect(page.getByRole('heading', { name: 'Nueva plantilla' })).toBeVisible();
  await expect(page.getByRole('button', { name: '+ Productos pendientes (Bs.)' })).toBeVisible();
  await expect(page.getByRole('button', { name: '+ Total pendiente (Bs.)' })).toBeVisible();
  await alAlcance(page, page.getByRole('button', { name: 'Guardar plantilla' }));
  await sinScrollHorizontal(page);
  expect(errores).toEqual([]);
});
