# NOTAS TÉCNICAS — OCTOPUS FRONTEND

Deuda técnica detectada durante auditorías y refactorings.

## Optimización de Cobranza y Revisión de pagos (28/12/2026)

Deuda ajena al alcance detectada al ejecutar la verificación; solo se anota, no se implementa:

1. **Fallo preexistente en `test_excedente_mayor_a_lo_pagado_de_mas_revierte_todo`** (`portal.tests_revision_comprobantes.ProcesarEnCajaTests`):
   al pagar Bs. 1.800 (USD 36) sobre una deuda de USD 35 declarando Bs. 250 (USD 5) de excedente,
   `cobranza/views.py` descuenta el excedente antes de aplicar la bolsa a la deuda
   (`disponible_deuda_usd = 31.00`) y devuelve `201` con abono parcial de USD 31 + excedente USD 5
   en vez de rechazar con `400`. No se tocó porque pertenece al motor de aplicación de pagos/excedentes.
2. **Paginación en `AdminComprobantesView`**: actualmente devuelve el conjunto completo filtrado
   para asegurar que conteos y orden correspondan a todo el universo; si el volumen histórico de
   comprobantes crece significativamente, conviene añadir paginación en servidor manteniendo
   los `conteos` sobre el queryset filtrado completo.
3. **Alta de reportes del portal sin adjunto**: fuera de alcance de esta entrega; sujeto a
   definición de producto separada.

## Renovación de dashboards administrativos

Deuda fuera de alcance confirmada durante la renovación de `/dashboard`,
`/cobranza/dashboard`, `/multisede` y `/multisede/:sedeId`; solo se anota,
no se implementa:

1. **`secretaria.ConfiguracionGrado` sin FK a `Sede`**: impide calcular la
   ocupación por cupo desglosada por sede; hoy la ocupación es global.
2. **`Pago` sin campo `creado_en`**: la antigüedad de
   `Pago(estatus='en_revision')` sigue midiéndose desde `fecha_pago` (que puede
   ser retroactiva).
3. **Histórico completo de abonos parciales previo a `AplicacionPago`**: las
   métricas de devengo/caja se apoyan en `AplicacionPago` y no reconstruyen
   abonos parciales previos sin ese registro.

## Encabezados y pies institucionales en boletines académicos (07/12/2026)

Se centralizó la resolución institucional en `octopus-api/secretaria/services/configuracion_institucional.py` (`resolver_configuracion_institucional`, `obtener_configuracion_sistema`, `construir_datos_colegio`), se normalizó el contrato `colegio` en `BoletinView`, `construir_snapshot_cierre` y `boletines_services.py::_resolver_datos_colegio` (incluyendo `direccion_colegio` y manteniendo `direccion` por compatibilidad temporal), y se conectó `Boletin.jsx` + `boletinPdf.js` con `useInstitucionPDF(sedeId)` sin identidad hardcodeada.

Deuda técnica resuelta en esta misma entrega:
- `GET/POST /api/secretaria/configuracion/?sede=<id>` ahora resuelve y vincula `Sede.configuracion` validando permisos por sede; `useConfiguracion(sedeId)`, `getLogosInstitucionales(sedeId)` y `useInstitucionPDF(sedeId)` soportan caché y consulta por sede.
- Se retiraron los fallbacks institucionales hardcodeados remanentes en `nominaPDF.js` (`INST_DEFAULT`) y `ReceiptPreview.jsx` (`INST_FALLBACK`), sustituyéndolos por valores neutros.
- `boletines_services.py::_resolver_datos_colegio` delega ahora en `construir_datos_colegio()`.
- Todos los consumidores backend de `ConfiguracionSistema.objects.first()` (`secretaria`, `common`, `cobranza`, `consejo_evaluacion`, `constancias`, `notificaciones`, `portal`) fueron migrados a `obtener_configuracion_sistema(...)`.

Pendiente arquitectónico futuro (requiere migración opcional):
- `ConfiguracionSistema` sigue vinculándose a `Sede` a través de `Sede.configuracion` (`OneToOneField`, nullable). La pantalla `Configuracion.jsx` edita la configuración global actual; si se requiere gestionar varias sedes desde la misma UI, convendrá añadir un selector de sede en `Configuracion.jsx` conectado al nuevo parámetro `?sede=<id>`.

## Auditoría de Cobranza Inteligente (06/11/2026)

Corregido durante esta auditoría: cuotas futuras que inflaban la prioridad,
pausas/becas que contaminaban la cartera activa, comprobantes grupales
subestimados o ignorados por el motor, fecha del servidor en lugar de la fecha
local y endpoints financieros accesibles a cualquier usuario autenticado.

Pendiente, sin implementar:

1. **Convenios sin conciliación contable automática**: las cuotas se marcan
   pagadas manualmente y no crean ni enlazan un `Pago`; ya estaba declarado en
   el alcance de “convenio mínimo”. Integrarlo exige definir método, banco,
   tasa, caja y distribución del abono, por lo que no debe resolverse con un
   simple booleano.
2. **Antigüedad de `Pago.estatus='en_revision'`**: se calcula desde
   `fecha_pago`, que puede ser retroactiva, porque `Pago` no guarda una fecha de
   creación separada. Hoy ningún flujo normal genera ese estatus; si se activa,
   conviene agregar `creado_en` y medir desde allí.
3. **Configuración operativa del aviso al director**:
   `PORTAL_EMAIL_DIRECTOR` debe existir en producción (o configurarse en
   `ConfiguracionNotificaciones`). La suite advierte cuando falta; sin ese dato
   no se enviará la alerta de mora del día 15.

## Notificaciones del portal y visor de comprobantes (02/11/2026)

Detectado en la auditoría de notificaciones; solo se anota, no se implementa.

1. **Doble programación de los avisos de mora**: la señal `post_save` de
   `Mensualidad` (`cobranza/signals.py`) agenda los días 0/5/10/15 con
   `countdown` desde la creación, y el beat diario
   (`revisar_y_programar_notificaciones_pendientes`) los vuelve a disparar según
   el vencimiento. Hoy solo afecta a mensualidades creadas con `.save()` (admin de
   Django); la generación mensual usa `bulk_create`. Además, un `countdown` de 15
   días en Redis supera el `visibility_timeout` por defecto (1 h) y Celery puede
   reentregar la tarea. Conviene dejar un solo programador.
2. **Sin deduplicación ni recuperación en el beat de mora**: dispara por igualdad
   exacta de días (`dias_vencida == N`); si el beat no corre ese día, el aviso se
   pierde, y si corre dos veces, sale dos veces. `NotificacionLog` no guarda la
   mensualidad, así que no sirve para deduplicar.
3. **"Día 0" sale al vencer, no al generar la factura** (CLAUDE.md pide "al
   generar"): decisión documentada en `cobranza/services.py`, pero difiere del
   requerimiento original.
4. **Logout del portal sin Bearer**: los interceptores de `portalClient` son
   asíncronos, así que `post('logout/')` lee `localStorage` cuando el token ya se
   borró; el 401 dispara el refresh por cookie, que vuelve a guardar
   `portal_token`. Además el refresh deja `Authorization` fijo en
   `portalClient.defaults`. Verificar en navegador y corregir en auth.
   (La baja del push al salir ya pasa el token explícito y no depende de esto.)
5. **Push compartido entre panel y portal**: ambos usan el mismo Service Worker y
   endpoint en un navegador; cerrar sesión en el portal también da de baja el push
   del panel en ese navegador (caso raro: personal que usa ambos en el mismo equipo).
6. **La bandeja del portal solo guarda avisos de comprobantes**: pago confirmado y
   recordatorios de mora llegan solo por push/email y no quedan en la campana.
7. **`{{referencia}}` vacío en el aviso de aprobado** cuando el pago fue en
   efectivo: el texto por defecto queda "(referencia )".
8. **Extensiones de imagen desalineadas**: el portal solo acepta jpg/png/webp/pdf
   (`pagos_comunes/comprobantes.py`), pero el visor clasifica también heic/gif/bmp
   como imagen (`_tipo_archivo_comprobante`, `_tipo_archivo`). Si alguno llega por
   otra vía y el navegador no lo decodifica, el visor ya muestra un mensaje y
   "Abrir archivo".

## Cierre de caja de cantina: pendientes de la auditoría (02/11/2026)

El cierre ya cuenta por moneda y guarda el desglose en `CierreCajaCantina.desglose`.
Deuda detectada durante la revisión; solo se anota, no se implementa.

1. **Fondo inicial solo en USD**: `monto_inicial` no admite bolívares, así que el
   esperado en Bs arranca en 0. Un fondo real en Bs declarado como USD se ve como
   faltante en dólares y sobrante en Bs, aunque el total en USD compense.
2. **Anulación en otro turno**: la anulación no guarda en qué apertura ocurrió. Si
   se devuelve efectivo de una venta de un turno anterior, el turno actual no
   descuenta ese dinero y el cierre anterior queda desfasado (ver el punto 1 de la
   sección de CxC más abajo).
3. **Recargas sin FK a la apertura**: se atribuyen por cajero y ventana de tiempo,
   sin tope ni área. Hoy no se mezclan porque un cajero solo tiene una caja abierta,
   pero un recálculo posterior o una reapertura podrían sumar recargas de otro turno.
4. **Totales fuera de la transacción**: una venta registrada entre el cálculo y el
   guardado del cierre queda fuera de él.
5. **Esperado de auditoría sin conteo**: en cierres sin conteo físico, el esperado
   de `serializers_cierres.py` omite los abonos, porque `total_abonos_efectivo` no se
   guarda en el cierre.
6. **`Modal` sin nombre accesible cuando no lleva `titulo`**: `AperturaCajaModal` no
   puede usar `titulo` porque añade una X que allí no haría nada. Falta una prop de
   tipo `aria-label` o una opción para ocultar la X. El modal tampoco permite corregir
   un fondo mal escrito.
7. **Navegación de cantina en tablet**: bajo `lg` el menú scrollea en horizontal y
   "Cierre de caja" puede quedar oculto hasta deslizarlo (`CantinaLayout`).

## Cantina opera con la tasa BCV: restos de la tasa propia (02/11/2026)

Cantina y librería ya no usan una tasa propia. Quedan sin uso, a propósito, el
modelo `TasaCantina` (su historial es auditoría de cambios pasados y está protegido
contra borrado) y el campo `PerfilUsuario.puede_gestionar_tasa_cantina`. Quitarlos
exige una migración que borra esos datos: decidir si se conservan fuera del sistema.

La fuente de respaldo de la tasa (`_obtener_tasa_por_pydolar`, exchangerate.host)
responde 401 porque ahora exige una clave de API: si `ve.dolarapi.com` cae, la
sincronización no tiene respaldo real. `tasa-vigente/` de Cantina sincroniza si la
tasa no es de hoy, pero la vía principal sigue siendo Celery: confirmar en producción
que el worker y beat estén activos con `python manage.py verificar_celery`.

## Cantina/Librería: cuentas por cobrar y dos cajas (06/10/2026)

Deuda detectada durante la revisión; solo se anota, no se implementa.

1. **Anular un abono o una venta cuya caja ya cerró** deja el
   `CierreCajaCantina` desfasado (`totales_por_metodo` y efectivo esperado
   siguen contando el movimiento). Falta bloquear la anulación si la apertura
   tiene cierre, o registrar un ajuste en el cierre.
2. **Área del abono vs. deuda que paga (D9)**: el abono toma el área de la
   caja pero se aplica FIFO a cualquier cargo del representante, así que
   `saldo_libreria` puede bajar con un abono etiquetado "cantina". Es decisión
   del plan; si el negocio quiere cuadre por área hay que aplicar FIFO por área.
3. **Buscador de representantes sin índice trigram**: `icontains` sobre
   cédula/nombre/apellido de Representante y Alumno hace seq scan. En
   PostgreSQL convendría `pg_trgm` + `GinIndex` (condicionado al vendor).
4. **Migraciones con `db_index` sobre tablas con datos**: en PostgreSQL el
   `CREATE INDEX` no es `CONCURRENTLY` y bloquea escrituras durante el
   despliegue; los índices de una sola columna `area` (2 valores) aportan poco.
5. **Referencias duplicadas sin restricción única**: la verificación es a nivel
   de aplicación (clave multi-tabla); se re-verifica dentro del lock, pero no
   hay `UniqueConstraint` posible. Ya existía en recargas.
6. **Estado de cuenta sin paginar**: `estado-cuenta/` devuelve todos los cargos
   y abonos del representante.
7. **Apertura de caja leída fuera del `atomic`** en `RegistrarAbonoView`: si el
   cajero cierra caja en otra pestaña durante el POST, el abono queda ligado a
   una apertura cerrada y no entra en el cierre.
8. **Cajero ve cualquier estado de cuenta y recibo**: coherente con la decisión
   del cliente (cajero = mismo acceso que admin en cantina); revisar si se
   separan roles.
9. **Lint preexistente** (`react-hooks/set-state-in-effect`): patrón `cargar()`
   en `useEffect` de `CantinaCierreCaja`, `CantinaInventario`, `CantinaMorosos`,
   `CantinaReportes`, `CantinaTarjetas`, `RecargasPendientesList` y
   `portal/pages/PortalCantina.jsx`. `CantinaInventario` usa `window.confirm`.
10. **Migración pendiente ajena**: `makemigrations --check` detecta
    `notificaciones.0010_alter_plantillawhatsapp_id`, anterior a esta entrega.
11. **Selector de cajero en reportes**: se arma con los cajeros de las ventas ya
    cargadas; no hay endpoint de cajeros.
12. **Recargas en el cierre**: `RecargaTarjeta` no tiene FK a la apertura; se
    atribuyen por cajero y `creado_en >= apertura` (antes por día calendario) y
    `total_recargas_efectivo` ahora solo suma efectivo.
13. **Suite de tests muy lenta** (~22 min con base nueva en sqlite): usar
    `--keepdb`. `--parallel` oculta los errores ("cannot pickle traceback").

## VALIDACIÓN calcAVEC VS EXCEL NP-1 AGOSTO 2026 (2026-09-21)

Se compararon las 33 filas de docentes de la NP-1 (I quincena agosto 2026) contra
`calcAVEC`. Corregido: antigüedad AVEC escalonada (1.0/1.2/1.4/1.6/1.8 % por año
por tramos de 5 años, tope 30%) y prima docente 4B + geográfica 4C = 10% fijo.
Tras eso 24/33 filas coinciden al centavo. **Pendiente, sin implementar:**

- **Compensación académica 4D (docentes):** resuelto — según el reporte sistavec
  solo el postgrado la da (ESPE 30%, MAES 35%, DOCT 40%). Queda como deuda que
  el código de postgrado se lee del campo `titulo` (donde hoy dice LEM/LEI); un
  campo `postgrado` aparte requeriría migración en `rrhh.Empleado`.
- **4B (10%) y asistencial (17,50):** están en la NP-1 del Excel del colegio pero
  no aparecen en el reporte sistavec; se mantuvieron como en el Excel.
- **Administrativos y obreros (NP2-A / NP2-O):** decisión del usuario: se registra
  como sueldo el monto que da AVEC y solo se calcula SSO/SPF/FAOV; no se modelan
  las primas por persona.
- **Deducciones (col. J):** el Excel permite descuentos manuales (ej. 66,66% del
  bruto en un caso); el sistema no los modela.
- **Inconsistencias del Excel (no del sistema):** SSO con tope 26,00
  (`=5*130*4%`) aplicado solo en 3 filas; Barrios, Falcón, Fontalba y González
  superan el tope y quedaron sin topar. Filas con valores tipeados a mano
  (Bravo Chirinos, Goitia José, Pereira, Prieto) tampoco reproducibles. En NP2-A
  la retención total (K) suma solo SSO (omite SPF y FAOV) y SPF se calcula al 4%.

## SIMPLIFICACIÓN CESTA TICKET — SUELDO BASE AVEC POR EMPLEADO (2026-09-18)

Contexto: se retiró del modal "Configuración de Cesta Ticket" (`Pagos.jsx`) la
tabla global "TABLA AVEC — Sueldo Base Mensual según Categoría". El sueldo
base de cada docente en convenio AVEC ahora se lee de `Empleado.sueldo_base`
(campo que ya existía en `rrhh.Empleado`, pero que hasta este cambio no se
mostraba en el formulario para docentes AVEC — se derivaba en cada cálculo
desde `cestaConfig.categorias[categoria] × horas_semanales`). Se agregó el
comando `python manage.py backfill_sueldo_base_avec` (`rrhh/management/commands/`)
para completar `sueldo_base` de los docentes AVEC existentes con el valor que
tenían "de facto" antes del cambio — correrlo con `--aplicar` antes o
inmediatamente después de desplegar este cambio, o los docentes AVEC quedarán
con nómina en 0 hasta que se les cargue el sueldo a mano.

**Deuda / cabos sueltos detectados, sin implementar:**

- `horas_sem_referencia` quedó sin ningún lector en el frontend (solo existía
  para el cálculo `sueldo_mensual ÷ horas_sem_referencia` de la tabla
  retirada). Se eliminó de `CESTA_DEFAULT` en `constants/avec.js`, pero la
  clave puede seguir presente en configuraciones ya guardadas en
  `ParametroGlobal(clave='NOMINA_CONFIG_JSON')` — es JSON libre, no rompe
  nada dejarla, pero es dato muerto. No se tocó el blob ya persistido.
- El campo `categorias` dentro de ese mismo JSON (`NOMINA_CONFIG_JSON`) queda
  igual: dead data histórica, ya no se lee ni se vuelve a escribir en el
  próximo `PUT` (el frontend deja de enviarlo), pero no se purga
  retroactivamente de configuraciones ya guardadas.
- `horas_semanales` del empleado docente AVEC sigue existiendo en la ficha
  (se usa en el PDF de nómina y en `useNomina.js`), pero perdió su único uso
  funcional en el cálculo del sueldo base. Queda como dato informativo; no se
  evaluó si vale la pena mantenerlo obligatorio en el formulario.
- El comentario del modelo `ParametroGlobal` en `cobranza/models.py` (línea
  ~17) menciona "categorías docentes" como ejemplo de contenido de
  `NOMINA_CONFIG_JSON` — quedó desactualizado tras este cambio, no se tocó.

## REDISEÑO MÓDULO HORARIOS — PAQUETES + DRAG&DROP (2026-09-15)

Contexto: se rediseñó `src/pages/Horarios.jsx` y todo `src/components/horarios/`
para operar sobre "Paquetes de Horario" (jornada de bloques por sede/periodo,
con drag & drop vía `@dnd-kit/core`) en vez de horas fijas de 1h por grado
suelto. El backend se reescribió en paralelo por otro agente usando el
contrato de API dado (`/api/academico/paquetes-horario/...`, `bloques/`,
`disponibilidad/`, `/horarios/generar/` y `/horarios/generar/deshacer/`).

**Supuestos hechos sobre la forma exacta de la respuesta (verificar contra
el backend real cuando esté listo, pueden requerir ajuste rápido):**

- `GET /paquetes-horario/<id>/bloques/` devuelve TODOS los bloques del
  paquete (todos los días juntos), no filtrados por día. `GrillaHorario.jsx`
  arma las filas de la tabla agrupando por `hora_inicio` única entre todos
  los bloques y buscando, por cada día, el bloque que empieza a esa hora.
  Si un día no tiene bloque a esa hora exacta, la celda queda como hueco
  (no interactivo). Si asumí mal y el backend en cambio devuelve bloques ya
  agrupados por día o con una forma distinta, hay que ajustar `buildFilas()`
  en `GrillaHorario.jsx`.
- Asumí que **todos los días comparten el mismo receso a la misma hora** es
  el caso común pero no obligatorio: la fila se pinta como "Receso" unificado
  (colspan) solo si TODOS los bloques presentes en esa fila (para los días
  que sí tienen bloque a esa hora) son `tipo='receso'`. Si un colegio tiene
  recesos a horas distintas por día, esa fila no se unifica y cada celda se
  trata individualmente — pero como celda de receso no hay componente hoy
  que la distinga visualmente en ese caso mixto (queda como hueco). Revisar
  si hace falta un tratamiento explícito por celda cuando el back esté listo.
- `POST /horarios/generar/` — el contrato final no incluye `clases_bloqueadas`
  en el body (a diferencia de la versión anterior del generador). Asumí que
  el campo `pineado` en cada `HorarioClase` (persistido vía
  `PUT /horarios/<id>/ { pineado: true }`) es lo que el generador consulta
  server-side para no mover esas clases. Si el backend en cambio espera un
  array de ids en el body de `generar/`, hay que reintroducirlo en
  `useHorarios.generar()` y `ModalGenerador.jsx`.
- La respuesta de `generar/` se asumió con la forma exacta del contrato dado
  (`{ colocadas, no_colocadas, advertencias }`); `ResumenGeneracion.jsx`
  tolera arrays vacíos/ausentes pero no fue probado contra una respuesta real.
- `ModalClase.jsx` ya no permite elegir día/hora libremente: la clase queda
  fija al bloque donde se creó o donde ya estaba; para reasignarla a otro
  bloque se usa drag & drop en la grilla (`onMoverClase` → `PUT /horarios/<id>/`
  con el nuevo `bloque_id`/`dia_semana`). Si el negocio prefiere poder mover
  una clase sin drag & drop (ej. en un dispositivo sin soporte táctil fino),
  falta un selector de bloque alternativo en el modal.

**Deuda anotada, no implementada:**

- La inconsistencia ya conocida entre roles permitidos en el frontend
  (`ROLES.DIRECTOR` únicamente en `/horarios` y ahora también en
  `/horarios/paquetes`) vs. lo que probablemente permite el backend
  (hasta secretaría) sigue sin resolverse — se mantuvo el mismo rol que ya
  tenía `/horarios` en la ruta nueva, tal como se indicó no cambiar esto sin
  pedido explícito.
- `Materia.grado_seccion` sigue siendo un string libre (no una FK a un
  catálogo de grados), tal como ya estaba. `PanelMaterias.jsx` y
  `ModalMateria.jsx` no se tocaron en su forma de datos.
- `PanelDisponibilidadDocente.jsx` se dejó como componente standalone
  exportado — no se encontró un punto de entrada de "ficha de detalle de
  docente" en `src/pages/Docentes.jsx` (hoy es lista + modal de alta/edición
  simple, sin vista de detalle). Hay que montarlo ahí cuando exista esa
  vista, pasándole el `docenteId` correspondiente.
- `npm run lint` ya fallaba en el proyecto antes de este cambio con la regla
  `react-hooks/set-state-in-effect` en varios hooks de datos existentes
  (ej. `useDocentes.js`, la versión anterior de `useHorarios.js`) por el
  patrón `useEffect(() => { recargar(); }, [recargar])`. Los hooks nuevos
  (`usePaquetesHorario.js`, `useDisponibilidadDocente.js`) siguen el mismo
  patrón por consistencia con el resto del código — no es una regresión
  nueva, pero sigue pendiente una refactorización más amplia de ese patrón
  en todo el proyecto si se decide perseguir cero errores de lint.
- `constants/horarios.js` conserva `buildHoraBlocks`/`HORAS_INICIO`/
  `HORAS_FIN` sin usarlos en el nuevo `GrillaHorario.jsx` (quedaron
  reemplazados por las filas derivadas de `BloqueHorario`) — no se
  eliminaron por si algo más los necesitaba, pero un grep confirmó que ya
  no los usa ningún componente activo salvo el propio archivo de
  constantes. Se pueden borrar en una limpieza futura si se confirma que
  no hace falta compatibilidad hacia atrás.

## INFRAESTRUCTURA DE TESTING FRONTEND (2026-09-08)

`octopus-frontend` no tenía ningún test runner (confirmado en varias auditorías
previas de este archivo). Se agregó, con confirmación explícita del usuario
(cambio de stack), a raíz de investigar el bug de abono parcial en Cobranza:

- **Vitest + @testing-library/react + @testing-library/jest-dom +
  @testing-library/user-event + jsdom** como `devDependencies`. Elegido por
  ser la combinación estándar para proyectos Vite (reutiliza `vite.config.js`
  sin duplicar configuración de bundler, a diferencia de Jest).
- Config en `vite.config.js` (bloque `test: { environment: 'jsdom',
  setupFiles: ['./src/test/setup.js'], globals: true }`) + script
  `"test": "vitest run"` en `package.json`.
- `src/test/setup.js` registra los matchers de `jest-dom` globalmente.
- Primer test real: `src/pages/Cobranza.test.jsx` — cubre que seleccionar
  "Efectivo Bs." y luego escribir un abono parcial fuerza la conversión
  automática a divisa (regresión verificada: falla contra el código anterior
  al fix de `requiereDivisas` en `Cobranza.jsx`, pasa con el fix aplicado).
- Ninguna dependencia de producción cambió — son solo devDependencies, no se
  incluyen en el bundle ni afectan el runtime en producción.

## SERVICE WORKER EN MODO DESARROLLO (2026-09-08)

Se detectó que un Service Worker registrado por una sesión previa de
`vite preview`/build de producción sobre `localhost` puede seguir activo y
sirviendo el bundle viejo mientras se corre `vite dev` en el mismo origen —
un hard reload no lo desregistra (vive en Cache Storage, no en caché HTTP),
lo que puede hacer que un fix ya aplicado en el código "no se vea" en el
navegador. Corregido con una guarda (`src/utils/devServiceWorker.js`,
`limpiarServiceWorkersEnDev()`) que desregistra cualquier Service Worker
existente cuando `import.meta.env.DEV` es `true`, llamada desde
`pwaUpdate.jsx` y `portal/hooks/useWebPush.js` antes de intentar registrar
uno nuevo. No-op en producción.

## ROADMAP — PARAMETRIZACIÓN MULTI-COLEGIO (venta a colegios de Venezuela no
## afiliados a AVEC — alcance corregido 2026-09-04)

Plan acordado con el usuario (2026-09-03) para dejar de asumir "colegio afiliado
a AVEC" en todo el sistema. **Corrección del usuario (2026-09-04): el software
es solo para Venezuela** — no hace falta soportar otros países. Esto elimina de
alcance todo lo que fuera multi-país/multi-moneda; el único eje de genericidad
real es "afiliado a AVEC" vs. "no afiliado a AVEC", ambos dentro de Venezuela.
Solo planificación — nada de esto está implementado todavía, se ejecuta fase
por fase con aprobación previa.

### Fase A — Identidad y encabezado del colegio (bajo riesgo) — ✅ IMPLEMENTADA (2026-09-04)

Implementada, con un ajuste de alcance pedido por el usuario **después** de la
primera pasada (2026-09-04): en vez de tener un logo de afiliación separado
(`afiliacion_logo`), el sistema usa un único `logo_colegio` para todo — recibos,
favicon/ícono de la app, páginas de login y el logo lateral junto al nombre del
colegio (`Sidebar.jsx`, `BrandingContext`/`config-colegio` ya lo usaban como
fallback de `logo_url`; ahora también reemplaza a `favicon`). Resumen final de
lo que quedó en el código:
- `ConfiguracionSistema` (migraciones `0021`/`0022`/`0023`): se agregó
  `afiliacion_nombre` (solo texto, sin logo propio) y `encabezado_personalizado`;
  se **eliminaron** `logo_avec`, `afiliacion_logo` y `favicon` (decisión
  explícita del usuario, confirmada por pregunta directa). La migración `0022`
  (data migration) setea `afiliacion_nombre = 'LA ASOCIACIÓN VENEZOLANA DE
  EDUCACIÓN CATÓLICA'` para colegios que tenían `logo_avec` cargado (todos AVEC
  hoy), preservando el texto visible exacto antes de que `0023` borre el campo.
- El favicon público (`portal/views.py`, endpoint `config-colegio`) ahora cae a
  `logo_colegio` cuando no hay `favicon_url` configurado — ya no hay upload de
  favicon aparte. `useFaviconSitio.js` se borró (hook huérfano).
- Los 5 puntos de renderizado (`nominaPDF.js` ×3, `printReciboCobranza.jsx`,
  `ReceiptPreview.jsx`) ahora: si `encabezado_personalizado` está presente,
  pintan el banner de ancho completo (35mm/proporción 2200:410); si no, arman
  el encabezado estructurado de siempre con solo `logoColegio` (sin logo de
  afiliación) y `AFILIADO A {afiliacion_nombre}` condicional en vez del texto
  fijo.
- Uploader con recorte: `RecortadorImagen.jsx` (nuevo, en `components/ui/`)
  usa `react-easy-crop` (recomendado sobre `cropperjs` por bundle más chico y
  mejor encaje con componentes React 19) + `pdfjs-dist` cargado con
  **dynamic import** (confirmado en el build: quedó en un chunk separado
  `pdf-*.js` de ~431KB, no infla el bundle principal — solo se paga si el
  colegio sube un PDF en vez de una imagen).
- Verificado: `makemigrations --check` sin cambios pendientes, y
  `npm run build` del frontend sin errores tras todos los cambios.
- **Nota pre-existente, no introducida por este cambio**: el hook de diseño
  (`impeccable`) reporta un hallazgo `gray-on-color` en `Configuracion.jsx`
  (línea ~956 tras estos edits) que ya existía antes de esta tarea — queda
  sin tocar por estar fuera de alcance de la Fase A.

- ~~`ConfiguracionSistema`: agregar `pais`, `tipo_documento_identidad`,
  `moneda_local`, `nombre_fuente_tasa_cambio`~~ — **descartado**: el software
  es solo para Venezuela, no hace falta parametrizar país/moneda/documento de
  identidad. `validarCedula` (formato `V/E-######`) y el USD/Bs con tasa BCV
  se mantienen como están, no son deuda a resolver.
- Sacar el texto/logo de afiliación AVEC de los recibos: campos opcionales
  `afiliacion_nombre` / `afiliacion_logo` en `ConfiguracionSistema`, vacíos por
  defecto (no todos los colegios venezolanos están afiliados a AVEC).
- **Encabezado de recibos — decisión tomada: opción de imagen, no extracción
  de PDF/Word.** Se descartó parsear/extraer el encabezado de un documento
  subido (frágil: cada colegio maqueta su membrete distinto, logos como
  imagen, tablas, PDFs escaneados). En su lugar:
  - Campo nuevo en `ConfiguracionSistema`: `encabezado_personalizado`
    (`ImageField`, igual patrón que `logo_colegio`/`logo_avec`) — el colegio
    sube una imagen **PNG** ya recortada de su membrete oficial y el sistema
    la pega tal cual arriba del recibo, sin reconstruirla en código.
    Decisión confirmada por el usuario (2026-09-04): PNG específicamente
    (permite fondo transparente, a diferencia de JPG) — validar
    `content_type`/extensión en el serializer y rechazar otros formatos.
  - **Dimensiones exactas** (verificado contra `nominaPDF.js`, no
    estimado): los PDFs actuales usan `jsPDF({unit:'mm', format:'letter'})`
    con `LM=14mm` de margen a cada lado → ancho útil real = 187.9mm. El
    bloque de encabezado actual (logo colegio + logo AVEC + texto) ocupa
    ~32-36mm de alto. Especificación recomendada para
    `encabezado_personalizado`:
    - Ancho: 187.9mm (7.4") — el ancho útil completo de la página carta.
    - Alto: 35mm (1.38") — mismo espacio que ocupa hoy el bloque de logos.
    - Resolución: 300 DPI → **2200 × 410 px** (PNG, fondo transparente
      opcional). A esa resolución se imprime nítido; menos que eso se ve
      pixelado en papel.
    - Si la imagen subida no respeta esa proporción (~5.4:1), la app debe
      recortarla/ajustarla sin deformarla (nunca estirar) — mostrar el
      recuadro objetivo en el uploader para que el usuario vea el resultado
      antes de guardar.
    - En `nominaPDF.js`/`printReciboCobranza.jsx`: `doc.addImage(...)`
      ocupando el ancho completo entre `LM` y `RM` a esa altura fija, en vez
      del bloque logo+texto actual (solo cuando el campo está presente).
  - **Herramienta de recorte dentro del programa** (pedido explícito del
    usuario, 2026-09-04): en vez de exigir que el colegio entregue el PNG ya
    del tamaño exacto, el uploader de `Configuracion.jsx` debe aceptar
    también una imagen más grande o un **PDF** (ej. el membrete oficial del
    colegio en cualquier formato que ya tengan) y dejar que el usuario
    recorte visualmente dentro del navegador hasta el recuadro
    2200×410px (proporción fija ~5.4:1, arrastrar/hacer zoom para elegir
    el área) — la app solo exporta el recorte final como PNG a esa
    resolución, no interpreta ni extrae contenido del documento (eso
    seguiría siendo frágil e innecesario, como ya se descartó arriba).
    - Si es PDF: renderizar la primera página como imagen dentro del
      navegador (librería tipo `pdf.js`) para poder recortarla igual que una
      imagen — no requiere backend ni parsing de texto/layout.
    - Si es imagen (PNG/JPG) de mayor resolución: recorte directo con la
      misma UI, sin paso de renderizado previo.
    - Librería candidata para el recorte (a evaluar antes de implementar,
      no instalar sin consultar por regla del proyecto): `react-easy-crop`
      o `cropperjs`, con aspect ratio fijo 2200:410.
  - Si el campo está vacío, se sigue armando el encabezado con los campos
    estructurados existentes (nombre, RIF/documento fiscal, dirección,
    teléfono, logo) — ese sigue siendo el default recomendado.
  - Afecta: `nominaPDF.js`, `ReceiptPreview.jsx`, `printReciboCobranza.jsx`,
    `useInstitucionPDF.js`, `useLogosRecibo.js`, `Configuracion.jsx` (nuevo
    uploader) — mismo patrón que los logos ya existentes.

### Fase B — Aislar el convenio de nómina AVEC como plugin opt-in — ✅ IMPLEMENTADA PARCIALMENTE (2026-09-04)

**Estado real tras implementar** (léase antes del plan original de abajo, que
describía la intención — esto es lo que quedó en el código):

- `constants/avec.js` → dividido. `constants/convenios/avec_ve.js` (nuevo)
  contiene solo Capa 2: `CATEGORIAS_DOCENTE`, `PRIMA_DOCENTE_PCT`,
  `calcPrimaDocente()`, `calcSueldoBase()` (deriva el sueldo por categoría —
  es Capa 2.5, ver más abajo) y `buildCategoriasDefault()`. `avec.js` queda
  como motor genérico (Capa 1 + Capa 3) y re-exporta `CATEGORIAS_DOCENTE`/
  `calcSueldoBase` desde el plugin para no romper a los 5 importadores reales
  (`Pagos.jsx`, `EmpleadoForm.jsx`, `useNomina.js`, `useRecibo.js`,
  `nominaPDF.js` — verificado por grep de todo `src/`, no son 6 como se
  asumió en el plan original).
- `calcAVEC(sueldoBase, categoria, anosServicio, numeroHijos, titulo,
  convenioNomina = 'avec_ve')` — nuevo 6º parámetro opcional, default
  `'avec_ve'` para que los 5 importadores que no lo pasan mantengan el
  comportamiento exacto de antes (verificado con fixture, ver abajo). Con
  `'generico'`, `primaDoc`/`primaGeo` dan 0 y el resto de Capa 1/3 se calcula
  igual.
- `ConfiguracionSistema.convenio_nomina` (migración `0025`, choices
  `generico`/`avec_ve`, default `generico`) + migración de datos `0026` que
  fija `'avec_ve'` en los colegios ya en producción. Se decidió que el campo
  vive en `ConfiguracionSistema` y no en `Sede` (multisede): es el único eje
  que el código realmente lee hoy (`.first()` en ~20 sitios); `Sede` tiene un
  `OneToOneField` opcional hacia `ConfiguracionSistema`
  (`multisede/models.py:19-24`) que **ningún** consumidor usa todavía — mismo
  patrón de deuda ya anotado para `ConfiguracionGrado` más abajo. Retomar
  cuando se aborde multi-sede real.
- `EmpleadoForm.jsx` y `Pagos.jsx`: únicos dos puntos condicionados por
  `convenio_nomina` (selector de categoría / tabla AVEC de sueldo por
  categoría en la config de cesta ticket). `useNomina.js`, `useRecibo.js` y
  `nominaPDF.js` no tocan Capa 2 (verificado) — no se modificaron.
- **`ConceptoNomina` fue rediseñado pero NO conectado a ningún cálculo
  todavía** — esto es menos de lo que sugería el plan original ("conectar
  `ConceptoNomina` como motor genérico de antigüedad/hijos/postgrado"). Lo
  que se hizo: el modelo ahora tiene los campos para representarlo
  (`configuracion`, `convenio`, `base_calculo`, `concepto_referencia`,
  `moneda`, `alcance_personal`, `orden_aplicacion`, `vigente_desde/hasta`,
  `activo`), pero sigue sin UI para crear/editar filas ni sin que
  `calcAVEC`/`Pagos.jsx` las lean — Capa 1 (antigüedad, hijos, asistencial,
  postgrado) sigue siendo la fórmula fija de `avec.js`, ahora disponible para
  cualquier convenio pero no configurable por colegio todavía. Verificado
  antes del rediseño: el modelo no tenía ninguna FK entrante en todo el
  proyecto (solo registrado en `admin.py`), así que el rediseño no requirió
  migrar datos.
- Sueldo base genérico (Capa 2.5): no hizo falta agregar un campo nuevo —
  `rrhh.Empleado.sueldo_base` ya existía (`rrhh/models.py:65`). Con
  `convenio_nomina='generico'`, `Pagos.jsx`/`EmpleadoForm.jsx` usan ese campo
  directo en vez de derivarlo de la tabla de categorías.
- Regresión numérica: `scripts/verificar-calcavec.mjs` + fixture congelado en
  `src/constants/__fixtures__/calcAVEC.fixture.json` (7 casos, uno por
  categoría AVEC) — confirma que `calcAVEC` con `convenio_nomina='avec_ve'`
  da exactamente los mismos 14 campos que antes del refactor, y que
  `'generico'` anula `primaDoc`/`primaGeo` sin tocar el resto. No se agregó
  un test runner (vitest/jest) al frontend — sigue sin haber ninguno en el
  proyecto — el script corre con `node` usando la API `ssrLoadModule` de
  Vite (ya es devDependency) para no cambiar el stack sin consultar.
- Backend: `rrhh` no tenía ningún test (confirmado) — se agregó
  `rrhh/tests.py` cubriendo la sincronización `rrhh.Empleado` →
  `nomina.Empleado` (sin cobertura previa) y que `categoria_docente` acepta
  cualquier texto (ver bug de abajo). Regresión: 280 tests en baseline
  (`nomina rrhh cobranza portal secretaria multisede`, antes de estos
  cambios) → **286 tests tras el cambio (280 + 6 nuevos de `rrhh/tests.py`),
  0 fallos** — mismo comando, ambas corridas con `OK`.
- **Bugs encontrados durante la investigación (no corregidos, fuera de
  alcance de esta fase)**:
  - `nominaPDF.js` lee `calc.primaDiscapacidad` (en `_buildReciboAVECDoc`),
    un campo que `calcAVEC()` **nunca retornó** — siempre da 0
    (`parseFloat(undefined) || 0`). No es un bug introducido por esta fase,
    ya existía.
  - `rrhh.Empleado.categoria_docente` es `CharField` **sin `choices`**
    (`rrhh/models.py:54`) — texto libre, desacoplado de la constante
    `CATEGORIAS_DOCENTE` del frontend. Un valor mal escrito ahí no rompe nada
    visualmente pero calcula `primaDoc=0` en `calcAVEC` (categoría no
    encontrada en `PRIMA_DOCENTE_PCT`) sin ningún aviso.
  - ~~`RegistroNomina` no tiene ningún campo de estado (`cerrado`/`emitido`)~~
    — **resuelto (2026-09-04, ver abajo)**.

**Continuación (2026-09-04) — estado de RegistroNomina + ConceptoNomina
conectado a un cálculo real**:

- `RegistroNomina.estado` (choices `abierto`/`cerrado`, default `abierto`,
  migración `0009`). El signal `post_save` de `nomina.Empleado`
  (`nomina/models.py:170-186`) ahora excluye `estado='cerrado'` de la
  recalculación automática (`.exclude(estado='cerrado')`). Acciones nuevas en
  `RegistroNominaViewSet`: `POST /api/nomina/registros/<id>/cerrar/` y
  `.../reabrir/` — mismo patrón que `desactivar`/`reactivar` en
  `rrhh.EmpleadoViewSet`. `reabrir` es una acción explícita de administrador
  (no hay reapertura automática) porque vuelve a exponer el registro al
  recálculo del signal.
- `ConceptoNomina.codigo` (choices `ANTIGUEDAD_PCT_ANIO`, `HIJO_FIJO`,
  `ASISTENCIAL_FIJO`, o vacío = concepto libre sin efecto en el cálculo,
  migración `0009`). **Postgrado NO tiene código** — es una tabla por título
  (DR/PHD/MSC/ESP/LEM/LIC/PROF/TSU/BACH), no un escalar, y forzarlo en
  `ConceptoNomina` (una fila = un número) habría requerido remodelar el
  campo o crear una fila por título; queda como deuda separada, no resuelta
  aquí.
- Backend: `ConceptoNominaViewSet` nuevo (`nomina/views.py`), CRUD completo,
  filtrable por `?activo=1&convenio=` (convenio vacío = universal). Ruta:
  `/api/nomina/conceptos/`. Permiso `IsSystemAdminOrDirector`, igual que el
  resto de nómina.
- Frontend: `calcAVEC(..., convenioNomina, conceptosUniversales = {})` — 7º
  parámetro opcional. Si `conceptosUniversales[CODIGO]` existe, sustituye la
  constante hardcodeada (`PRIMA_ASISTENCIAL_FIJA`, `PRIMA_HIJO_FIJA`, o el 1%
  fijo de `calcPrimaAntiguedad`); si no, se comporta exactamente igual que
  antes (verificado con el fixture — ver abajo). `loadConceptosUniversales()`
  (nuevo en `avec.js`) trae los conceptos activos y universales del backend y
  arma el lookup por `codigo`. `Pagos.jsx` lo carga una vez al montar y lo
  pasa a los 3 puntos que llaman a `calcAVEC`.
- **No se construyó una pantalla nueva para crear/editar `ConceptoNomina`** —
  el modelo ya estaba registrado en el admin de Django
  (`nomina/admin.py:5`), así que un administrador ya puede configurar estos
  3 conceptos hoy mismo desde `/admin/`. Una UI dedicada en el panel (con el
  estándar responsive del proyecto) queda pendiente si se decide que vale la
  pena antes de tener colegios genéricos reales usándolo.
- Regresión: `scripts/verificar-calcavec.mjs` ahora también verifica que un
  `conceptosUniversales` con valores distintos a los defaults cambia
  `primaAnt`/`primaAsis` exactamente como se espera (caso D-I S/C con 2%/año
  y prima asistencial de 25 en vez de 17.50) — sigue en verde junto con los
  otros dos checks (fixture AVEC intacto + genérico sin prima de convenio).
- Tests backend nuevos en `nomina/tests.py`: `EstadoRegistroNominaTest` (4
  casos: default abierto, el signal sí recalcula abierto, el signal NO
  recalcula cerrado, acciones `cerrar`/`reabrir`) y
  `ConceptoNominaViewSetTest` (autenticación requerida, creación, filtro por
  `activo`/`convenio`). `nomina` pasó de 10 a 18 tests, todos en verde.

**Plan original (para referencia — ver arriba lo que realmente se
implementó)**:

**Qué haría**: sacar toda la lógica específica del convenio colectivo
AVEC/MPPE (hoy hardcodeada y activa siempre para cualquier colegio) de la
ruta por defecto del sistema, y dejarla como un módulo opcional que solo se
activa para los colegios afiliados a AVEC. Un colegio no-AVEC no debe ver
categorías docentes D-I...D-VI, ni que el sistema le calcule SSO/SPF/FAOV
(ley venezolana), ni las tablas `PRIMA_DOCENTE_PCT`/`POSTGRADO_PCT` —  esos
colegios usan el motor de nómina genérico que ya existe en el backend
(`ParametroLegalNomina`), configurable libremente por el propio admin del
colegio (sus propios porcentajes/conceptos, sin nombres venezolanos
quemados).

**Cómo funcionaría**:
1. `ConfiguracionSistema.convenio_nomina` — campo nuevo (`'generico'` por
   defecto, `'avec_ve'` para los colegios AVEC actuales). Es el interruptor
   único que decide qué motor se usa; se setea una sola vez en Configuración,
   no por empleado ni por recibo individual.
2. `constants/avec.js` se mueve a `constants/convenios/avec_ve.js` — mismo
   código (`calcAVEC`, tablas de porcentajes, `CATEGORIAS_DOCENTE`), solo
   reubicado para que quede claro que es un módulo opcional y no el default.
3. Los componentes de nómina (formulario de empleado, cálculo de recibo,
   `nominaPDF.js`) leen `convenio_nomina` desde la config del colegio:
   - Si es `'avec_ve'` → renderizan el selector de categoría docente D-I..D-VI,
     usan `calcAVEC()` y muestran el desglose de primas/SSO/SPF/FAOV, igual
     que hoy (cero cambio de comportamiento para los colegios AVEC actuales).
   - Si es `'generico'` → esos campos/cálculos no se muestran; el sueldo y
     las deducciones salen enteramente del motor `ParametroLegalNomina` del
     backend (el mismo que ya usa `RegistroNominaViewSet.calcular_deducciones`),
     sin ningún nombre ni porcentaje venezolano de por medio.
4. El backend no necesita un motor nuevo — `ParametroLegalNomina` ya es
   genérico. Este cambio es principalmente de **frontend + un campo de
   configuración**: dejar de asumir AVEC siempre y consultar el interruptor
   antes de mostrar/calcular.
5. Migración de datos: al desplegar, el/los colegio(s) AVEC existentes deben
   quedar con `convenio_nomina='avec_ve'` explícito (no puede quedar nulo ni
   inferirse), para que su flujo actual no cambie ni un pixel.
6. Alto riesgo por tocar cálculos de dinero real — requiere regresión sobre
   los 141 tests existentes antes y después de cada cambio de esta fase, y
   ojalá casos de prueba nuevos que cubran ambos valores de `convenio_nomina`.

**Corrección (2026-09-04, observación del usuario)**: el plan de arriba
mezclaba dos cosas distintas bajo "AVEC". Al revisar `nomina/models.py`
(`ParametroLegalNomina`/`RegistroNomina`, el supuesto motor "genérico") se
confirma que en realidad son **tres capas**, no dos:

- **Capa 1 — Beneficios universales de RRHH** (deberían existir para
  *cualquier* colegio, no son un privilegio de AVEC): prima por antigüedad
  (% por año de servicio), asignación por hijos (monto fijo por hijo),
  posiblemente prima por título/postgrado. Hoy solo existen hardcodeadas
  dentro de `calcAVEC()` en `avec.js` — ningún colegio no-AVEC puede
  configurarlas, aunque las necesite. El modelo `ConceptoNomina`
  (asignación/deducción, porcentaje o monto fijo) ya existe para esto en el
  backend pero está huérfano (sin conectar a `calcular_deducciones()`).
- **Capa 2 — Escala/convenio específico de AVEC**: la tabla de categorías
  docentes D-I...D-VI con los porcentajes exactos que negocia AVEC/MPPE, y
  los porcentajes de postgrado tal como los define ese convenio. Esto sí es
  exclusivo de colegios afiliados a AVEC — un colegio no afiliado no tiene
  "categoría D-III", tiene su propia escala salarial (o ninguna).
- **Capa 3 — Deducciones legales de Venezuela**: SSO/SPF/FAOV (frontend) o
  SSO/LPH (backend, `ParametroLegalNomina`) — son ley venezolana, no de
  AVEC. Un colegio venezolano no afiliado a AVEC *igual* las paga.
  **Corrección (2026-09-04): el software es solo para Venezuela**, así que
  esta capa no necesita ningún flag de país — se calcula siempre, para todo
  colegio, afiliado o no a AVEC. No es deuda a resolver, ya funciona como
  debe (queda descrito aquí solo para que quede claro que no es parte del
  plugin AVEC, es universal dentro de este software).

**Implicación para el plan**: el interruptor `convenio_nomina` solo debe
activar/desactivar la Capa 2 (la escala AVEC). La Capa 1 necesita su propia
configuración independiente; la Capa 3 no necesita ningún cambio (ya aplica
siempre, correctamente):
- Capa 1 → conectar `ConceptoNomina` como el motor genérico de
  antigüedad/hijos/postgrado, editable por cualquier colegio (no requiere
  ser AVEC para tener prima por hijos).
- Capa 3 → sin cambios, sigue calculándose siempre para todo colegio.
Esto evita el error de asumir que "colegio no-AVEC" implica "sin antigüedad
ni prima por hijos" — eso rompería la propuesta de valor para colegios no
afiliados que sí quieren esos beneficios, solo que con sus propios montos.

**Contenido real del plugin AVEC** (`constants/convenios/avec_ve.js` —
solo Capa 2, exclusivo de colegios afiliados; todo lo demás se saca de aquí
y pasa a configuración genérica):

- `CATEGORIAS_DOCENTE` — la lista fija `['D-I S/C', 'D-I', 'D-II', 'D-III',
  'D-IV', 'D-V', 'D-VI']`. Un colegio no-AVEC no tiene estas categorías.
- `PRIMA_DOCENTE_PCT` — el % sobre sueldo base que corresponde a cada
  categoría, según lo negocia AVEC/MPPE (de 0% en D-I S/C hasta 10% en D-VI).
- El selector de categoría docente en el formulario de empleado (solo
  visible si `convenio_nomina === 'avec_ve'`).
- La parte de `calcAVEC()` que aplica `pctDoc`/`primaDoc`/`primaGeo` (el
  `[DEUDA]` ya anotado de que `primaGeo` se asume igual a `primaDoc` —
  pendiente verificar tabla MPPE por zona — viaja con el plugin, sigue
  siendo deuda técnica exclusiva de AVEC).

**Lo que se saca del plugin y pasa a ser configuración genérica** (para que
cualquier colegio, AVEC o no, pueda tenerlo con sus propios valores):

- Capa 1 → vía `ConceptoNomina` (conectar, hoy huérfano):
  - `calcPrimaAntiguedad()` (hoy fijo: 1% del sueldo base por año, tope
    100%) — pasa a ser un `ConceptoNomina` tipo asignación, % configurable
    por colegio en vez de la fórmula fija de AVEC.
  - `PRIMA_HIJO_FIJA` (hoy fijo: 12.50 USD por hijo) — `ConceptoNomina` tipo
    asignación, monto fijo configurable por colegio.
  - `PRIMA_ASISTENCIAL_FIJA` (hoy fijo: 17.50 USD) — mismo tratamiento,
    monto configurable.
  - `POSTGRADO_PCT`/`calcPrimaPostgrado()` (tabla DR/PHD/MSC/ESP/LEM/LIC/
    PROF/TSU/BACH) — el *concepto* "prima por título" es universal, pero la
    tabla de porcentajes es la que negoció AVEC. Se ofrece como plantilla
    inicial sugerida al crear `ConceptoNomina` para un colegio AVEC (para no
    perder el dato), pero editable/reemplazable libremente por cualquier
    colegio.
- Capa 3 → atado a `pais` (Fase A), no al convenio:
  - `SSO_PCT`, `SSO_TOPE`, `SPF_PCT`, `FAOV_PCT` (frontend) y su equivalente
    `porcentaje_sso`/`porcentaje_lph` ya existente en `ParametroLegalNomina`
    (backend) — se calculan si `pais === 'VE'`, sin importar si el colegio
    está afiliado a AVEC o no.
- Fuera de la nómina, no es Capa 1/2/3, va a Fase A tal como ya estaba:
  `validarCedula()` (formato de documento de identidad, no es un beneficio
  de nómina).

### Fase C — Unificar el doble motor de nómina (frontend AVEC vs. backend genérico)
- Deuda ya anotada más abajo (sección AUDITORÍA NÓMINA/RRHH). Migrar a que el
  frontend solo pinte lo que devuelve `ParametroLegalNomina`, sin recalcular.

### Fuera de alcance de este roadmap
- Multi-sede (Fase 3 del CLAUDE.md del proyecto) es un problema distinto
  (tenancy dentro de un mismo cliente) — no se mezcla con esta genericidad
  (un colegio, un solo cliente, sin AVEC/Venezuela hardcodeado).

## ASSETS — BARRA SUPERIOR (acabado visual + símbolo de marca)

- **Solo se copió la variante "paper" (clara) del símbolo Octopus**
  (`src/assets/octopus-symbol.svg` / `.png`, desde `brand_pkg_D/01_symbol/`).
  El paquete de origen trae 4 variantes (`ink`, `ink_on_paper`, `paper`,
  `paper_on_ink`) pensadas para distintos fondos. Si en el futuro el header
  deja de ser oscuro (tema claro, otra sede con paleta distinta), esta
  variante dejará de tener contraste suficiente y habrá que traer la variante
  correspondiente — no generarla editando el SVG actual.
- **El PNG (`octopus-symbol.png`, 512px) se copió pero no se usa** — el
  componente importa solo el SVG (D2 de la sesión). Queda en el repo "por si"
  se necesita un raster; si nunca se usa, es peso muerto a limpiar.
- **El degradado del header vive en dos lugares con distinta alpha** (vigente
  tras migrar a 4 paradas animadas `--topbar-c1..c4`): los tokens base
  (opacos, para el respaldo sin `backdrop-filter` y para `@media print`) y los
  valores `rgba(12,130,141,0.88)` / `rgba(11,122,114,0.88)` /
  `rgba(10,109,119,0.88)` / `rgba(10,107,131,0.88)` hardcodeados dentro del
  bloque `@supports` en `index.css` (no se pudo expresar la alpha como token
  porque los tokens base están en hex, no en canales rgb separados). Si el
  color de marca cambia, hay que actualizar ambos lugares a mano.
- **Esquinas superiores redondeadas del panel de contenido (PASO 6, sesión
  2026-08-28)**: se implementó sin envolver sidebar+main en un contenedor
  común ni agregar `overflow:hidden` nuevo (el `overflow:hidden` del
  contenedor de contenido ya existía de antes y no recorta `position:fixed`
  por especificación CSS al no haber `transform` de por medio). En su lugar,
  cada panel (`Sidebar.jsx`, contenedor de contenido en `MainLayout.jsx`)
  redondea su propia esquina sobre su propio fondo. Efecto secundario: el
  fondo del `<div>` raíz de `MainLayout` pasó de `var(--bg)` a
  `var(--topbar-c3)` (oscuro) para que se note el redondeo en el hueco que
  queda entre la barra y el panel — si algún día se agrega contenido visible
  directamente en ese `<div>` raíz (fuera de header/sidebar/contenido), habrá
  que revisar que no quede sobre fondo oscuro sin querer.
- **Primer intento del redondeo (mismo PASO 6) dejaba el contenedor de
  contenido arrancando en `y=0`** (con `h-dvh` y el offset del topbar aplicado
  solo como `padding-top` en `<main>`, para que el contenido "pasara detrás"
  del header traslúcido — diseño de una tarea previa de blur/profundidad).
  Como el header (`position:fixed`, opaco/semi-opaco) se pinta encima, la
  esquina redondeada del contenedor quedaba oculta debajo del header y nunca
  se veía — solo se notaba la del Sidebar, que sí arranca en
  `top-[var(--topbar-h)]`. Corregido dándole al contenedor de contenido el
  mismo offset (`mt-[var(--topbar-h)]` + altura `calc(100dvh - var(--topbar-h))`
  en vez de `h-dvh` + padding). **Resolución aplicada**: la zona fuera del
  redondeo se pinta con la misma superficie del header (`.topbar-surface`) para
  conservar la sensación de continuidad visual y mantener el efecto de
  profundidad sin exigir que el contenido pase detrás del header. El
  `backdrop-filter` del bloque `@supports` queda como un pequeño ajuste de
  profundidad para la superficie del topbar y el borde de costura, sin depender
  de que haya contenido real detrás del header; por eso ya no es un efecto
  inocuo ni roto, sino un detalle de acabado del mismo sistema visual.

## SISTEMA DE BOTONES/CONTROLES (auditoría 2026-08-29)

- **`.label`, `.input` y `.btn-primary` estaban muertos** (0 usos en `src/`,
  solo la propia definición en `index.css`) y usaban paleta azul/gris de
  Tailwind por defecto en vez de los tokens de marca (`--pb`, `--jet`,
  `--border`). Se corrigieron para usar los tokens y se agregó un sistema
  base (`.btn`, `.btn-sm`, `.btn-secondary`, `.btn-ghost`, `.btn-danger`)
  con tamaño táctil mínimo (40px base / 32px `.btn-sm`), `focus-visible`
  accesible y `disabled` consistente.
- **Ninguna de las clases nuevas está adoptada todavía en el JSX.** Los 604
  `<button>` de `src/` siguen resolviéndose con utilidades Tailwind sueltas
  (`bg-[var(--pb)] ...` repetido 155 veces en 100 archivos distintos, y
  variantes de borde/hover ad-hoc por módulo). Migrar cada botón a
  `.btn .btn-primary|.btn-secondary|.btn-ghost|.btn-danger [.btn-sm]` es
  trabajo aparte (~600 sitios), fuera del alcance de esta auditoría porque
  implica tocar JSX en casi todos los módulos, no solo `index.css`.
  Recomendado: migrar módulo por módulo empezando por los modales (mayor
  densidad de botones repetidos: cantina, portal, portal-docente, sistemas,
  reportes) y, si el volumen lo justifica, extraer un componente
  `src/components/ui/Button.jsx` que envuelva estas clases en vez de escribir
  `className="btn btn-primary"` a mano en cada sitio.
- **Variante destructiva inconsistente en JSX:** varios modales de
  eliminar/rechazar usan `bg-red-*` de Tailwind en vez de `--red` de marca.
  Se resuelve al migrar a `.btn-danger`, no se tocó en esta pasada.

## MÓDULO COBRANZA

### 🔴 CRÍTICO

1. **Componente Monolítico (1100+ líneas)** — ✅ RESUELTO
   - Cobranza.jsx reducido a ~470 líneas (solo orquestación/lógica)
   - CobranzaStep1.jsx, CobranzaStep2.jsx, ResumenPago.jsx extraídos e integrados

2. **Manejo de Estado Fragmentado** — ⏳ PENDIENTE
   - 12+ useState calls, cascadas de re-renders (11 setXxx en serie tras registrar pago)
   - Solución propuesta: `useReducer` para agrupar transiciones de reset/selección
   - No implementado: cambio de mayor riesgo, requiere pruebas de regresión más profundas

### 🟡 MEDIO

3. ✅ Sticky sidebar sin max-height — corregido (`maxHeight: calc(100vh - 82px)` + scroll)
4. ✅ Grid 3 columnas se comprime en 360px — corregido (`grid-cols-2 sm:grid-cols-3`)
5. ✅ Validación de tasa BCV — ya estaba guardada con `tasa > 0` en todos los puntos de división
6. ✅ Errores genéricos en catch — mensaje específico para error de red sin respuesta
7. ✅ Búsqueda sin feedback visual completo — borde azul en input mientras `loadingBusqueda`

### 🟢 MENOR

8. ✅ Duplicación de fmt/fmtN/fmtZ — centralizado en `utils/formato.js`
9. ⏳ Sin skeleton loaders en Step 1 — pendiente (spinner simple es aceptable por ahora)
10. ✅ Casos edge sin testing — cobertura frontend agregada (2026-09-08, ver
    "INFRAESTRUCTURA DE TESTING FRONTEND" más abajo): `Cobranza.test.jsx` cubre
    el escenario de abono parcial forzando divisas.

11. ⏳ **`components/DecimalInput.jsx` no reenvía `aria-label` al `<input>`
    real** (descubierto 2026-09-08 al escribir `Cobranza.test.jsx`: el
    selector `getByLabelText` no encontraba el campo pese a que
    `CobranzaStep1.jsx`/`CobranzaStep2.jsx` sí le pasan `aria-label` en cada
    uso). El componente solo destructura `{ value, onChange, className, style,
    placeholder, autoFocus, max }` — cualquier otra prop, incluido
    `aria-label`, se descarta silenciosamente en vez de reenviarse al
    `<input>`. Afecta a **todos** los montos de esta pantalla (parcial de
    mensualidad/inscripción/solvencia/proyecto de inversión, línea de pago,
    tasa retroactiva) y a cualquier otro módulo que use `DecimalInput` con
    `aria-label` — son inaccesibles para lectores de pantalla pese a que el
    código aparenta tener las etiquetas puestas. No corregido (fuera del
    alcance del bug de abono parcial); el fix es agregar
    `aria-label`/`aria-describedby` (y en general spread de props extra) al
    `<input>` interno de `DecimalInput.jsx`.

## FASE 2 — SMARTDATEINPUT ✅

Componente SmartDateInput.jsx con máscara, autocorrección, validación.
Lint limpio, patrón de sincronización de estado corregido (sin `useEffect`+`setState`).

Aplicado en: Cobranza (PasoAlumno), Inscripciones, Auditoria, y ahora **ListaAlumnos**
(ModalEditarAlumno, ModalRegistrarAlumno — campo "Fecha de Nacimiento").

Aplicar a otros módulos (pendiente, fuera de alcance de esta auditoría):
Boletín, Asistencia

## MÓDULO LISTA ALUMNOS

### Cambio de negocio 2026-07-11 — Fecha de nacimiento ya no es obligatoria

- Alcance: crear alumno (`ModalRegistrarAlumno`) y editar alumno (`ModalEditarAlumno`) desde Lista de Alumnos. **No** se tocó el wizard de inscripción (`PasoAlumno.jsx`, `ModalCompletarAlumno.jsx`, `inscripcionValidacion.js`), que sigue exigiéndola — decisión explícita del usuario, pendiente de confirmar si también debe relajarse ahí.
- Backend: `Alumno.fecha_nacimiento` pasó de `DateField()` a `DateField(null=True, blank=True)` (migración `secretaria/0012_alumno_fecha_nacimiento_opcional.py`, aplicada). `AlumnoSerializer` (creación) hereda `required=False`/`allow_null=True` automáticamente del modelo; `AlumnoUpdateSerializer` ya lo permitía.
- Se corrigió `cobranza/utils.py` (generación de PDF de ficha del alumno): llamaba `alumno.fecha_nacimiento.strftime(...)` sin guardas — ahora muestra "No especificada" si es `None`.
- `useAlumnos.js::handleRegister` ahora envía `null` en vez de `""` cuando el campo queda vacío (mismo patrón que `handleSaveEdit`, que ya lo hacía).
- 🟡 Pendiente de revisar si aplica: cualquier otro reporte/PDF/exportación que asuma `fecha_nacimiento` no nulo (se auditó `cobranza/utils.py`; no se encontraron otros usos de `.strftime()`/aritmética directa sobre el campo en el backend al momento de este cambio, pero conviene revisar de nuevo si se agregan reportes nuevos).

### Bugs corregidos 2026-07-11

- ✅ **Fecha de nacimiento "desaparecía" al reabrir Editar Información**: no era un problema de guardado — `SmartDateInput.jsx` inicializaba su estado interno `display` en `""` y solo lo sincronizaba con la prop `value` cuando ésta *cambiaba* tras el montaje. Como `ModalEditarAlumno` se desmonta/remonta en cada apertura (render condicional en `ListaAlumnos.jsx`), cada apertura era un "primer render" y el campo nunca se pintaba con la fecha ya persistida en el backend. Corregido con inicialización perezosa de `display` a partir de `value`. Afecta también a `ModalRegistrarAlumno` y el wizard de inscripción, que comparten el componente.
- ✅ **Modal de Editar Información se cerraba solo mientras se editaba**: el fondo (`backdrop`) usaba `onClick={onClose}`, que se dispara con cualquier `click` — incluido el que el navegador genera cuando el usuario selecciona texto arrastrando el mouse desde un input (ej. "Dirección") y suelta el botón fuera del modal. Corregido en `ModalEditarAlumno.jsx` con detección `mousedown`+`mouseup` sobre el backdrop mismo (`e.target === e.currentTarget` en ambos eventos), en vez de un solo `onClick`.

## PAGINACIÓN DE LISTADOS 2026-07-12

### Alcance implementado

Paginación server-side (DRF `PageNumberPagination`, `page_size=20`, `page_size_query_param=page_size`, `max_page_size=100`) en las 3 listas de mayor volumen:

- **Alumnos** (`AlumnoListView`, `secretaria/alumnos/`) + `useAlumnos.js` + `ListaAlumnos.jsx`
- **Representantes** (`RepresentanteViewSet`, `secretaria/representantes/`) + `useRepresentantes.js` + `Representantes.jsx`
- **Morosos** (`ListaMorososView`, `cobranza/morosos/` — es `APIView`, se paginó manualmente instanciando el paginador) + `useMorosos.js` + `Morosos.jsx`

Clase de paginación centralizada en `octopus-api/config/pagination.py` (`StandardResultsPagination`), reutilizable para futuras listas.
Componente reutilizable `octopus-frontend/src/components/shared/Pagination.jsx` (Anterior/Siguiente + números de página, mismo estilo visual que ya usaba `Comprobantes.jsx`).

Cambiar la búsqueda o cualquier filtro reinicia siempre a la página 1 (wrapeando los setters de `busqueda`/`mostrarInactivos`/`minHijos` dentro de cada hook). Si la página actual queda fuera de rango tras una mutación (ej. retirar el último alumno de la última página → DRF responde 404 "Invalid page"), el hook vuelve automáticamente a la página 1 en vez de mostrar un error.

**Morosos — cuidado con las tarjetas de resumen financiero**: `MorososSummary` (deuda total, solvencia adeudada) mostraba totales calculados con `.reduce()` sobre el array `alumnos` en el frontend. Al paginar, ese array pasó a contener solo la página actual (20 filas), lo que habría mostrado montos truncados/incorrectos. Se corrigió agregando `total_deuda_usd` y `total_solvencia_usd` al backend (`qs.aggregate(Sum(...))` sobre el queryset completo, antes de paginar) y el frontend ahora lee esos campos en vez de recalcular sobre la página visible. Si se pagina alguna otra lista con tarjetas de totales agregados, revisar el mismo patrón.

Se detectaron y corrigieron dos consumidores adicionales de `secretaria/alumnos/` que esperaban un array plano y se habrían roto con la respuesta paginada `{count, next, previous, results}`: `PasoAlumno.jsx` (wizard de inscripción, búsqueda de hijos por representante) y `useBoletin.js` (búsqueda de alumno para boletín). Ambos ahora leen `res.data?.results ?? res.data ?? []`.

### Fuera de alcance (decisión explícita, no paginado)

- **Nómina/Empleados** (`EmpleadoViewSet`, `useNomina.js`): dataset típicamente pequeño (personal de un colegio) y ya usa tabs (Docente/Apoyo/Administrativo) con filtrado client-side sobre el array completo (`empleadosPorTab` en `useNomina.js`). Paginar el endpoint rompería ese filtrado por tab sin una relectura de arquitectura (habría que paginar por tab en el backend). Se dejó fuera por desproporción costo/beneficio; revisar si la nómina crece significativamente.
- **Notas** (`NotasGradoView`) y **Asistencia** (`AsistenciaView`), en `academico/views.py`: no son listados generales, son grillas acotadas a un solo `grado_seccion` (típicamente ≤40 alumnos) que el docente carga y guarda en bloque de una sola vez. Paginar rompería el flujo de "ver y guardar todo el curso junto".

### 🟡 Pendiente — mismo patrón de cierre en otros modales

El `onClick={onClose}` en el backdrop (vulnerable a la misma selección-de-texto-que-cierra) sigue presente, sin corregir, en ~19 modales más del proyecto (`ModalAjustarMensualidades`, `ModalRegistrarAlumno`, `ModalAjustarInscripcion`, `ModalRetirar`, `ModalAsignarGrado`, `ModalRepresentante`, modales de horarios/nómina/sistemas, etc.). No se tocaron en esta pasada por estar fuera del alcance solicitado (solo Lista de Alumnos). Si se repite la queja en otro módulo, aplicar el mismo fix de `mousedown`/`mouseup`, idealmente extrayéndolo a un hook o componente `ModalBackdrop` reutilizable en vez de duplicarlo modal por modal.

Auditoría 2026-07-02. Resuelto en esta pasada:
- ✅ Migración de `DatePickerES` (sin portal, se recortaba en modales con `overflow-y-auto`) a `SmartDateInput` en ModalEditarAlumno y ModalRegistrarAlumno.
- ✅ Focus trap + cierre con Escape agregado a ModalRetirar y ModalConfirmarReactivar (antes inconsistente con el resto de modales del módulo).
- ✅ Cierre al hacer click fuera del modal, homologado en los 6 modales del módulo (antes solo lo tenía SidebarFichaAlumno).
- ✅ `handleExportExcel` (useAlumnos.js) usa `parseApiError` en vez de mensaje genérico fijo.
- ✅ `sincronizarTasa` (cobranza.service.js) ahora acepta `signal` opcional, consistente con el resto del servicio.

### 🟢 MENOR — pendiente, fuera de alcance

- `useMensualidadesAlumno.handleOpenModal` no usa `AbortController`: si el usuario abre la ficha de un alumno y rápido abre la de otro, la respuesta tardía puede sobrescribir los datos mostrados (condición de carrera de bajo impacto).
- No existe `alumnos.service.js`: las llamadas a `secretaria/alumnos/...` están inline en `useAlumnos.js`, a diferencia del dominio "cobranza" que sí tiene capa de servicio dedicada.
- Arrays/objetos literales recreados en cada render sin memoizar (array de campos del representante en `ModalRegistrarAlumno`, "Detalles Académicos" en `SidebarFichaAlumno`) — costo trivial, no urgente.
- Tabla de alumnos usa `overflow-x-auto` + `min-w-[700px]`: funciona pero implica scroll horizontal obligatorio en <700px, sin vista de tarjetas alternativa para mobile puro.

## MÓDULO NOMINA

Auditoría 2026-07-02. Resuelto en esta pasada:
- ✅ `fecha_ingreso` (Docente/Administrativo/Apoyo) migrado de `<input>` texto plano a `SmartDateInput` en `EmpleadoForm.jsx`. El estado se guarda como ISO (`yyyy-MM-dd`), igual que la API — se eliminó `normalizeFechas` en `useNomina.js`, que quedó obsoleta.
- ✅ Bug latente corregido de paso: al editar un empleado existente, `handleOpenEditModal` volcaba `emp.fecha_ingreso` (ISO, tal como lo devuelve la API) directamente al campo, pero `calcularAnosServicio` parseaba con formato `dd/MM/yyyy` — el cálculo de "años de servicio" fallaba silenciosamente en modo edición hasta que el usuario retipeaba la fecha. Ahora ambos usan ISO consistentemente.
- ✅ Cierre por clic en backdrop + focus trap (`useFocusTrap`, ya existente en el proyecto) agregado a `EmpleadoModal` y `ReciboModal` — antes solo cerraban con Escape o el botón X.
- ✅ `jsPDF`/`jspdf-autotable` (vía `utils/nominaPDF.js`) ahora se cargan con `import()` dinámico dentro de `handleGenerar` en `ReciboModal.jsx`, en vez de estar en el bundle inicial de la página Nomina. `fmtBs` se extrajo a `constants/nominaFmt.js` (sin dependencia de jsPDF) para que la UI en vivo del modal no dependa de la carga diferida. Verificado con `vite build`: `nominaPDF-*.js` (17.4 kB) quedó en un chunk separado del de `Nomina-*.js` (40.8 kB).
- ✅ Skeleton loader (`components/nomina/SkeletonFila.jsx`) reemplazó el spinner genérico de página completa en la carga inicial — ahora el header y las stat cards se muestran con placeholders en vez de ocultar toda la página.
- ✅ Validación inline por campo (nombre/apellido/cédula/cargo) en `EmpleadoForm.jsx`, además del toast existente — antes solo había `toast.warning` sin marcar el campo específico.

### 🟢 MENOR — pendiente, fuera de alcance

- Tabla de empleados sin paginación ni virtualización — aceptable para el volumen típico de nómina de un colegio, pero si algún colegio supera unos cientos de empleados convendría paginar.
- `ReciboModal` no se probó en un viewport real de 360-390px con teclado numérico abierto (solo revisión de código) — el diseño con `maxHeight: 92vh` + grillas responsive debería funcionar pero falta verificación manual en dispositivo/emulador.
- `eslint` reporta `react-hooks/set-state-in-effect` en `useNomina.js:90-94` (el `useEffect` de carga inicial llama `fetchData` directamente, que hace `setState` de forma síncrona). Es un patrón preexistente no introducido por esta auditoría; el mismo aviso ya se documentó como resuelto en Cobranza vía SmartDateInput — aplicar el mismo patrón de corrección aquí queda pendiente.
- ~~`utils/nominaPDF.js.bak` — archivo de respaldo suelto en el repo, no debería estar versionado.~~ ✅ RESUELTO (2026-08-27) — eliminado, confirmado sin ningún import en el repo.

## AUDITORÍA NÓMINA/RRHH — BUGS FINANCIEROS Y HARDCODEO (2026-08-27)

Auditoría solicitada por el usuario ("audita el módulo de Nómina y RRHH") sobre
`octopus-api/nomina/`, `octopus-api/rrhh/`, y los componentes/hooks/utils de
`octopus-frontend` del módulo. El usuario pidió corregir todo lo encontrado,
con cuidado de no romper flujos existentes. Verificado con `python manage.py
test nomina rrhh cobranza portal secretaria multisede` (141 tests, todos OK)
y `vite build` limpio tras cada tanda de cambios.

### 🔴 CRÍTICO — resueltos

1. **`nomina/utils.py::GeneradorArchivoBancario.generar_txt_banesco`** usaba una
   cuenta bancaria dummy fija (`"01340000000000000000"`) para *todos* los
   empleados en el archivo plano bancario, en vez de leer la cuenta real
   (`empleado.empleado_rrhh.numero_cuenta`). Función sin ningún caller en el
   repo (confirmado por grep) — quedó así como código muerto/WIP, sin haber
   llegado a producción, pero se corrigió antes de que alguien la conecte sin
   revisar. Ahora omite (y reporta) empleados sin cuenta vinculada en vez de
   generar una línea con datos falsos.

2. **Duplicación de ficha de nómina al editar la cédula en RRHH** —
   `rrhh/models.py::Empleado.save()` sincronizaba con `nomina.Empleado`
   buscando por `cedula`. Si se editaba la cédula de un empleado ya vinculado,
   no encontraba la ficha de nómina existente y creaba una segunda,
   dejando dos registros de nómina para un solo empleado real. Corregido:
   ahora busca primero por `empleado_rrhh_id` (el vínculo ya existente) y solo
   cae a buscar por cédula para el primer enlace. Además se agregó una
   validación a nivel de modelo (`nomina.Empleado.clean()`) que impide que dos
   fichas de nómina apunten al mismo `empleado_rrhh` — defensa en profundidad
   mientras no se audite la data existente para promover `empleado_rrhh` a
   `OneToOneField` real a nivel de BD (ver pendiente más abajo).

3. **Empleado "eliminado" seguía recibiendo nómina indefinidamente** —
   `useNomina.js` hacía `DELETE` físico sobre `rrhh.Empleado`. Como
   `nomina.Empleado.empleado_rrhh` usa `on_delete=SET_NULL` y
   `generar_lote` trata `empleado_rrhh__isnull=True` como "activo" (para
   soportar empleados de nómina históricos sin vínculo a RRHH), un empleado
   borrado quedaba indistinguible de esos históricos y seguía cobrando.
   Corregido: el botón "Eliminar" ahora hace baja lógica
   (`POST rrhh/empleados/<id>/desactivar/`, nuevo endpoint) en vez de `DELETE`
   físico — el campo `activo` (ya existía en el modelo, no se usaba) se pone
   en `False`, preservando el historial y evitando el problema de raíz.
   También se agregó `reactivar/`.

4. **`RegistroNominaViewSet` permitía editar/borrar recibos ya emitidos sin
   auditoría**, y `monto_cestaticket`/`bono_usd`/`tasa_pago_bono` no tenían
   `MinValueValidator` (permitían negativos). Corregido: el viewset ahora solo
   acepta `GET`/`POST` (`http_method_names`), y los tres campos tienen
   `MinValueValidator(0)`.

5. **Crash sin manejar si no hay `ParametroLegalNomina` vigente** —
   `calcular_deducciones()` hacía `Decimal * None` (`TypeError`) si no había
   parámetros configurados para el período, tumbando la generación completa
   del lote sin un mensaje útil. Corregido: ahora lanza `ValidationError` con
   mensaje explícito, y `generar_lote` la traduce a un 400 legible.

6. **`cobranza/views.py::EmitirSolvenciaManualView` tenía un método `put()`
   ajeno pegado por error** (probablemente un mal corte/pegado), que
   referenciaba `self.CLAVE` — atributo que no existe en esa clase (hubiera
   lanzado `AttributeError` si alguna vez se invocaba `PUT` sobre
   `emitir-solvencia-manual/`). Ese `put()` en realidad implementaba el guardado
   de `ConfigNominaView` (config de cesta ticket), que solo tenía `GET` — por
   lo que el botón "Guardar" de configuración de nómina en `Pagos.jsx` siempre
   fallaba con 405. Corregido moviendo el método a la clase correcta.

7. **Configuración de cesta ticket migrada de `localStorage` al backend** —
   decisión explícita del usuario. `constants/avec.js::loadCestaConfig/
   saveCestaConfig` ahora son `async` y usan `GET`/`PUT
   cobranza/config-nomina/` (el mismo endpoint que ya usaba `Pagos.jsx`, ahora
   arreglado — ver punto 6) en vez de `localStorage`. Se actualizó
   `ParametroGlobal.valor` de `CharField(max_length=255)` a `TextField` (el
   JSON de cesta ticket con las 7 categorías docentes supera fácilmente 255
   caracteres, lo que habría truncado/corrompido el guardado). `useRecibo.js`
   se adaptó al nuevo contrato async (antes llamaba `loadCestaConfig()` de
   forma síncrona dentro de un `useMemo`).

### 🟠 ALTO — resueltos

8. **Datos institucionales de un colegio específico hardcodeados en 4 lugares**
   (`nominaPDF.js` ×3, `ReceiptPreview.jsx` ×1) — dirección, RIF, teléfonos.
   Rompía el multi-tenant del SaaS: cualquier otro colegio recibía recibos con
   los datos de este colegio. Corregido: `useInstitucionPDF.js` ahora expone
   también `direccion`, `municipioEstado`, `telefono`, `rif` (ya existían como
   campos de `ConfiguracionSistema`, solo faltaba exponerlos), con los mismos
   valores que estaban hardcodeados como *fallback* — ningún colegio existente
   ve un cambio visual hasta que complete su propia ficha en Configuración.
   Se propagó el prop `institucion` también a `Recibos.jsx`/`ReceiptPreview.jsx`
   (antes no lo recibía en absoluto). El texto "AFILIADO A LA ASOCIACIÓN
   VENEZOLANA DE EDUCACIÓN CATÓLICA" y el "Código DEA" (sin campo de
   configuración disponible) se dejaron como boilerplate/omitidos — si se
   necesita parametrizar el código DEA por colegio, falta agregar el campo a
   `ConfiguracionSistema`.

9. **`rrhh/views.py::get_choices` devolvía una lista hardcodeada** de cargos
   distinta a `Empleado.TIPOS_PERSONAL` y al modelo `TipoCargo` ya existente
   (con su propio endpoint). Corregido: ahora lee `TipoCargo.objects.filter
   (activo=True)`. `Empleado.cargo` se dejó como texto libre (decisión
   explícita del usuario) — no se migró a FK.

10. **Matching de banco Bancaribe por texto/prefijo hardcodeado**
    (`numero_cuenta__startswith='0114'` / `banco__nombre__icontains=
    'bancaribe'`) en `preview_bancaribe`. Se agregó `BancoNomina.
    codigo_bancario` (campo nuevo, migración `rrhh/0009`) y se sumó como
    condición adicional (`banco__codigo_bancario='0114'`) sin quitar las
    anteriores — 100% aditivo, cero riesgo de dejar de matchear bancos ya
    configurados por nombre. Se agregó el campo al modal de banco en
    `Configuracion.jsx`.

11. **Baja de empleados como `DELETE` físico** — ver punto 3 (mismo fix).

12. **`nomina/tests.py` estaba vacío** (solo boilerplate) en un módulo
    financiero. Se agregaron 10 tests cubriendo: crash sin parámetro legal,
    pensionado sin deducciones, redondeo comercial, duplicado de
    `empleado_rrhh` bloqueado, permisos de `generar_lote`, lote con cero
    empleados, lote con período sin parámetros (400 limpio), y
    edición/borrado deshabilitados en `RegistroNominaViewSet`.

13. **Sincronización RRHH→Nómina sin `transaction.atomic()`** — ver punto 2
    (mismo fix, envuelto en `with transaction.atomic()`).

### 🟡 MEDIO — resueltos

14. **`Decimal.quantize()` sin `rounding` explícito** (usaba `ROUND_HALF_EVEN`
    por defecto) en `nomina/models.py`. Se agregó un helper `redondear()` con
    `ROUND_HALF_UP` explícito (redondeo comercial, el criterio usual en
    nómina) y se aplicó en los 3 puntos de cálculo monetario.

15. **Bug adicional encontrado durante el fix (no estaba en el reporte de
    auditoría original)**: `HistorialRecibos.jsx` (usado por el botón
    "Recibo" de `Nomina.jsx`) filtraba `nomina/registros/?empleado=<id>`
    pasando el `id` del empleado de **RRHH**, pero ese filtro busca por el
    `id` del empleado de **nómina** — son tablas con PKs independientes. El
    historial de recibos y la descarga de PDF estaban efectivamente rotos
    (vacíos o con datos de otro empleado) desde la página principal de
    Nómina. Corregido: se agregó el filtro `empleado_rrhh` a
    `RegistroNominaViewSet.get_queryset` y `HistorialRecibos.jsx` ahora lo usa.
    También se formatearon las fechas del historial con `date-fns`/locale
    `es` (antes mostraba `mes/año` como números crudos), cumpliendo la regla
    del proyecto.

16. **`RegistroNominaSerializer.get_empleado_rrhh_nombre` era código muerto**
    (el método existía pero el campo nunca se declaró como
    `SerializerMethodField`, así que DRF nunca lo llamaba) — y además, al
    declararlo, se descubrió que referenciaba `obj.empleado_rrhh_id`
    directamente sobre `RegistroNomina`, que no tiene ese campo (está en
    `RegistroNomina.empleado.empleado_rrhh`). Ambos corregidos.

### Pendiente — decisiones explícitas del usuario de NO implementar ahora

- **Dos sistemas de cálculo de nómina en paralelo** (backend con
  `ParametroLegalNomina`/SSO+LPH vs. frontend AVEC con SSO/SPF/FAOV
  hardcodeados en `constants/avec.js`, usado para los recibos AVEC/legacy).
  El usuario decidió explícitamente **no unificarlos** en esta pasada — alto
  riesgo de romper el flujo AVEC ya en uso sin pruebas exhaustivas. Se
  corrigieron los bugs de cada lado por separado (redondeo, validaciones,
  crash), pero la causa raíz (dos fuentes de verdad para el mismo cálculo)
  sigue latente. Migración recomendada a futuro: que el frontend deje de
  recalcular y solo pinte lo que devuelve el backend.
- **`nomina.ConceptoNomina` sigue huérfano** — modelo existente
  (asignaciones/deducciones configurables) sin conectar a
  `RegistroNomina.calcular_deducciones()`. El usuario decidió explícitamente
  dejarlo anotado, no implementar el motor de conceptos ni eliminar el
  modelo en esta pasada.
- **`empleado_rrhh` sigue siendo `ForeignKey`, no `OneToOneField`** a nivel
  de BD — se agregó la validación a nivel de aplicación (punto 2 arriba) como
  mitigación inmediata sin migración de datos. Promoverlo a `OneToOneField`
  real requiere primero auditar si ya existen duplicados en la BD de
  producción (una migración con `unique=True` fallaría si los hay); no se
  hizo en esta pasada por el riesgo de tocar el schema sin esa auditoría previa.

## CHECKLIST

✅ DecimalInput extraído
✅ maxForLine memoizado
✅ aria-label agregado
✅ construirItemsRecibo helper
✅ Componentes de pasos extraídos e integrados en Cobranza.jsx
✅ Correcciones responsive (grid móvil, sticky sidebar)
✅ Centralizar formato (fmt/fmtN/fmtZ)
✅ Build y lint verificados sin errores nuevos
⏳ Hooks personalizados (useCobranzaBusqueda, useCobranzaPago) — no implementado
⏳ useReducer para estado fragmentado — no implementado
⏳ Verificación en navegador — no realizada (requiere backend + datos de prueba)

**Nota de verificación**: Esta refactorización solo reorganiza JSX/lógica existente
en componentes; no cambia comportamiento. Validado con `eslint` y `vite build`
exitosos. No se ejecutó prueba end-to-end en navegador por falta de backend
corriendo con datos de prueba en este entorno.

Actualización: 2026-07-02

---

# BACKEND — GENERACIÓN AUTOMÁTICA DE MENSUALIDADES (2026-07-02)

Deuda técnica detectada al implementar la generación automática de mensualidades
(cobranza/services.py + tarea mensual de Celery + comando de backfill). Solo se
anota, no se tocó:

1. **`GenerarAnualidadView` usa año calendario, no período escolar** — ✅ RESUELTO (verificado 2026-08-24)
   `GenerarAnualidadView` ya no existe en el código (fue eliminada en un commit
   posterior a esta nota). Toda generación de mensualidades pasa por
   `cobranza.services.generar_mensualidades`, que lee siempre
   `ConfiguracionSistema.fecha_inicio_ano_escolar`/`fecha_fin_ano_escolar` — ya
   sea que el período escolar sea Sep–Jul, Sep 2026–Ago 2027, o cualquier otro
   rango configurado, sin año calendario fijo. Confirmado también que ningún
   reporte de cobranza (`BusinessIntelligenceTab`, `ClasificacionPagosTab`,
   `CierreCajaTab`, etc.) asume Ene–Dic: solo etiquetan mes/año reales que
   devuelve el backend.

2. **Doble vía de notificaciones de cobranza** — la señal `post_save` de
   `Mensualidad` programa avisos con countdown (días 0/5/10/15 desde la creación)
   y además la tarea diaria `revisar_y_programar_notificaciones_pendientes`
   dispara por días desde el vencimiento real. Una mensualidad creada
   individualmente (get_or_create en `GenerarAnualidadView`) puede notificar dos
   veces. El servicio nuevo usa `bulk_create` (sin señales) y deja las
   notificaciones solo a la tarea diaria, que es el criterio correcto.

3. **`Inscripcion.save()` no valida cuota de inscripción impaga** — el bloqueo
   por deuda de inscripción vive en `InscripcionSerializer` (cubre los dos
   endpoints de la API), pero una inscripción creada por admin de Django o
   shell lo esquiva. Considerar mover la validación al modelo.

4. **5 tests de `portal` fallan de forma preexistente** (verificado contra main
   sin cambios): 2 de comprobantes ahora exigen número de referencia
   (`"Debe ingresar el número de referencia"`) y 3 de Stripe webhook. Los tests
   quedaron desactualizados respecto a validaciones agregadas después.
   — ✅ Los 3 de Stripe webhook se eliminaron en el housekeeping de Fase 0
   (2026-07-27, ver sección al final de este archivo); quedan pendientes solo
   los 2 de comprobantes.

5. **Los tests de portal dejan archivos basura** en `media/comprobantes/` al
   correr (PNGs de prueba). Usar un `MEDIA_ROOT` temporal en los tests.

---

# AUDITORÍA INSCRIPCIONES Y ALUMNOS (2026-07-07)

Auditoría técnica de solo lectura del flujo de inscripción y el módulo de alumnos.
Solo se anota deuda técnica, no se implementó ninguna corrección.

## Hallazgos

| Sev. | Archivo:línea | Descripción | Impacto | Solución propuesta |
|---|---|---|---|---|
| 🔴 Alto | `secretaria/models.py:274-296` (Inscripcion.clean) + `serializers.py:330` | No existe `unique_together`/`UniqueConstraint` en BD para (alumno, periodo_escolar). La protección contra doble inscripción es solo un `filter().exists()` en `clean()` y en el serializer, sin `select_for_update`. Dos requests POST simultáneos a `inscripcion-nueva/` para el mismo alumno pueden pasar ambos la validación antes de que el primero haga commit. | Un alumno queda con 2 registros de `Inscripcion` activos en el mismo período; `Alumno.estado_inscripcion` y reportes de matrícula quedan inconsistentes; se factura doble cuota de inscripción en casos de red lenta con doble click/reintento. | Agregar `UniqueConstraint(fields=['alumno','periodo_escolar'])` a nivel de modelo como red de seguridad real (la validación de aplicación queda como UX, pero la constraint de BD es la que realmente previene la condición de carrera). |
| 🔴 Alto | `secretaria/serializers.py:277-288` y `models.py:285-296` | El chequeo de cupo disponible (`cupos_disponibles <= 0`) se hace por lectura simple sin `select_for_update()`, a diferencia de `Alumno.reactivar()` que sí usa locking (`models.py:156-183`). Dos inscripciones concurrentes cerca del límite de cupo pueden pasar ambas la validación y sobrevender el cupo. | Un grado/sección queda con más alumnos matriculados que `cupos_maximos`, rompiendo el supuesto que usa `PasoConfiguracion.jsx` (barra de progreso de cupos) y bloqueando reportes de matrícula por grado. | Envolver la lectura+validación de `ConfiguracionGrado` con `select_for_update()` dentro de la misma transacción atómica del `create()` del serializer. |
| 🟠 Medio | `secretaria/urls.py` (`inscripcion-existente/`) + `octopus-frontend/src/api/inscripciones.service.js:15-16` | `InscripcionExistenteView` (`secretaria/views.py:750-772`) existe en el backend y está registrada en `urls.py`, pero el frontend **nunca la invoca**: `useInscripcion.js:75` llama siempre a `crearInscripcion()`, que apunta únicamente a `secretaria/inscripcion-nueva/` — tanto para alumnos nuevos como para alumnos ya existentes seleccionados en `PasoAlumno.jsx`. Es lógicamente inofensivo porque ambas vistas delegan en el mismo `InscripcionSerializer`, pero es un endpoint completo sin ningún caller real. | Código muerto que confunde a futuros mantenedores (parece que hay dos flujos distintos cuando en realidad solo uno está vivo); superficie de API innecesaria. | Decidir: si de verdad no hace falta distinguir "nuevo" vs "existente" en el backend (el serializer ya usa `update_or_create` por cédula), eliminar `InscripcionExistenteView` y su ruta; si se pensaba usar para lógica distinta, conectarla desde el frontend cuando `datos.esAlumnoNuevo === false`. |
| 🟠 Medio | `secretaria/models.py:302-305` (`Inscripcion.save`) | Al crear/actualizar una inscripción, se fuerza `alumno.estatus_financiero = 'solvente'` incondicionalmente. Pero la fuente de verdad real del estatus financiero es `cobranza/mora.py` (`annotate_en_mora`, `sincronizar_estatus_alumno`), que lo calcula en vivo a partir de mensualidades/cuotas impagas. El campo persistido en `Alumno.estatus_financiero` queda "congelado" en 'solvente' hasta la próxima sincronización manual. | Un alumno puede figurar como "solvente" en el modelo (usado en exports Excel, badges de UI que lean el campo persistido en vez de la anotación en vivo) mientras `mora.py` ya lo considera en mora al mes siguiente, hasta que algo dispare `sincronizar_estatus_alumno`. Doble fuente de verdad = riesgo de mostrar datos desactualizados según qué vista/endpoint se consulte. | Documentar claramente cuál es la fuente canónica (`mora.py`) y evitar escribir `estatus_financiero='solvente'` en `Inscripcion.save()`; si se necesita el campo persistido por rendimiento, sincronizarlo explícitamente llamando a `sincronizar_estatus_alumno(alumno)` en vez de hardcodear el valor. |
| 🟠 Medio | `secretaria/views.py` (`AlumnoListView.get_queryset`) + `octopus-frontend/src/components/alumnos/TablaAlumnos.jsx` | Ni el endpoint `secretaria/alumnos/` ni `TablaAlumnos.jsx` implementan paginación (confirmado: `REST_FRAMEWORK` en `config/settings.py:158-174` no define `DEFAULT_PAGINATION_CLASS`). Toda la matrícula del colegio se trae y renderiza en una sola respuesta/tabla. | Con colegios grandes (varios cientos/miles de alumnos) esto degrada el tiempo de respuesta del endpoint y el render de la tabla; también afecta `ExportarAlumnosExcelView` que reutiliza el mismo patrón de queryset completo (aceptable ahí porque es un export, no una vista interactiva). | Agregar `PageNumberPagination` al `AlumnoListView` y paginación/virtualización en `TablaAlumnos.jsx` cuando el volumen de alumnos lo justifique; no urgente para colegios pequeños/medianos actuales. |
| 🟡 Bajo | `secretaria/models.py:140-183` | `Alumno.retirar()` decrementa `ConfiguracionGrado.cupos_utilizados` con `F()` (atómico) pero sin `select_for_update`, mientras que `reactivar()` sí usa `select_for_update()`. Asimetría de patrón de concurrencia entre dos operaciones simétricas del mismo modelo. | Bajo riesgo práctico (retirar es una operación menos frecuente y concurrente que inscribir), pero es una inconsistencia de patrón que puede confundir al próximo desarrollador que copie el patrón equivocado. | Unificar ambos métodos usando el mismo patrón de locking, aunque sea por consistencia de código más que por riesgo real. |
| 🟢 Info | General | Fortalezas confirmadas: el flujo completo de inscripción (`InscripcionSerializer.create`, `serializers.py:290-414`) SÍ está envuelto en `transaction.atomic()` de punta a punta — representante, alumno, inscripción y `CuotaInscripcion` se crean o revierten todos juntos; no se detectaron registros huérfanos posibles por fallos a mitad de camino en este flujo. Las validaciones de negocio (cuotas impagas, mensualidades vencidas, duplicados, cupos) están centralizadas en el serializer y se replican como defensa adicional en `Inscripcion.clean()`. | — | — |

## Top 5 riesgos priorizados

1. **Condición de carrera en doble inscripción** (sin constraint de BD) — el más crítico porque puede corromper datos de facturación (doble cuota de inscripción) sin que el usuario lo note; solo se manifiesta bajo concurrencia real (doble-click, reintentos de red), difícil de reproducir en QA manual.
2. **Sobreventa de cupos por condición de carrera** — mismo patrón de causa raíz que el #1 (falta de locking), pero con impacto visible para el colegio (matrícula por encima del límite físico del aula).
3. **`InscripcionExistenteView` sin uso** — bajo riesgo técnico inmediato, pero genera confusión de mantenimiento y es fácil de "arreglar" (eliminar o conectar) con bajo costo.
4. **Estatus financiero de doble fuente de verdad** — riesgo de mostrar "solvente" en una pantalla y "en mora" en otra para el mismo alumno el mismo día, dependiendo de si la vista lee el campo persistido o la anotación en vivo.
5. **Falta de paginación en alumnos** — hoy bajo impacto (volumen pequeño de alumnos por colegio), pero es el tipo de deuda técnica que se vuelve un incidente de producción sin aviso previo cuando un colegio grande se sube a la plataforma.

### Resolución (2026-07-07, pasada de fixes)

1. 🔴 Alto — Doble inscripción sin constraint de BD — ✅ RESUELTO
   - `UniqueConstraint(fields=['alumno','periodo_escolar'], name='unica_inscripcion_por_periodo')` agregada a `Inscripcion.Meta` + migración `0010_inscripcion_unica_inscripcion_por_periodo` aplicada.
   - Verificado antes de migrar: no existían duplicados (alumno, periodo_escolar) en la BD actual.
   - `InscripcionSerializer.create` ahora captura el `IntegrityError` de esa constraint específica y devuelve "ya está inscrito/a para el período" en vez del mensaje genérico de conflicto.

2. 🔴 Alto — Sobreventa de cupos sin `select_for_update` — ✅ RESUELTO
   - Dentro del mismo `transaction.atomic()` de `InscripcionSerializer.create`, se relee `ConfiguracionGrado` con `select_for_update()` justo antes de crear la `Inscripcion` (mismo patrón que `Alumno.reactivar()`). La validación de `validate()` queda solo como UX preventiva.
   - Tests agregados en `secretaria/tests.py` (`InscripcionLockingCuposTest`): uno confirma que `select_for_update()` se invoca sobre `ConfiguracionGrado`, otro simula la condición de carrera (dos serializers que pasan la validación temprana con el cupo aún libre, pero solo el primero en llegar al `create()` bajo lock logra inscribirse).

3. 🟠 Medio — `InscripcionExistenteView` sin uso — ✅ RESUELTO
   - Confirmado por grep que ningún componente del frontend ni test la invocaba. Se eliminó la vista (`views.py`) y su ruta (`urls.py`).

4. 🟠 Medio — Estatus financiero de doble fuente de verdad — ✅ RESUELTO
   - `Inscripcion.save()` ya no fuerza `alumno.estatus_financiero = 'solvente'`; ahora llama a `cobranza.mora.sincronizar_estatus_alumno(alumno)`, el mismo criterio canónico usado tras registrar pagos.
   - Verificado (grep) que las pantallas/exports que muestran el estatus ya priorizan la anotación en vivo (`estatus_financiero_actual` / `en_mora`) sobre el campo persistido; no se detectaron consumidores rotos por este cambio.

5. 🟡 Bajo — Asimetría de locking en `retirar()` vs `reactivar()` — ✅ RESUELTO
   - `Alumno.retirar()` ahora usa `@transaction.atomic` + `select_for_update()` sobre `ConfiguracionGrado`, igual que `reactivar()`.

6. 🟠 Medio — Falta de paginación en alumnos — ⏳ PENDIENTE (fuera de alcance de esta pasada, a propósito).

Verificación: `python manage.py test secretaria cobranza` → 31 tests, todos OK. No se tocó código de frontend en esta pasada, así que no se corrió `eslint`/`vite build`.

---

## Auditoría Inscripciones y Alumnos (fecha 2026-07-07)

Auditoría de solo lectura, complementaria a la sección anterior (misma fecha), con
trazado end-to-end línea por línea del wizard de inscripción, comparación completa
de rutas frontend vs endpoints backend, y verificación de manejo de errores/fechas.
No se modificó ningún archivo de código; esta es la única escritura realizada.

### Flujo end-to-end (resumen trazado)

`PasoRepresentante.jsx` → `GET secretaria/representante/<cedula>/` (`inscripciones.service.js:3-4` → `secretaria/urls.py:29` → `buscar_representante_por_cedula`, `views.py:708-724`, solo lectura)
→ `PasoAlumno.jsx` → `GET secretaria/alumnos/?buscar=<cedula>` (`inscripciones.service.js:6-7` → router `alumnos`, `urls.py:15` → `AlumnoListView.get_queryset`, `views.py:318-374`, solo lectura)
→ `PasoConfiguracion.jsx` → `GET secretaria/configuracion-grados/` + `GET secretaria/configuracion/` en paralelo (`inscripciones.service.js:9-13`, solo lectura)
→ `PasoConfirmacion.jsx` → `handleConfirmar` en `hooks/useInscripcion.js:72-85` → `POST secretaria/inscripcion-nueva/` (`inscripciones.service.js:15-16` → `urls.py:24` → `InscripcionNuevaView.post`, `views.py:561-591`, delega en `InscripcionSerializer.create()`)
→ `PantallaExito.jsx` → `GET secretaria/inscripciones/<id>/comprobante/` (`inscripciones.service.js:18-19` → `urls.py:26` → `ComprobanteInscripcionView.get`, `views.py:597-615`).

**Punto único de escritura real**: `InscripcionSerializer.create()`, `secretaria/serializers.py:290-414`, envuelto en `transaction.atomic()` desde la línea **297** hasta el `return inscripcion` en la línea **405** (rollback controlado en `except` líneas 407-414). Dentro de ese bloque, en orden: `Representante.objects.get_or_create()` (308-311) → `Alumno.objects.update_or_create()` (318-321) → validaciones de negocio (330-385) → `Inscripcion.objects.create()` (389-393, dispara `full_clean()` + actualización de `cupos_utilizados` vía `F()` en `models.py:274-313`) → `CuotaInscripcion.objects.get_or_create()` (396-403, deuda inicial en cobranza). No se detectaron rutas de código que dejen representante/alumno huérfanos por fallo a mitad del flujo, gracias a este atomic.

No se encontraron componentes del wizard sin ruta registrada (`App.jsx:106-130`, todas lazy-loaded), ni endpoints backend sin registrar en `secretaria/urls.py`, ni mismatches de método+ruta entre `inscripciones.service.js`/`secretaria.service.js` y los endpoints DRF correspondientes.

### Tabla de hallazgos (evidencia adicional a la tabla previa)

| Severidad | Archivo:línea | Descripción | Impacto | Solución propuesta |
|---|---|---|---|---|
| Alto | `secretaria/serializers.py:297-405` (atomic) vs `useInscripcion.js:76` (`if (res.status === 201)`) | La transacción de BD es correcta, pero no hay protección de idempotencia del lado del cliente ante un commit exitoso seguido de corte de red antes de que el frontend reciba la respuesta 201. El reintento manual del usuario no duplica `Inscripcion` (la validación de "ya inscrito" lo evita) pero sí puede crear un segundo `Alumno` si el reintento genera una `cedula_escolar` distinta, ya que `update_or_create` matchea por `cedula_escolar`, no por nombre+representante. | Registros de alumno duplicados con datos casi idénticos ante reintentos por fallo de red post-commit; ensucia reportes y búsquedas de alumnos. | Agregar una clave de idempotencia (ej. UUID generado en el frontend al iniciar el wizard, enviado en el payload y verificado/cacheado en el backend) para que reintentos del mismo intento de inscripción sean no-op. |
| Medio | `secretaria/models.py:113-115` (`Alumno.representante`, `on_delete=CASCADE`) vs `views.py:1087-1095` (`RepresentanteViewSet.destroy`, guardia de aplicación) | La única protección contra borrar un representante con alumnos activos vive en el ViewSet, no en el modelo. Cualquier borrado que no pase por ese endpoint (admin de Django, shell, futuro endpoint) dispara el `CASCADE` real y borra alumnos en cascada sin aviso. | Pérdida de datos de alumnos si se usa el admin de Django o un script de mantenimiento para borrar un representante. | Cambiar `on_delete` a `PROTECT` (o `SET_NULL` si el negocio permite alumnos sin representante) y mover la lógica de "solo permitir borrar si no tiene alumnos activos" a una validación explícita antes del delete, no depender únicamente del guardia del ViewSet. |
| Medio | `cobranza/models.py:275` (`Mensualidad.alumno`, `CASCADE`) y `:294,315` (`CuotaInscripcion`/`CuotaSolvencia.alumno`, `CASCADE`) vs `cobranza/models.py:99` (`Pago.alumno`, `PROTECT`) | Inconsistencia de `on_delete` entre modelos financieros del mismo alumno: la deuda (mensualidades, cuotas) se borra en cascada, pero la evidencia de pago está protegida. Un hard-delete de `Alumno` (si algún día se habilita) dejaría pagos "flotando" sin la deuda que los originó. | Reportes históricos de cobranza inconsistentes si alguna vez se ejecuta un delete real de alumno (hoy mitigado porque el sistema usa soft-delete vía `retirar()`, pero el riesgo del modelo queda latente). | Unificar el criterio: si `Pago` usa `PROTECT` para preservar historial financiero, `Mensualidad`/`CuotaInscripcion`/`CuotaSolvencia` deberían usar el mismo criterio por consistencia, o documentar explícitamente por qué difieren. |
| Bajo | `hooks/useAlumnos.js` (patrón general) y `secretaria.service.js` | No se detectaron llamadas Axios sin manejo de error en el flujo de inscripción — los 5 servicios de `inscripciones.service.js` carecen de `.catch()` propio por diseño (delegan al componente), y los 4 componentes consumidores (`PasoRepresentante`, `PasoAlumno`, `PasoConfiguracion`, `useInscripcion.js`) sí envuelven correctamente en try/catch + `toast.error`. Se documenta como verificación positiva, no como hallazgo de riesgo. | — | Mantener el patrón actual como estándar para nuevos pasos del wizard. |
| Info | `PasoConfirmacion.jsx:6-10`, `ModalAjustarMensualidades.jsx:8-14` | Formateo de fechas visible al usuario usa correctamente `date-fns` (`format`, `parseISO`, locale `es`) en todo el módulo de inscripción/alumnos auditado. Único uso de `.toISOString().split('T')[0]` encontrado (`useAlumnos.js:184`) es para nombrar un archivo de exportación Excel, no una fecha mostrada al usuario — no viola la regla del proyecto. | — | — |
| Info | Nombres de campo | Todos los serializers relevantes (`AlumnoInscripcionSerializer`, `InscripcionSerializer`, `RepresentanteSerializer`) usan snake_case de punta a punta, y el frontend consume los mismos nombres sin mapeo a camelCase (`buildPayload` en `useInscripcion.js:39-64`). No se encontraron mismatches de nombre de campo entre backend y frontend en este flujo. | — | — |

### Riesgos priorizados (complementario al Top 5 previo)

1. Falta de idempotencia ante reintento tras fallo de red post-commit — puede generar alumnos duplicados silenciosamente; se suma a los riesgos de condición de carrera ya documentados arriba (constraint de BD faltante en `Inscripcion`, falta de `select_for_update` en cupos).
2. `on_delete=CASCADE` en `Alumno.representante` con protección solo a nivel de aplicación — riesgo de pérdida de datos si el borrado no pasa por el ViewSet.
3. Inconsistencia de `on_delete` entre `Pago` (`PROTECT`) y el resto de modelos financieros del alumno (`CASCADE`) — riesgo latente, bajo impacto actual por el uso de soft-delete.

---

# NUEVA PLANILLA DE INSCRIPCIÓN — CAPTURA + PDF (2026-07-09)

Deuda técnica detectada al agregar los campos de la planilla física (nacimiento,
salud/procedencia, foto, datos del representante, `nro_solvencia`) y el bloque
"Datos Administrativos" al PDF (`cobranza/utils.py::generar_pdf_inscripcion`,
`cobranza/services.py::calcular_datos_administrativos_inscripcion`). Solo se
anota, no se corrige en esta fase:

1. **`buildPayload` (`useInscripcion.js`) es un whitelist manual que ya se
   desincronizaba del modelo real** — antes de esta fase descartaba en
   silencio `direccion`/`contacto_emergencia_*` del alumno aunque el modelo y
   el serializer ya los soportaban. Con esta fase el whitelist creció a ~20
   campos explícitos; el riesgo de que un campo nuevo del modelo quede fuera
   del payload sin que nadie lo note sigue igual de latente. Un serializer
   compartido/generado a partir del modelo (o al menos un test que compare
   claves de `buildPayload` contra `AlumnoInscripcionSerializer.Meta.fields`)
   evitaría que se repita.

2. **La foto del alumno se sube en una segunda llamada HTTP separada de la
   creación de la inscripción** (`subirFotoAlumno` en
   `inscripciones.service.js`, disparada después del `POST
   secretaria/inscripcion-nueva/` en `useInscripcion.js::handleConfirmar`).
   Motivo: `InscripcionSerializer` escribe `alumno.representante` de forma
   anidada, y DRF no puede parsear objetos anidados desde un body
   `multipart/form-data` (solo desde JSON), así que no se pudo mandar todo en
   un solo request. Si la creación de la inscripción tiene éxito pero la
   subida de la foto falla (red, timeout), la inscripción queda completa pero
   sin foto — el usuario recibe un toast de aviso pero no hay reintento
   automático ni cola de reintento. Es el primer formulario del proyecto que
   combina creación anidada + upload de archivo; documentar este patrón (o
   resolverlo con un endpoint dedicado que acepte multipart con campos planos
   `alumno.representante.nombre`) sirve de referencia para futuros formularios
   similares.

3. **No existe endpoint HTTP dedicado para "Datos Administrativos" fuera del
   PDF** — `calcular_datos_administrativos_inscripcion` se expone como
   `SerializerMethodField` de solo lectura en `InscripcionSerializer`
   (`datos_administrativos`), pensado para una futura vista en pantalla (por
   ejemplo en el portal de representantes), pero hoy solo lo consume
   `generar_pdf_inscripcion`. Si se necesita mostrarlo en el frontend antes de
   imprimir, ya está listo el cálculo; falta enchufarlo en algún componente.

4. **Los modales `ModalRegistrarAlumno`/`ModalEditarAlumno` no incluyen
   uploader de foto** — se agregaron todos los campos de texto nuevos
   (nacimiento, salud, contacto de emergencia, datos del representante) pero
   se dejó la foto fuera de estos dos modales a propósito: ambos envían el
   payload como JSON (`handleRegister` hace `POST` JSON, `handleSaveEdit` hace
   `PATCH` JSON vía `update_info`), y meterle `multipart` a esos dos flujos
   para un caso de uso secundario (alta/edición de alumno fuera del wizard de
   inscripción) no se justificaba en esta fase. La foto solo se puede cargar
   hoy desde el wizard de inscripción (`PasoAlumno.jsx`).

5. **`ImageField` es el primer uso de Pillow como dependencia real en el
   proyecto** (ya estaba en `requirements.txt` pero sin ningún campo que lo
   ejercitara). No hay validación de dimensiones/aspect ratio en el modelo —
   cualquier imagen JPG/PNG/WEBP válida se acepta sin importar su tamaño en
   píxeles, solo se valida tipo MIME y peso (5 MB) del lado del cliente en
   `PasoAlumno.jsx`. Si el colegio necesita fotos tipo carnet con proporción
   fija, faltaría agregar esa validación (client-side y/o server-side).

---

# VALIDACIÓN DE DATOS FALTANTES EN REINSCRIPCIÓN (2026-07-10)

Se detectó que, al seleccionar un alumno o representante **ya existente** en
el wizard de inscripción, `PasoAlumno.jsx`/`PasoRepresentante.jsx` avanzaban
sin validar que sus datos estuvieran completos (`handleContinuar` solo
corría las validaciones de campos requeridos para el caso "nuevo"). Se
implementó:

- `utils/inscripcionValidacion.js`: define los campos "críticos" de alumno
  (fecha de nacimiento, género, dirección, contacto de emergencia completo)
  y representante (nombre, apellido, teléfono, correo, dirección).
- `ModalCompletarAlumno.jsx` / `ModalCompletarRepresentante.jsx`: modal que
  se abre automáticamente al seleccionar un registro existente con campos
  críticos vacíos, y también al presionar "Continuar" como resguardo. No se
  puede avanzar en el wizard hasta guardar el modal con los campos
  obligatorios completos.
- **Backend**: `InscripcionSerializer.create()` (`secretaria/serializers.py`)
  usaba `Representante.objects.get_or_create()` — si el representante ya
  existía, cualquier dato editado en el formulario (incluyendo lo recién
  completado en el modal nuevo) se descartaba en silencio porque
  `get_or_create` no toca una fila existente. Se cambió a `update_or_create`,
  igual que ya se hacía con `Alumno`, para que los datos completados se
  persistan de verdad al confirmar la inscripción.

---

# BUG — INSCRIPCIONES PERMITIDAS CON PERÍODO CERRADO (2026-07-10)

Reportado por el usuario: el wizard de inscripción dejaba registrar alumnos
aunque el período configurado (`ConfiguracionSistema.fecha_inicio/fin_inscripciones`)
ya estuviera cerrado. Verificado: `inscripciones_abiertas` (property del
modelo) solo se leía como badge visual en `Configuracion.jsx` — ni
`InscripcionSerializer.validate()`/`create()` en el backend ni el wizard
(`PasoConfiguracion.jsx`) lo comprobaban antes de crear la `Inscripcion`.

**Corregido:**
- `secretaria/serializers.py::InscripcionSerializer.validate()` ahora rechaza
  la inscripción con `non_field_errors` si `ConfiguracionSistema.inscripciones_abiertas`
  es `False` (mismo patrón que el chequeo de cupos existente en el mismo método).
  Si no hay `ConfiguracionSistema` configurada, no bloquea (mismo criterio que
  el resto del código ante configuración ausente).
- `PasoConfiguracion.jsx` muestra un banner de aviso con las fechas vigentes
  y deshabilita el botón "Revisar Inscripción" cuando `config.inscripciones_abiertas === false`.
- Tests agregados en `secretaria/tests.py` (`InscripcionPeriodoCerradoTest`):
  confirma rechazo con período cerrado y aceptación con período abierto.

**Riesgo relacionado NO corregido (queda anotado, no se tocó):**
`Alumno.objects.update_or_create()` en el mismo método matchea por
`cedula_escolar`. Si el alumno existente seleccionado tiene
`cedula_escolar` vacío (campo opcional, común en alumnos que aún no tienen
cédula escolar asignada), el `create()` le genera una **nueva** cédula
temporal en cada submit (`generate_temporary_cedula_escolar`) antes de hacer
el `update_or_create` — como esa cédula generada no existe todavía, el
`update_or_create` no encuentra coincidencia y **crea un alumno duplicado**
en vez de actualizar el seleccionado. Esto es independiente de esta fase
(ya ocurría antes) pero el nuevo flujo de "completar datos" hace más
probable que un usuario reinscriba alumnos justamente en ese estado
(sin cédula escolar todavía). Solución propuesta: que el frontend envíe el
`id` del alumno seleccionado y que `create()` intente resolver por `id`
antes que por `cedula_escolar` cuando el primero venga presente.

---

# CONTACTO DE EMERGENCIA = DATOS DEL REPRESENTANTE (2026-07-10)

Reportado por el usuario: en el paso de datos del alumno del wizard, la
sección "Contacto de emergencia" pedía retipear nombre/teléfono/parentesco
aunque en la gran mayoría de los casos el contacto de emergencia **es** el
propio representante ya capturado en el paso anterior — duplicación de
tipeo y fuente de errores (datos desincronizados entre representante y
"contacto de emergencia" del mismo alumno).

**Implementado:**
- `utils/inscripcionValidacion.js`: `contactoEmergenciaDesdeRepresentante()`
  deriva `{contacto_emergencia_nombre, contacto_emergencia_telefono,
  contacto_emergencia_parentesco}` a partir del representante. Se
  centralizó también `PARENTESCO_OPTIONS`/`labelParentesco()` (antes
  duplicado como JSX plano en `PasoRepresentante.jsx` y
  `ModalCompletarRepresentante.jsx`).
- `PasoAlumno.jsx` (alumno nuevo): checkbox "Usar los datos del
  representante como contacto de emergencia", marcado por defecto si el
  representante ya tiene nombre+teléfono. Al marcarlo, los 3 campos se
  autocompletan y se deshabilitan; al desmarcarlo quedan editables para
  cargar un contacto distinto.
- `ModalCompletarAlumno.jsx` (alumno existente con datos pendientes): mismo
  checkbox, pero solo se ofrece marcado por defecto si el alumno **no**
  trae ya un contacto de emergencia propio cargado — para no pisar en
  silencio un dato manual distinto que alguien ya haya guardado.

**Bug preexistente relacionado, corregido en la misma pasada:**
La validación inline de `PasoAlumno.jsx::handleContinuar` para alumno
**nuevo** nunca exigió `direccion`/`contacto_emergencia_*` como requerido
(solo nombre/apellido/fecha_nacimiento/género), a diferencia de
`CAMPOS_CRITICOS_ALUMNO` (`inscripcionValidacion.js`) y de
`ModalCompletarAlumno` (que sí lo exige para alumnos ya existentes). Antes
del checkbox esto ya permitía crear un alumno nuevo sin contacto de
emergencia; con el checkbox habría sido aún más fácil pasarlo por alto si
el representante no tiene teléfono (arranca desmarcado) o el usuario lo
desmarca y deja el campo vacío. Se agregaron los 4 campos al bloque `errs`
de `handleContinuar`, con el mismo estilo de borde/mensaje de error que ya
usan `nombre`/`apellido`/etc. en ese mismo formulario.

---

# ELIMINAR REPRESENTANTE — SOFT DELETE EN CASCADA (2026-07-11)

Reportado por el usuario: preguntó si se podía editar/eliminar un representante
ya registrado. Editar ya existía (dos vías: módulo `Representantes` y desde la
ficha del alumno vía `ModalEditarAlumno`). Eliminar existía pero solo
**bloqueaba** el borrado si el representante tenía alumnos activos
(`RepresentanteViewSet.destroy`, `views.py`), sin ofrecer una vía para
eliminarlo junto con sus alumnos. El usuario pidió que sí se pudiera, y eligió
explícitamente la opción de **soft-delete** (retirar al alumno, conservando su
historial) en vez de borrado físico.

**Bug detectado de paso** (relacionado con el hallazgo "Medio" de la auditoría
2026-07-07, línea 228 de este archivo): el guardia de `destroy()` solo
comprobaba `rep.alumnos.filter(activo=True).exists()`. Si el representante
tenía **únicamente alumnos ya retirados** (`activo=False`), el chequeo pasaba
y se ejecutaba `rep.delete()` — como `Alumno.representante` tiene
`on_delete=CASCADE` y no es nullable, eso borraba físicamente esos alumnos
retirados y su historial (mensualidades, cuotas; los pagos vía `PROTECT`
habrían bloqueado el delete solo si tenían pagos asociados; sin pagos, se
perdían sin aviso).

**Implementado:**
- `Representante` ganó soft-delete propio: campos `activo` (default `True`) y
  `fecha_eliminacion` (`secretaria/models.py`, migración
  `0013_representante_activo_representante_fecha_eliminacion`). Esto evita
  depender de `on_delete=CASCADE` para "borrar" — ya no se llama nunca
  `rep.delete()` real desde el endpoint.
- `RepresentanteViewSet.destroy()` ahora, dentro de `transaction.atomic()`:
  retira (`Alumno.retirar()`, soft-delete existente) todos los alumnos activos
  vinculados, y marca el representante como `activo=False` en vez de
  bloquear o borrar físicamente. Se conserva el historial completo de ambos.
- `RepresentanteViewSet.get_queryset()` y `ExportarRepresentantesExcelView`
  filtran `activo=True` para que los representantes eliminados no aparezcan en
  el listado ni en el export Excel.
- Los tres puntos donde se resuelve un representante por cédula
  (`get_or_create`/`update_or_create` en `serializers.py`: creación de alumno,
  `AlumnoUpdateSerializer.update`, `InscripcionSerializer.create`) ahora
  **reactivan** automáticamente al representante si estaba inactivo — cubre el
  caso de que alguien vuelva a inscribir un alumno con la cédula de un
  representante previamente eliminado (la cédula sigue siendo `unique`, así
  que sin esto el alta habría fallado con `IntegrityError` o habría dejado el
  representante reutilizado pero invisible en el listado).
- Frontend: mensaje del modal de confirmación en `Representantes.jsx`
  actualizado para explicar que los alumnos activos vinculados también se
  retirarán automáticamente.

**No implementado / fuera de alcance de esta pasada:**
- No se agregó una vista/filtro en el módulo `Representantes` para ver los
  representantes eliminados ni para "deshacer" la eliminación manualmente
  (sí queda reversible de forma indirecta: basta con reinscribir con la misma
  cédula y se reactiva). Si el negocio necesita un botón explícito de
  "restaurar", falta construirlo.
- El comando de management `borrar_alumnos_representantes.py` sigue haciendo
  `Representante.objects.all().delete()` (hard delete real) — es una
  herramienta de mantenimiento/dev, no parte del flujo de usuario, no se tocó.

---

# IMPORTACIÓN MASIVA DE ESTUDIANTES DESDE EXCEL (2026-07-15)

Se agregó `ImportarEstudiantesView` (`secretaria/views.py`,
`secretaria/import_estudiantes.py`) para cargar la matrícula histórica del
colegio desde un `.xlsx`, con botón en Sistemas › Usuarios › Consola de
mantenimiento. Solo crea Representante + Alumno (Banco de Alumnos, sin
`Inscripcion` ni cuotas — decisión explícita del usuario, es carga
histórica, no una inscripción nueva).

**Deuda técnica anotada, no corregida (son problemas del archivo fuente, no
del sistema):**

1. **El archivo Excel real entregado por el colegio trae errores de
   captura**: en la sección "6to Grado" el teléfono del representante quedó
   tipeado en la columna de correo (el parser lo detecta y recupera
   automáticamente solo para esa sección — `SECCIONES_TELEFONO_DESPLAZADO`
   en `import_estudiantes.py`); en las 4 secciones de "Año" (1ro-4to,
   ~156 estudiantes) no hay fecha de nacimiento capturada en absoluto; y
   varias cédulas de representante llegan con el formato de Excel corrupto
   (ej. `36.111535` en vez de `36.111.535` — el punto de miles sobrante se
   interpretó como separador decimal y se perdió un dígito). El parser
   marca estas filas con `warnings` pero **no puede recuperar el dígito
   perdido**; quedan para corrección manual desde Lista de Alumnos después
   de importar.

2. **`grado_seccion` de preescolar usa la convención por edad** (`Sala 3`,
   `Sala 4`, `Sala 5`), no los nombres literales del Excel (`SALA A/B/C`)
   — decisión explícita del usuario para seguir la misma convención que ya
   usan `secretaria/seeds.py` y `PromocionAlumnosView.MAPA_GRADOS`. Si en
   el futuro el colegio nombra sus salas de otra forma, el mapeo
   `MAPA_SECCIONES` en `import_estudiantes.py` es el único lugar a tocar.

3. **`cupos_maximos` se auto-ajusta durante el import** si la cantidad real
   de estudiantes de un grado supera el cupo configurado (con margen de 5)
   — decisión explícita del usuario para no bloquear la carga histórica.
   Esto significa que tras importar, los cupos configurados reflejan la
   matrícula real ya cargada, no un límite pensado deliberadamente por el
   colegio; conviene que alguien revise y ajuste `cupos_maximos` por grado
   después de la primera carga si se quiere usarlos como tope real de
   inscripción a futuro.

4. **No hay endpoint para deshacer una importación** — si se carga el
   archivo equivocado o dos veces, hay que retirar/eliminar los alumnos
   creados manualmente desde Lista de Alumnos. No se implementó por no ser
   parte del alcance pedido; si el import se usa con frecuencia (cargas
   recurrentes de varios colegios) valdría la pena un botón de
   "deshacer último import" basado en el `LogAuditoria` que ya se registra
   (`accion="IMPORTAR_ESTUDIANTES"`).

---

# MÓDULO PRE-INSCRIPCIÓN — MAIL MERGE SOBRE PLANILLA OFICIAL (2026-07-16)

Se agregó el módulo "Pre-Inscripción": rellena automáticamente
`secretaria/templates_docx/planilla_preinscripcion.docx` (copia de la planilla
física del colegio) con los datos de un alumno, sin generar el documento
desde cero. Backend: `secretaria/utils_preinscripcion.py` (relleno con
`python-docx`, localizando celdas por el texto de su etiqueta dentro de las 3
tablas de la plantilla) + `PlanillaPreinscripcionView` (individual) y
`PlanillaPreinscripcionMasivaView` (.zip con todos los alumnos activos).
Decisiones tomadas explícitamente por el usuario (ver conversación de
aprobación del diseño):

1. **No existe cédula de identidad del alumno en el modelo** — solo
   `cedula_escolar` (matrícula interna). Se decidió NO agregar un campo
   nuevo; el campo "CÉDULA" de la sección Estudiante queda siempre en
   blanco en el documento generado. Si el colegio lo pide más adelante,
   agregar `Alumno.cedula_identidad` y sumarlo a `LABEL_MAP_ESTUDIANTE` en
   `utils_preinscripcion.py`.

2. **El modo masivo genera para el 100% de `Alumno.objects.filter(activo=True)`**,
   sin filtrar por `periodo_escolar_activo` — decisión explícita del
   usuario. Puede incluir alumnos de períodos anteriores que no se
   re-inscribieron en el actual. Si se necesita acotar, filtrar en
   `PlanillaPreinscripcionMasivaView.post` (`views.py`) usando el mismo
   patrón que `AlumnoListView.get_queryset` (anotación contra
   `ConfiguracionSistema.periodo_escolar_activo`).

3. **Generación del .zip masivo es síncrona, en memoria, sin cola de
   trabajo** — el proyecto ya tiene Celery instalado (`requirements.txt`,
   usado para notificaciones de cobranza) pero no se conectó aquí.
   **Verificado con datos reales** (prueba en navegador, 2026-07-16, 451
   alumnos activos del colegio): el backend genera el .zip completo
   (28.8 MB) en ~29s — funciona, pero superaba el timeout global de
   `axiosInstance` (15s, `apiClient.js`), lo que provocaba un
   `net::ERR_FAILED`/broken pipe en el navegador y el usuario veía el
   botón fallar aunque el backend sí hubiera terminado. **Corregido**:
   `descargarPreinscripcionMasivaBlob` (`preinscripcion.service.js`) usa
   un timeout propio de 120s en vez del default de `axiosInstance`. Si el
   colegio crece a varios miles de alumnos y se acerca de nuevo a ese
   límite, ahí sí conviene mover `generar_zip_preinscripciones` a una
   tarea Celery que notifique cuando el .zip esté listo (patrón ya usado
   en notificaciones de cobranza), en vez de seguir subiendo el timeout.
   **Nota relacionada, no corregida**: otros endpoints pesados del
   proyecto (`ImportarEstudiantesView`, `ExportarAlumnosExcelView`) usan
   el mismo `axiosInstance` con el timeout global de 15s y podrían tener
   la misma vulnerabilidad con datasets grandes — no se verificó ni se
   tocó en esta pasada, pero es el mismo patrón de riesgo.

4. **`_resolver_valores` reconstruye "Nº de transferencia"/"Monto
   transferencia"/"Monto efectivo"/bancos a partir de
   `calcular_datos_administrativos_inscripcion()`**, que agrupa pagos por
   método pero solo expone `metodo_display` (texto legible), no el código
   crudo (`transferencia`, `efectivo`, etc.). El emparejamiento se hace
   comparando `metodo_display` contra `dict(Pago.METODOS)[...]`
   (`_buscar_metodo`/`_sumar_montos_efectivo` en `utils_preinscripcion.py`).
   Es correcto mientras los textos de `Pago.METODOS` no cambien, pero es
   un acoplamiento implícito por string en vez de por código — si se
   renombra un método de pago en `cobranza/models.py`, hay que revisar
   este archivo también.

5. **Permiso `IsSecretariaOrAbove`** en ambos endpoints nuevos —
   deliberadamente más restrictivo que el endpoint vecino
   `ComprobanteInscripcionView` (que usa `IsAuthenticated`), porque el
   documento de pre-inscripción expone cédulas y datos personales del
   alumno y del representante juntos. Si se agregan más roles al sistema,
   revisar si `IsSecretariaOrAbove` sigue siendo el criterio correcto para
   este endpoint específico.

6. **La plantilla se rellena localizando celdas por el texto exacto de su
   etiqueta** (`_normalizar_etiqueta` + `LABEL_MAP_ESTUDIANTE/REPRESENTANTE/ADMINISTRATIVO`
   en `utils_preinscripcion.py`), no por marcadores `{{ }}` — se descartó
   `docxtpl` a propósito (ver decisión del usuario) porque habría exigido
   editar manualmente `planilla_preinscripcion.docx` en Word para insertar
   placeholders Jinja, con riesgo de que Word partiera el tag en varios
   `<w:r>` y lo corrompiera. **Consecuencia**: si alguien reemplaza
   `templates_docx/planilla_preinscripcion.docx` por una versión nueva del
   colegio con el texto de las etiquetas modificado (aunque sea un cambio
   de mayúsculas/tildes/espacios), el mapeo deja de encontrar esas celdas
   y el campo queda en blanco sin ningún error visible — no hay validación
   que avise si una etiqueta esperada no se encontró en la plantilla.

7. **Rediseño (mismo día, tras primera revisión del usuario): módulo
   independiente + búsqueda por Alumno, no por Inscripcion.** La primera
   versión colgaba el botón individual de `ConsultaInscripcion.jsx`
   (requería una `Inscripcion` existente) y el masivo de `ListaAlumnos.jsx`.
   El usuario pidió explícitamente que fuera un módulo propio y que el
   individual funcionara **sin que el alumno esté inscrito todavía** (es
   una *pre*-inscripción). Cambios:
   - `PlanillaPreinscripcionView` ahora recibe `pk` de **Alumno**, no de
     `Inscripcion` (`secretaria/urls.py`: `alumnos/<int:pk>/preinscripcion/`,
     antes `inscripciones/<int:pk>/preinscripcion/`). Internamente busca la
     inscripción más reciente del alumno si existe (`Inscripcion.objects.filter(alumno=alumno)...first()`),
     igual que ya hacía `generar_zip_preinscripciones` — el masivo nunca
     tuvo esta limitación, solo el individual.
   - Nueva página `pages/Preinscripcion.jsx` con buscador propio (nombre/
     apellido/cédula, vía `secretaria/alumnos/?buscar=`) que muestra el
     `estado_inscripcion` de cada resultado (Inscrito/Sin inscribir/Retirado)
     y un botón "Generar Pre-Inscripción" por fila, más "Generar para
     todos" arriba. Ruta `/preinscripcion`, entrada propia en el sidebar
     (sección Principal), rol `SECRETARIA_ADMIN`.
   - Se revirtieron por completo los cambios en `ConsultaInscripcion.jsx`
     y `ListaAlumnos.jsx` (sin botones de Pre-Inscripción ahí).
   - Verificado en navegador con datos reales del colegio: búsqueda
     "ACOSTA" → alumno con estado "Sin inscribir" → generación individual
     exitosa (63 KB, campos de estudiante/representante correctos, bloque
     administrativo en blanco por no tener inscripción/pagos) → "Generar
     para todos" desde el nuevo módulo, exitoso (mismo .zip de siempre).

8. **Durante la verificación en navegador se observó, una vez, un campo
   ("Cursará") en blanco en un documento real** pese a que el dato
   (`Alumno.grado_seccion`) existía en la BD. Se investigó a fondo: la
   función de relleno (`_resolver_valores`/`_escribir_valor`) se probó
   correcta en más de media docena de escenarios aislados (llamada
   directa, `Client` de pruebas de Django, réplica exacta del queryset de
   la vista) y **siempre** produjo el valor correcto. Solo falló al pasar
   por un proceso `runserver` que, se descubrió después, no era el único
   escuchando en ese puerto — quedaron procesos duplicados de intentos
   previos de este mismo ciclo de pruebas (`Stop-Process`/`TaskStop` no
   siempre mata al hijo real de Django cuando el autoreload está activo).
   Con un proceso único y limpio el problema no volvió a aparecer en
   ninguna repetición. Se documenta por transparencia, no como bug
   pendiente: no hay evidencia de que el código de producción tenga este
   problema, pero si alguna vez se reporta un campo vacío de forma
   intermitente en producción (sirviendo con `gunicorn`/`uwsgi`, no con
   `runserver`), vale la pena descartar primero múltiples workers con
   conexiones a la BD en estados distintos antes de sospechar de
   `utils_preinscripcion.py`.

---

# PLANTILLA — SEGUNDA PÁGINA EN BLANCO (2026-07-17)

Reportado por el usuario: `planilla_preinscripcion.docx` generaba/mostraba
2 páginas, la segunda completamente vacía. Diagnóstico (sin herramienta de
render disponible por defecto en el entorno — Word estaba instalado en la
máquina, así que se usó `pywin32`/COM para abrir el documento con
`Word.Application`, contar páginas reales con `ComputeStatistics` y
exportar a PDF para inspección visual — más confiable que inferir el
layout leyendo el XML a mano):

- Se descartaron primero las causas obvias: no había `<w:br w:type="page"/>`
  explícito, un solo `sectPr`, sin `pageBreakBefore`, y los 3 objetos
  flotantes (logos + cuadro de texto del encabezado) están anclados cerca
  del borde superior de la página, no fuera de ella. El texto del
  encabezado institucional aparece "duplicado" en el XML, pero es el
  patrón normal `mc:AlternateContent` (versión moderna `wps:txbx` +
  versión de respaldo VML `w:pict` para compatibilidad) — **no** es una
  duplicación real, solo se renderiza una de las dos.
- Causa real, confirmada con Word vía COM (`doc.GoTo` a la página 2 +
  `Information(wdActiveEndPageNumber)` sobre el final de la última
  tabla): el documento entero cabía en la página 1 con margen de sobra,
  pero el **último párrafo del cuerpo** (el que OOXML exige después de la
  tercera tabla, antes de `sectPr`) era el único de todo el documento sin
  formato explícito — heredaba el estilo `Normal` por defecto (11pt,
  interlineado 1.15, 10pt de espacio posterior) mientras el resto de la
  plantilla usa 10pt sin espaciado extra. Ese sobrante, sumado al margen
  inferior original (0.5"), era justo lo suficiente para empujar la marca
  de párrafo final (invisible) a una página 2 nueva y totalmente en
  blanco.
- **Corregido en `templates_docx/planilla_preinscripcion.docx`**: se
  igualó el formato del último párrafo al del resto del documento (10pt,
  vía `w:pPr/w:rPr/w:sz`) y se redujo el margen inferior de la página de
  720 a 500 twips (0.5" → ~0.35", imperceptible e igual dentro del área
  imprimible de cualquier impresora estándar). Con la plantilla vacía
  esto ya alcanzaba para 1 sola página.
- **Segunda causa, encontrada al probar con datos reales**: con la
  plantilla corregida pero rellenada por `generar_planilla_preinscripcion`,
  volvía a aparecer la página 2 en blanco. Motivo: `_escribir_valor()`
  (`utils_preinscripcion.py`) usaba `Pt(9)` para el texto insertado,
  mientras las etiquetas de la plantilla usan 8pt (`w:sz w:val="16"`). En
  las ~14 celdas donde el valor se agrega en el mismo renglón que su
  etiqueta (patrón "append inline", ver punto 6 más arriba), un run de
  9pt conviviendo con uno de 8pt en la misma línea sube la altura de esa
  línea a la del run más alto — repetido en 14 líneas, alcanza para
  desbordar el margen ya ajustado. **Corregido**: el valor insertado ahora
  usa `Pt(8)`, igual que la etiqueta.
- **Verificado**: 1 página con la plantilla vacía, 1 página con datos
  reales típicos, y 1 página en una prueba de estrés con nombres/
  direcciones/institución deliberadamente largos (para simular el peor
  caso de un representante o alumno con datos extensos). Si en el futuro
  se habilitan más campos opcionales muy largos (ej. `alergico` con texto
  extenso) y vuelve a aparecer una página 2, el mismo método de
  diagnóstico (Word vía COM, `ComputeStatistics` + `GoTo`) es el más
  confiable — evita perder tiempo adivinando por XML como se hizo aquí al
  principio.

---

# PLANILLA DE PRE-INSCRIPCIÓN — CAPITALIZACIÓN, ALINEACIÓN Y DOCUMENTO ÚNICO (2026-07-17)

## Capitalización y alineación (`utils_preinscripcion.py`)

- **`_capitalizar_nombre_propio()`** normaliza apellido/nombre/dirección/
  institución de procedencia (estudiante y representante) a Title Case,
  respetando conectores (`de`, `del`, `la`, `las`, `los`, `y`, `e`) que
  quedan en minúscula salvo al abrir el texto. No maneja nombres compuestos
  con guion (`maría-josé` queda `María-josé`, no `María-José`) — no se
  encontraron casos así en los datos del colegio, pero si aparecen habría
  que capitalizar también tras el guion.
- **Alineación**: se reemplazó el separador fijo de 2 espacios por un tab
  stop calculado al 45% del ancho de la celda (`cell.width`), con fallback
  al separador de 2 espacios si `cell.width` es `None` (celdas sin ancho
  explícito en la plantilla, caso raro de `gridSpan`). Con fuente
  proporcional esto alinea mejor que espacios literales porque no depende
  del largo en caracteres de la etiqueta, pero **no se verificó
  visualmente abriendo el .docx en Word/LibreOffice** en este entorno (sin
  acceso a un visor de documentos) — se verificó por código que el
  `w:tab` y el `w:tabs/w:tab` quedan bien formados en el XML resultante,
  pero falta la confirmación visual pedida en los criterios de aceptación,
  especialmente con nombres/direcciones largos que podrían necesitar
  ajustar el 45% si el valor colisiona con el borde de la celda.
- Se probó con datos reales sintéticos (vía Django ORM, alumno con
  apellido/nombre en minúsculas y mayúsculas mezcladas) que el texto se
  capitaliza correctamente y que el documento generado sigue teniendo la
  misma cantidad de tablas/celdas que antes — no se corrió la prueba de
  estrés de "1 sola página" con nombres largos que sí se hizo en la
  auditoría anterior (línea 717 de este archivo); conviene repetirla tras
  este cambio, ya que el tab (`\t{valor}`) es un carácter distinto al
  espacio y en teoría no debería afectar la altura de línea, pero no se
  midió con Word real.

## Documento único combinado (`generar_documento_unico_preinscripciones`)

- Se implementó la combinación **sin agregar `docxcompose`** ni ninguna
  dependencia nueva: `_combinar_documentos()` copia los elementos del
  `<w:body>` de cada `Document` (python-docx) generado dentro del body del
  primero, insertando un salto de página entre cada uno y preservando un
  solo `<w:sectPr>` al final (si se copian los `sectPr` de documentos
  intermedios, Word interpreta cada uno como un salto de **sección**
  nuevo, no de página, y evalúa el layout de forma distinta). Como todos
  los documentos parten de la misma plantilla y es un salto de página
  simple (no de sección), el encabezado con el logo se repite
  automáticamente en cada página sin trabajo adicional.

- **Bug encontrado y corregido durante la verificación**: el orden
  alfabético se calculaba con `sorted(alumnos, key=lambda a: (a.apellido,
  a.nombre))` — comparación case-sensitive por ASCII, donde cualquier
  apellido en mayúsculas (`"BRICEÑO"`) ordena *antes* que cualquiera en
  minúsculas (`"alvarez"`), rompiendo el orden alfabético real esperado
  con datos mixtos (frecuentes en este proyecto, ver
  `_capitalizar_nombre_propio` arriba). Corregido comparando `.lower()`
  en ambos campos.

- **🔴 Bug crítico encontrado en la primera entrega y corregido — el
  `.docx` generado estaba corrupto** (2026-07-17). El usuario adjuntó el
  `.docx` de "documento único" ya generado (451 alumnos,
  `C:\Users\PC\Downloads\preinscripciones.docx`) para revisión. `python-docx`
  lo leía de vuelta sin errores (por eso los tests automáticos con
  `python-docx` de la primera pasada no lo detectaron), pero **Microsoft
  Word se negaba a abrirlo** ("El archivo parece estar corrompido").
  Diagnosticado abriendo el archivo con Word real vía COM (`pywin32`,
  disponible en este entorno) y aislando la causa combinando solo copias
  vacías de la plantilla (sin datos de alumno) hasta reproducir el error
  con el mínimo caso posible:
  - **Causa**: la plantilla trae 3 imágenes embebidas en el cuerpo (el
    logo del colegio), cada una con un `<wp:docPr id="...">` fijo. Como
    los 451 documentos se generan desde la misma plantilla, los 451
    comparten los mismos 3 `docPr id`. Al concatenar sus `<w:body>` en uno
    solo, terminan más de 1300 elementos `docPr` repitiendo solo 3 valores
    de `id` — Word no logra resolver a qué imagen corresponde cada uno y
    marca el archivo como corrupto al abrirlo. `python-docx` no valida
    esto al guardar ni al releer, por lo que el problema pasaba
    inadvertido sin abrir el archivo en Word real.
  - **Corregido**: `_renumerar_docpr()` (nueva función) reasigna un `id`
    único a cada `docPr` de cada documento antes de combinarlos, usando un
    contador (`itertools.count`) compartido entre todos.
  - **Verificado con Word real** (COM): el archivo original de 451
    alumnos, regenerado con el fix, **abre sin errores** y reporta
    exactamente **451 páginas** (antes ni siquiera abría). También se
    probó con 1, 2, 3 y 5 documentos combinados para confirmar el patrón.

- **🟠 Segundo bug encontrado durante el mismo diagnóstico: página en
  blanco entre cada planilla**. Al arreglar la corrupción y volver a medir
  con Word, 3 documentos combinados daban **5 páginas** en vez de 3 (patrón
  exacto: `[planilla][blanco][planilla][blanco][planilla]`). Causa:
  `Document.add_page_break()` crea un `<w:p>` **nuevo** para alojar el
  salto de página. La plantilla está ajustada al límite exacto de 1 página
  por planilla (ver "PLANTILLA — SEGUNDA PÁGINA EN BLANCO", más arriba en
  este archivo: margen inferior y tamaño de fuente recortados a propósito,
  sin margen de sobra) — ese párrafo adicional ya no cabe en la página que
  se acaba de llenar, desborda solo él a la página siguiente, y como es el
  párrafo que contiene el salto, dispara un segundo salto real, empujando
  la siguiente planilla una página más allá y dejando una página casi
  vacía en el medio. **Corregido**: `_insertar_salto_pagina_en_ultimo_parrafo()`
  agrega el `<w:br w:type="page"/>` como un run **dentro del último
  párrafo ya existente** de la planilla anterior (que ya cabía en su
  página) en vez de crear un párrafo nuevo. Verificado con Word real: 1,
  2, 3 y 5 documentos combinados dan exactamente esa cantidad de páginas,
  sin blancos intermedias.

- **Verificado end-to-end con los 451 alumnos reales del colegio**
  (2026-07-17, mismo dataset de la auditoría del .zip del 2026-07-16):
  `generar_documento_unico_preinscripciones` tarda **18s** y produce un
  `.docx` de **3.9 MB** — bien por debajo del timeout de 120s de
  `descargarPreinscripcionMasivaBlob`; el riesgo de timeout que se había
  dejado como pendiente en la primera pasada queda descartado para el
  tamaño actual del colegio. Abierto con Word real: sin errores, 451
  páginas exactas (1 por alumno), orden alfabético correcto.

- El endpoint (`PlanillaPreinscripcionMasivaView`) reordena por
  `.order_by('apellido', 'nombre')` a nivel de queryset (case-sensitive en
  SQLite/Postgres por default) y **además** `generar_documento_unico_preinscripciones`
  reordena en Python con `.lower()` antes de combinar — la ordenación de
  BD queda redundante para el modo `unico` pero se dejó tal cual porque el
  modo `individual` (.zip) sigue dependiendo de ella y cambiarla afecta a
  ambos.

## Pendiente de esta pasada

- **Verificación visual pixel-a-pixel de la alineación con tab stops** —
  se confirmó que el `.docx` combinado abre correctamente en Word real y
  que cada planilla ocupa exactamente 1 página (con datos reales de los
  451 alumnos), pero no se hizo una revisión visual campo por campo de
  que el tab stop al 45% del ancho de celda quede "prolijo" en todos los
  casos (nombres/direcciones muy largos podrían acercarse al borde de la
  celda). Recomendado que alguien lo revise abriendo el archivo en Word
  antes de considerar cerrado ese criterio de aceptación específico.
- **Lección para la próxima vez que se genere/edite un `.docx`
  programáticamente en este proyecto**: `python-docx` NO valida la
  integridad OOXML al guardar ni al releer — un archivo puede "andar" con
  `python-docx` y estar corrupto para Word. Este entorno tiene Word
  instalado (confirmado vía registro de Windows) y se le pudo instalar
  `pywin32` para abrir archivos con Word real por COM y leer
  `ComputeStatistics(wdStatisticPages)` como verificación de que el
  archivo realmente abre y cuántas páginas tiene — usar ese método (no
  solo re-leer con `python-docx`) para verificar cualquier `.docx`
  generado o combinado programáticamente antes de darlo por bueno.

---

# BUG — LOGOS DEL RECIBO NO SE VEÍAN EN OTROS DISPOSITIVOS (2026-07-18)

Reportado por el usuario: el logo del colegio y el de AVEC (Configuración ›
Logos del Recibo de Pago) se veían bien en la PC donde se subieron, pero
"desaparecían" al entrar desde otro dispositivo. Causa confirmada: no era
caché — `useLogosRecibo.js` guardaba los logos como base64 en
`localStorage` (`octopus_logos_recibo`), nunca se enviaban al backend. Cada
dispositivo/navegador tenía su propio `localStorage`, así que solo el que
subió el logo lo tenía.

**Implementado (movidos al backend, VPS Hostinger con disco persistente,
no requiere S3/Cloudinary):**

- `ConfiguracionSistema` (`secretaria/models.py`) ganó `logo_colegio` y
  `logo_avec` (`ImageField(upload_to='configuracion/logos/')`), migración
  `0016_configuracionsistema_logo_avec_and_more`. Se mantuvo `logo_url`
  (URL externa) sin tocar — es un campo distinto, no relacionado.
- `ConfiguracionSistemaSerializer` valida tipo (`image/png|jpeg|webp`) y
  peso (máx. 2 MB) de ambos campos.
- `ConfiguracionSistemaView.post` (`secretaria/views.py`) ya aceptaba
  multipart sin cambios (DRF trae `MultiPartParser` por defecto). Se
  agregó manejo explícito de borrado: DRF's `FileField` rechaza un string
  vacío como dato inválido (no lo interpreta como "borrar el archivo"), así
  que el frontend manda un flag `logo_colegio_clear=true`/`logo_avec_clear=true`
  aparte, y la vista borra el archivo del disco (`.delete(save=False)`)
  y limpia el campo antes de guardar. Las 3 instancias de
  `ConfiguracionSistemaSerializer` en la vista ahora reciben
  `context={'request': request}` para que las URLs de los `ImageField`
  salgan absolutas (con host) en vez de rutas relativas `/media/...`.
- `useLogosRecibo.js` (frontend) reescrito: ya no usa `localStorage`, sube
  el archivo real vía `multipart/form-data` al mismo endpoint de
  configuración (`secretaria/configuracion/`) y lee el estado actual desde
  `config.logo_colegio`/`config.logo_avec` (prop compartida con
  `useConfiguracion`).
- `utils/logosInstitucionales.js` (nuevo): helper con caché en memoria que
  hace `GET secretaria/configuracion/` y descarga cada logo como blob,
  convertido a data-URI (`FileReader.readAsDataURL`). Necesario porque
  `jsPDF.addImage()` (usado en `nominaPDF.js`) solo acepta data-URIs/
  `HTMLImageElement`/`HTMLCanvasElement`, no URLs remotas — así que no basta
  con devolver la URL del backend, hay que descargarla y convertirla antes
  de dibujar el PDF. Se invalida (`invalidateLogosInstitucionalesCache`)
  cada vez que se guardan logos nuevos desde Configuración.
- Consumidores migrados de `localStorage` a este helper:
  `utils/printReciboCobranza.jsx` (ahora `async`, ambos callers —
  `Comprobantes.jsx`, `Cobranza.jsx` — no usaban el valor de retorno, no
  hizo falta tocarlos), `hooks/useRecibo.js` (precarga los logos
  institucionales como valor inicial editable del formulario de recibo de
  nómina, vía `useEffect` en vez de lectura síncrona de `localStorage` en
  el `useState` inicial), `hooks/useInstitucionPDF.js` (ya no delega en
  `useLogosRecibo`, llama directo a `getLogosInstitucionales()`).
- **Migración one-shot de datos existentes**: `useLogosRecibo.js` detecta,
  la primera vez que carga `Configuracion.jsx` tras este cambio, si el
  navegador actual tiene logos guardados en el `localStorage` viejo
  (`octopus_logos_recibo`) y el backend todavía no tiene logos propios —
  en ese caso los sube automáticamente (conversión data-URI → `Blob` vía
  `atob`) y limpia la clave de `localStorage`. Así el usuario no pierde lo
  que ya había configurado en su PC habitual. Si la subida falla (red), no
  borra `localStorage` — reintenta en la próxima carga.

**No corregido / fuera de alcance:**

- No se agregó validación de dimensiones/aspect ratio a `logo_colegio`/
  `logo_avec` (mismo criterio que `Alumno.foto`, ver auditoría
  2026-07-09 más arriba en este archivo) — solo tipo MIME y peso.
- El módulo de nómina (`Recibos.jsx` / `useRecibo.js`) permite seguir
  subiendo un logo **distinto** por recibo individual como override manual
  (comportamiento preexistente, no relacionado con el bug reportado) — ese
  override sigue siendo solo en memoria del formulario, no se persiste en
  ningún lado; es intencional, es un ajuste puntual por documento, no la
  configuración institucional.
- No se probó manualmente en un segundo dispositivo real (solo se verificó
  el flujo de subida/lectura contra el backend) — recomendado que el
  usuario confirme entrando desde su celular u otra PC tras el deploy.

## MÓDULO NOTIFICACIONES — 2026-07-20

### 🔴 CRÍTICO (corregido)

1. **Toast de "prueba enviada" mentía sobre el resultado real** — ✅ RESUELTO
   - `useConfiguracionNotificaciones.js` (`sendTest`) y `useNotificaciones.js`
     (`handleEnviarPrueba`) mostraban `toast.success` con solo recibir un
     200 HTTP, sin mirar `resultados.email === 'fallido'` que ya devolvía
     el backend. Esta es la causa raíz de "dice que funciona pero el
     correo nunca llega" reportado por el usuario — no era problema de
     configuración SMTP.
   - Corregido en ambos hooks: ahora el toast y `testResult.ok` reflejan
     el resultado real por canal.

2. **Sin soporte SSL implícito (puerto 465)** — ✅ RESUELTO
   - `notificaciones/services.py::enviar_email` solo pasaba `use_tls` a
     `get_connection()`, nunca `use_ssl`. Hostinger (y muchos proveedores)
     usan puerto 465 con SSL implícito, no STARTTLS — con la config vieja,
     usar 465 rompía la conexión o silenciosamente no llegaba a intentar
     el envío real. Ahora se detecta `puerto == 465 → use_ssl=True` y se
     ignora el toggle de TLS en ese caso.

### 🟡 MEDIO — arquitectura ampliada, no corregido del todo

3. **Dos implementaciones paralelas de "configuración de notificaciones"** — ⏳ PENDIENTE
   - `pages/Configuracion.jsx` + `hooks/useNotificaciones.js` tiene una
     card de "estado" (líneas ~822-860) que lee `configNotif.email?.activo`,
     `configNotif.email?.host`, etc. — un shape **anidado** que el backend
     nunca devolvió (el endpoint `notificaciones/configuracion/` siempre
     devolvió un dict plano: `email_activo`, `email_host`...). Esa card
     probablemente muestra guiones/vacío desde que se escribió; es código
     muerto o roto, no se tocó porque no es la pantalla real que usa el
     usuario (esa es `ConfiguracionNotificaciones.jsx`).
   - Hay además un formulario de "prueba" duplicado en `Configuracion.jsx`
     (`handleEnviarPrueba`) que apunta al mismo endpoint `notificaciones/probar/`
     que la pantalla real `ConfiguracionNotificaciones.jsx`. Sugerido:
     eliminar la card de estado rota y el formulario de prueba duplicado
     de `Configuracion.jsx`, dejando `ConfiguracionNotificaciones.jsx`
     como única fuente de verdad. No implementado — cambio de UI que
     conviene confirmar con el usuario antes de borrar código visible.

### Ampliación: remitente por área (cobranza / control de estudios)

- Nuevo modelo `PerfilEmailRemitente` (`notificaciones/models.py`) —
  credenciales SMTP independientes por área (`cobranza`,
  `control_estudios`), en vez del singleton único `ConfiguracionNotificaciones`
  que antes servía **todos** los correos del sistema.
- Migración `0003_perfilemailremitente_alter_notificacionlog_tipo.py` copia
  la config SMTP existente al perfil `cobranza` (data migration), así no
  se pierde lo ya configurado en producción.
- `ConfiguracionNotificaciones` (singleton) ahora solo guarda
  `director_email` + campos de WhatsApp — los campos `email_*` quedan en
  el modelo por compatibilidad de la migración de datos pero ya no se
  exponen ni editan vía `ConfiguracionNotificacionesView` (ver
  `CAMPOS_EMAIL` en `notificaciones/views.py`). Podrían eliminarse en una
  migración futura si se confirma que nada más los lee.
- `enviar_email()` ahora recibe `area='cobranza'` (default) y busca el
  perfil correspondiente; se agregó soporte de `adjuntos` (lista de
  tuplas `(nombre, bytes, mimetype)`) para poder mandar el comprobante
  `.docx` de inscripción adjunto.
- `notificar_comprobante_inscripcion()` (nuevo, en `services.py`) se
  dispara vía Celery (`task_notificar_comprobante_inscripcion`) desde
  `InscripcionNuevaView.post` (`secretaria/views.py`) — envía desde el
  perfil `control_estudios` al crear una inscripción. **No** se dispara
  al reimprimir el comprobante desde `ComprobanteInscripcionView` (correcto:
  ese endpoint es solo para descarga manual, no debe reenviar el correo).
- **Pendiente de configurar en producción**: crear la segunda casilla en
  Hostinger (ej. `controldeestudios@clhma.com`) y cargar sus credenciales
  en la pestaña "Control de Estudios" de `ConfiguracionNotificaciones.jsx`
  — sin esto, los comprobantes de inscripción no se envían (el perfil
  queda con `email_activo=False` por default y `enviar_email` no
  intenta la conexión SMTP).
- **No verificado en navegador**: el build de frontend y `manage.py check`
  pasan limpios, pero no se pudo hacer login end-to-end en un servidor de
  desarrollo local para probar clic-a-clic (no había credenciales de un
  usuario con rol autorizado disponibles en este entorno, y no se debe
  resetear contraseñas de usuarios existentes sin permiso explícito).
  Recomendado que el usuario pruebe el flujo completo (pestañas, guardar,
  probar email, crear una inscripción de prueba) antes de darlo por
  cerrado.

# COMPROBANTE DE INSCRIPCIÓN — PAGOS FUERA DE TRANSFERENCIA/EFECTIVO NO APARECÍAN (2026-07-22)

Bug encontrado al revisar por qué el comprobante no mostraba "todos los datos
disponibles en el sistema": `_buscar_metodo()` (`secretaria/utils_preinscripcion.py`)
solo buscaba el método `transferencia` para rellenar "Nº DE TRANSFERENCIA" y
los bancos. Un pago hecho por **Pago Móvil, Punto de Venta, Zelle o Stripe**
quedaba completamente fuera del documento — ni monto ni referencia en ningún
campo — aunque el pago existiera y estuviera registrado.

- **Decisión del usuario**: la planilla física solo tiene casillas de
  "TRANSFERENCIA" y "EFECTIVO" (no hay campo propio para Pago Móvil/Zelle/
  Stripe), así que se decidió tratar Pago Móvil, Punto de Venta, Zelle y
  Stripe como "transferencia" a efectos del documento — se suman sus montos
  y referencias en `_combinar_metodos_transferencia()` (reemplaza a
  `_buscar_metodo()`), y el banco de origen/destino se toma del primer
  método que sí tenga banco asociado (Pago Móvil/Punto de Venta/
  Transferencia; Zelle y Stripe no tienen banco en
  `calcular_datos_administrativos_inscripcion`, `cobranza/services.py`).
- El campo "CÉDULA" del estudiante se revisó también (candidato obvio a
  "dato faltante") pero se mantuvo en blanco a propósito — decisión
  reconfirmada por el usuario, ver punto 1 de la sección "MÓDULO
  PRE-INSCRIPCIÓN" más arriba: no existe cédula de identidad del alumno en
  el modelo, solo `cedula_escolar` (matrícula interna).
- No se tocó `_sumar_montos_efectivo()` (efectivo/efectivo_ves siguen igual).
- **No verificado en navegador**: no se generó un comprobante real con un
  pago por Zelle/Pago Móvil en este entorno para confirmar visualmente el
  resultado — se validó por lectura de código (`py_compile` limpio). Se
  recomienda que el usuario reimprima el comprobante de un alumno con un
  pago no-transferencia/no-efectivo para confirmar que ahora aparece.

---

# FASE 0 — HOUSEKEEPING (2026-07-27)

Primera fase de `docs/PLAN_EXPANSION_V2.md`. Alcance: eliminar inconsistencias
de documentación y código muerto de Stripe (pago en línea descontinuado, fuera
de alcance por decisión del cliente) antes de sumar los módulos nuevos. Sin
modelos ni migraciones.

**Implementado:**
- `README.md`: quitado "Stripe Checkout" del listado de stack y toda la
  sección de setup de Stripe CLI/webhook.
- `octopus-api/.env.example` y `octopus-frontend/.env.example`: quitadas
  `STRIPE_SECRET_KEY`/`STRIPE_WEBHOOK_SECRET`/`STRIPE_PUBLISHABLE_KEY` y
  `VITE_STRIPE_PUBLISHABLE_KEY` — ninguna la lee `config/settings.py` (grep
  sin resultados), eran variables muertas.
- `authentication/views.py:375`: corregido el docstring de
  `ActivarPortalMasivoView`, que decía `POST /api/auth/activar-portal-masivo/`
  cuando la ruta real (`authentication/urls.py:12` + `config/urls.py:11`) es
  `/api/authentication/activar-portal-masivo/`.
- `portal/tests.py`: eliminada la clase `StripeWebhookTests` completa (3 tests
  que fallaban de forma preexistente, ver punto 4 más arriba en este archivo —
  posteaban a `/api/portal/stripe/webhook/`, ruta que ya no existe en
  `portal/urls.py`).
- `octopus-api/requirements.txt`: quitado `stripe==15.2.0` — sin ningún
  `import stripe` real en código productivo tras eliminar los tests
  (verificado por grep en todo `octopus-api/**/*.py`).

**Decisión pendiente resuelta — NO se retira el choice `'stripe'` de `cobranza`:**
`docs/PLAN_EXPANSION_V2.md` dejaba como decisión abierta si retirar
`('stripe', 'Stripe (Pago Online)')` de `cobranza/models.py:81` (y su eco en
`cobranza/services.py:230`). Se investigó antes de decidir: 0 registros
históricos con `metodo_pago='stripe'` en la BD local de desarrollo (no
concluyente para producción, sin acceso a ella desde este entorno). Pero se
encontró algo más determinante — `secretaria/utils_preinscripcion.py:181,193`
(`_combinar_metodos_transferencia`, usado por Pre-Inscripción individual y
masiva) hace `dict(Pago.METODOS)[c] for c in _CODIGOS_TIPO_TRANSFERENCIA`
sobre una tupla que incluye `'stripe'` de forma hardcodeada. Si el choice se
retira de `Pago.METODOS`, esa línea lanza `KeyError: 'stripe'` en **cada**
generación de planilla de pre-inscripción, sin importar si existen o no pagos
históricos con ese método — no es un riesgo condicional, es un crash
garantizado de una función en uso activo. Sumado a que tocar el choice
requiere migración nueva en `cobranza/migrations/`, se decidió dejarlo
intacto: toca dos módulos (`cobranza` y `secretaria`) que la propia v2 protege
explícitamente por tener desarrollo activo. Si se retoma esta limpieza más
adelante, hay que actualizar `_CODIGOS_TIPO_TRANSFERENCIA` en el mismo cambio.

**Fuera de alcance de esta pasada (anotado, no tocado):**
- `authentication/views.py.bak` — archivo de respaldo suelto sin versionar
  valor real, mismo patrón que `nominaPDF.js.bak` (ya anotado en la sección
  "MÓDULO NOMINA" de este archivo). No se borró por no ser parte del alcance
  pedido de Fase 0.

---

# FASE 1 — DIARIO DE CLASES: ASISTENCIA EXTENDIDA + INCIDENTES (2026-07-27)

Implementado según `docs/PLAN_EXPANSION_V2.md` (Fase 1): campo `Asistencia.estado`
(P/A/J/R, aditivo — no se tocaron `presente`/`justificada`) + nuevo modelo
`IncidenteDisciplinario`. Scoping de docente por sección vía `Materia.docente`
(nueva clase `IsDocenteAsignadoOrSecretariaOrAbove`, `academico/views.py`).
Verificado end-to-end en navegador (docente marca "Retardado" y crea un
incidente con sección propia; ambos casos confirmados también contra la BD) y
con 15 tests nuevos en `academico/tests.py` (antes el app no tenía ningún test).

**Housekeeping pendiente que se hizo visible al tocar este módulo (no corregido,
fuera de alcance de Fase 1):**

1. **`react-hooks/set-state-in-effect` falla en todo el proyecto, no solo en
   código nuevo** — el patrón `useEffect(() => { fetchX(); }, [fetchX])` (fetch
   inicial llamando un `useCallback` que hace `setState`) está en
   `useAsistencia.js`, `useBoletin.js`, y ya estaba documentado como pendiente
   en `useNomina.js` (ver sección "MÓDULO NOMINA" de este archivo). Los hooks
   nuevos de esta fase (`useIncidentes.js`) replican el mismo patrón a
   propósito, por consistencia con el resto del código — no se corrigió aquí
   porque exigiría tocar hooks fuera del alcance de Fase 1 y no bloquea el
   build (`vite build` no corre `eslint`). Si se decide resolverlo, conviene
   hacerlo de una vez para todos los hooks afectados en una pasada dedicada,
   no módulo por módulo.

2. **`Asistencia` no tiene relación con `Materia`/`Horario`** — a diferencia de
   lo que asumía el diseño original (`docs/TRD.md` v1), el modelo real solo
   tiene `alumno` + `fecha` (una asistencia por alumno por día, no por bloque
   de clase/materia). El scoping de docente implementado para Fase 1 infiere la
   sección autorizada comparando `grado_seccion` contra las `Materia` activas
   del docente — funciona porque `grado_seccion` es el mismo string en ambos
   modelos, pero es un acoplamiento por convención de nombre, no por FK. Si en
   el futuro se necesita asistencia por bloque/materia (tal como sugería el
   diseño v1), este acoplamiento habría que revisarlo.

3. **`IncidenteDisciplinario.adjunto` no valida dimensiones/aspect ratio**,
   igual que el `ImageField` de `Alumno.foto` (ya anotado en la sección
   "NUEVA PLANILLA DE INSCRIPCIÓN" de este archivo) — solo tipo MIME (vía
   `serializers.ImageField` de DRF) y peso (5MB, `validar_tamano_adjunto` en
   `academico/models.py`).

4. **Búsqueda de alumnos (`secretaria/alumnos/?buscar=`) es `icontains` por
   campo separado** (`nombre__icontains` OR `apellido__icontains` OR ...), no
   por nombre completo concatenado — buscar "Juan Perez" no encuentra un
   alumno con `nombre='Juan'`/`apellido='Perez'` porque ninguno de los dos
   campos por separado contiene la cadena completa "Juan Perez". Se descubrió
   verificando el buscador de alumno del modal de incidentes (reutiliza
   `buscarAlumnos`, el mismo que ya usa `Boletin.jsx`), así que el mismo
   comportamiento ya existía antes de esta fase. No se corrigió por ser
   preexistente y compartido por otro módulo — si se toca, requeriría anotar
   un campo `nombre_completo` o usar `SearchVector`/concatenación en el
   backend (`secretaria/views.py::AlumnoListView.get_queryset`).

---

# FASE 2 — CENTRO DE COMUNICACIÓN (CIRCULARES) (2026-07-27)

Nueva app `comunicacion`: modelos `Circular`/`LecturaCircular`, endpoints admin
(`/api/comunicacion/circulares/...`) y portal (`/api/portal/comunicacion/circulares/...`),
notificación por email (`notificaciones/services.py::notificar_circular_nueva` +
tarea Celery `notificaciones/tasks.py::task_notificar_circular_nueva`), frontend
admin (`pages/Comunicacion.jsx`) y portal (`portal/pages/PortalComunicaciones.jsx`).
Sigue el diseño de `docs/PLAN_EXPANSION_V2.md` Fase 2: broadcast completo a todos
los `RepresentanteUser` activos, sin segmentación por grado/sección, sin polling.

1. **Verificado con datos reales del colegio en navegador** (2026-07-27): director
   publica circular con `requiere_confirmacion=True` → se crean 2 `LecturaCircular`
   (una por representante con portal activo) → representante ve badge "1 sin leer",
   confirma con "He leído" → estado se refleja en el panel admin ("¿Quién leyó?").
   Probado también en viewport 375px (portal y panel admin) sin overflow horizontal.

2. ✅ **RESUELTO — `.delay()` de Celery bloqueaba la request 2-4 minutos cuando
   Redis no está corriendo** (`Retry limit exceeded while trying to reconnect to
   the Celery result store backend`). Causa raíz: por defecto, cada `.delay()`
   intenta además guardar el estado inicial/final de la tarea en el *result
   backend* (Redis); si no está disponible, kombu reintenta con backoff durante
   varios minutos antes de lanzar la excepción — el `try/except` de la vista
   la atrapa igual, pero solo después de ese retraso, bloqueando la respuesta
   HTTP completa (el servidor de desarrollo es single-threaded). Se confirmó
   por grep que **ninguna tarea del proyecto lee su `AsyncResult`** (todas son
   fire-and-forget), así que guardar el resultado no le sirve a nadie.
   **Fix aplicado**: `CELERY_TASK_IGNORE_RESULT = True` en
   `config/settings.py` (junto a `CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND`) —
   con esto la escritura al result backend ni se intenta, y el `.delay()` solo
   necesita el intento (rápido) de publicar en el *broker*. Verificado con
   Redis apagado: bajó de 2-4 minutos a **~4 segundos** por llamada (medido con
   `task_notificar_circular_nueva.delay()` directo en shell, y confirmado de
   nuevo end-to-end en el navegador: publicar circular pasó de colgarse a
   responder en ~2s). Aplica a **todas** las tareas Celery del proyecto
   (comprobantes, mora, bienvenida, etc.), no solo a Comunicación, ya que
   ninguna de ellas depende de resultados. Suite completa
   (`portal`, `notificaciones`, `academico`, `comunicacion`) vuelta a correr
   tras el cambio: 51 tests, mismos 2 fallos preexistentes de siempre (ver
   punto 4 de la sección "BACKEND — GENERACIÓN AUTOMÁTICA DE MENSUALIDADES"),
   nada nuevo roto.

3. **Ruteo del portal dividido en dos archivos de urls** (`comunicacion/urls.py`
   para el panel admin, `comunicacion/urls_portal.py` para el portal), en vez de
   un solo `comunicacion/urls.py` con un sub-prefijo `portal/` como proponía el
   plan inicial. Motivo: `portalClient.js` (frontend) tiene `baseURL` fija en
   `/api/portal/` — todas las llamadas del portal son rutas relativas a ese
   prefijo, igual que `portal/urls.py` ya existente. Para que
   `comunicacion.service.js` del portal pudiera reutilizar `portalClient` sin
   duplicar el interceptor de refresh de token (60+ líneas en `portalClient.js`),
   los endpoints de circulares para representantes se montan en
   `config/urls.py` bajo `api/portal/comunicacion/` en vez de
   `api/comunicacion/portal/`. Los permisos/autenticación (`PortalJWTAuthentication`
   vs. default admin) no cambian, solo el prefijo de URL.

---

# FASE 3 — PORTAL DOCENTE + MENSAJERÍA BIDIRECCIONAL (2026-07-28)

Implementado según `docs/PLAN_EXPANSION_V2.md` (Fase 3): el docente reutiliza el
JWT/login del panel admin (sin auth separada), gana una sección "Mis Materias"
con Notas + Material de Estudio, y se extiende `comunicacion` con
`MensajeDirecto` para chat docente↔representante. Verificado end-to-end en
navegador (login docente → notas → material → nueva conversación → login
portal representante → respuesta → confirmado en ambos lados) y con 32 tests
de backend (`academico` + `comunicacion`) en verde.

## Decisiones de diseño (no negociables, ya implementadas)

1. **Notas: el docente solo edita su propia materia, no toda la sección.**
   A diferencia de Asistencia/Incidentes (`IsDocenteAsignadoOrSecretariaOrAbove`,
   que valida por `grado_seccion`), `NotasGradoView.post` (`academico/views.py`)
   ahora valida `Materia.docente_id == request.user.id` para el rol docente —
   más estricto porque una sección tiene varias materias con distintos
   docentes. No se reutilizó `IsDocenteAsignadoOrSecretariaOrAbove` por esto.

2. **`MensajeDirecto` no tiene FK a `Materia`** — es por `alumno` únicamente
   (igual que el modelo del TRD). Consecuencia asumida: si dos docentes
   distintos le escriben al representante sobre el mismo alumno, ambas
   conversaciones comparten un solo hilo en la bandeja del representante
   (`comunicacion/views.py::MensajeDirectoPortalListCreateView`). No se separó
   por docente para no inventar un concepto de "conversación" que el modelo
   del TRD no contemplaba.

3. **El representante nunca inicia una conversación en frío.** Solo puede
   responder dentro de un hilo que ya tenga al menos un mensaje de un docente
   (`MensajeDirectoPortalListCreateView.post` exige un
   `MensajeDirecto` previo con `destinatario_representante=rep_user` para ese
   alumno; si no existe, 400). Decisión tomada porque el modelo no tiene forma
   de saber a cuál de los N docentes de un alumno debería dirigirse un mensaje
   nuevo del representante — evita esa ambigüedad sin agregar un selector de
   destinatario en el portal.

4. **El docente requiere que el representante ya tenga `RepresentanteUser`
   activo** para poder escribirle (`alumno.representante.portal_user`, 400 si
   no existe o está inactivo). No se crea el acceso al portal automáticamente
   desde este flujo — sigue siendo responsabilidad del flujo de aprobación de
   comprobantes/activación manual que ya existía en `portal`.

5. **`GestionMateria.jsx` tiene solo 2 tabs (Notas, Material)**, no 3. El
   primer boceto de este plan incluía un tab "Mensajes" por materia, pero se
   descartó al escribir el backend: `MensajeDirecto` es por alumno, no por
   materia (punto 2), así que no encaja como tab de una materia puntual.
   Mensajes vive en su propia ruta (`/mensajes`, sidebar → Comunicación).

## Deuda técnica anotada, no corregida

1. **Los 4 hooks nuevos (`useMisMaterias`, `useMateriales`, `useMensajes`,
   `usePortalMensajes`) disparan el mismo patrón `react-hooks/set-state-in-effect`
   que ya reporta el lint en código preexistente** (`useCirculares.js:30`,
   `useLapsos.js`, y el ya documentado en `useNomina.js` — ver sección
   "MÓDULO NOMINA" de este archivo). Se replicó el patrón existente por
   consistencia en vez de introducir un estilo nuevo solo para estos hooks;
   sigue pendiente una pasada de refactor a nivel de todo el proyecto, no de
   esta fase puntual.

2. **`useMensajes.js` agrupa conversaciones client-side** sobre el resultado
   completo de `GET /api/comunicacion/mensajes/` (sin filtro), en vez de que
   el backend devuelva ya agrupado. Aceptable mientras el volumen de mensajes
   por docente sea bajo (few-hundred range); si un docente acumula miles de
   mensajes con muchos alumnos distintos, esa vista debería paginarse y la
   agrupación por conversación debería resolverse en el backend (mismo
   criterio de "no paginar hasta que el volumen lo justifique" ya aplicado a
   Notas/Asistencia, documentado en la sección "PAGINACIÓN DE LISTADOS").

3. **`ModalNuevaConversacion.jsx` duplica casi línea por línea el buscador de
   alumnos de `ModalNuevoIncidente.jsx`** (debounce, dropdown, click-outside).
   No se extrajo a un hook/componente compartido (`useBuscadorAlumno` o
   similar) en esta pasada para no tocar `ModalNuevoIncidente.jsx` fuera del
   alcance de esta fase; si aparece un tercer lugar que necesite el mismo
   buscador, vale la pena extraerlo.

4. **Sin WebSockets ni polling para mensajes nuevos** — coherente con la
   decisión ya tomada en Fase 2 para circulares (ver `PLAN_EXPANSION_V2.md`),
   pero a diferencia de circulares (que se ven al recargar el dashboard),
   aquí no hay ningún indicador de "mensajes sin leer" en el navbar/sidebar
   todavía. El representante o el docente solo se enteran de un mensaje nuevo
   por email (`notificar_mensaje_directo`) o al entrar manualmente a
   `/mensajes` / `/portal/mensajes`. Si el uso real lo justifica, un badge
   con polling de 30s (mismo patrón ya descartado para circulares, ver TRD)
   sería el siguiente paso natural.

5. **Datos de prueba usados para la verificación en navegador de esta fase
   (usuario `docente_demo`, representante `V99999999`, alumno `DEMO001`,
   materia "Ciencias Demo", lapso "1er Lapso 2025-2026") se crearon y
   eliminaron en la misma sesión** — no quedaron en la base de datos. Se
   confirmó de paso que `academico` no tenía ningún `Materia`/`Lapso` real
   cargado todavía (0 registros antes de esta verificación), a diferencia de
   `secretaria` que ya tiene 452 alumnos reales importados.

---

# FASE 4 — SEGUIMIENTO GRÁFICO (2026-07-28)

Backend: `academico/services.py` (nuevo) con `calcular_rendimiento_alumno`,
`calcular_rendimiento_seccion` y `generar_alertas_rendimiento`; modelo
`AlertaRendimiento` (único modelo nuevo); vistas admin
(`RendimientoAlumnoView`/`RendimientoSeccionView`/`AlertasRendimientoView`,
`IsAdminOrAbove`) y vista portal (`RendimientoAlumnoPortalView`,
`PortalJWTAuthentication`, mismo patrón que `comunicacion/urls_portal.py`);
cron Celery diario (`alertas-rendimiento-diario`, 6am). Frontend: `recharts`
(aprobado por el usuario sobre `chart.js`); página admin `/rendimiento`
(mapa de calor + alertas) y `/portal/rendimiento` (gráficas del representante,
reutilizando `EstudianteSelector`). 32 tests de `academico` pasando (11 nuevos
de esta fase). Verificado en navegador (admin + portal, datos de prueba
creados y eliminados en la misma sesión — no había ningún `Lapso`/`Nota` real
cargado en la BD antes de esta verificación, igual que se documentó en Fase 3).

1. **Umbral aprobatorio fijo en 10 (escala 0-20)**, no configurable — el
   `Configuracion.promedio_minimo_aprobatorio` que proponía `TRD.md` v1 no
   existe como campo real (`secretaria.ConfiguracionSistema` no lo tiene) y
   agregarlo habría sido un modelo/campo nuevo fuera del alcance aprobado
   (que solo contemplaba `AlertaRendimiento`). Si el colegio pide un umbral
   configurable por grado/materia, agregar el campo a `ConfiguracionSistema`
   y reemplazar la constante `UMBRAL_APROBATORIO` en `academico/services.py`
   por una lectura de configuración.

2. **La asistencia del endpoint `rendimiento/alumno/{id}/` es global, no por
   lapso** — `Asistencia` no tiene FK a `Lapso`/`Materia` (solo `alumno` +
   `fecha`), así que el porcentaje mostrado en el portal es acumulado de
   todo el historial del alumno, no del lapso seleccionado. Coincide con el
   ejemplo de respuesta de `TRD.md`, pero si más adelante se quiere
   asistencia por lapso, `calcular_rendimiento_alumno` tendría que filtrar
   `Asistencia.fecha` contra `Lapso.fecha_inicio/fecha_fin` (el dato ya
   existe, solo falta acotar la consulta).

3. **`AlertasRiesgoList` (admin) no tiene drill-down al perfil del alumno**
   — el flujo v1 (`APP_FLOW.md`) sugería "click → perfil del alumno con
   gráficas detalladas", pero no existe hoy una ruta de "ficha de alumno"
   navegable por `id` fuera de `ListaAlumnos.jsx` (que abre el drawer desde
   estado local, no desde una URL). Se dejó fuera del alcance aprobado por
   simplicidad; si se pide, lo más simple es agregar un parámetro de query a
   `ListaAlumnos` (`?abrir=<alumno_id>`) que abra `SidebarFichaAlumno`
   automáticamente al montar.

4. **Bottom nav del portal pasó de 5 a 6 íconos** (`PortalLayout.jsx`) al
   agregar "Rendimiento". Verificado en 375px sin overflow horizontal, pero
   es el límite razonable de íconos en una fila con `justify-around` sin
   rediseñar el patrón de navegación — si se agrega una Fase 6/7 con otra
   sección de nivel superior en el portal, conviene migrar a un menú "Más"
   en vez de seguir sumando íconos.

---

# FASE 6 — PWA + PUSH (2026-07-28)

Se agregó instalabilidad (`vite-plugin-pwa`, manifest, Service Worker con
Workbox) y notificaciones Web Push (`pywebpush`/`py-vapid`, VAPID) para el
Portal de Representantes. Respeta el límite de íconos del punto 4 anterior:
en vez de una 7ma sección en el bottom nav, la activación vive en un prompt
no bloqueante (`NotificacionesModal.jsx`, 10s post-login) y la gestión de
tipos activos se agregó dentro de la página "Ajustes" ya existente
(`PortalCambiarContrasena.jsx`).

1. **`cffi` estaba roto en el venv de desarrollo antes de esta fase**
   (`ModuleNotFoundError: No módulo _cffi_backend` al importar
   `cryptography.hazmat`) — la instalación existente de `cffi==2.0.0` no
   tenía el binario compilado para Python 3.14 en Windows. No lo causó esta
   fase (nadie importaba `cryptography.hazmat` directamente hasta que
   `py-vapid` lo necesitó), pero bloqueaba generar las claves VAPID.
   **Corregido**: `pip install --force-reinstall cffi` resolvió a `2.1.0`,
   que sí trae el binario; `requirements.txt` actualizado a esa versión. Si
   el mismo error reaparece en otro entorno (otro Python/SO), es el mismo
   fix.

2. **`SuscripcionPushView.get()` es un endpoint agregado sobre la marcha**,
   no estaba en el plan original (que solo contemplaba POST/DELETE/PATCH) —
   se necesitó para que la UI de toggles en Ajustes pudiera inicializar su
   estado (saber si ya hay una suscripción activa y qué tipos tiene). Devuelve
   el estado agregado de la cuenta (primera suscripción activa encontrada),
   no por dispositivo — coherente con que `PATCH .../tipos/` también aplica
   a todas las suscripciones activas del representante, no a una sola.

3. **Íconos del manifest (`public/icons/icon-192.png`, `icon-512.png`) son
   un placeholder generado automáticamente** (recorte/centrado de
   `public/favicon.png`, que no es un ícono cuadrado ni pensado para esto).
   Funcional para que el manifest sea instalable, pero conviene reemplazarlos
   por un ícono cuadrado diseñado a propósito cuando el colegio/diseño lo
   defina.

4. **`favicon.png` (fuente, 7MB) y cualquier logo de colegio subido por API
   quedaron fuera del precache** (`globIgnores: ['**/*.png']` en
   `vite.config.js`) porque excedían el límite de 2MB de Workbox y rompían
   el build (`generateSW`). Se sirven igual vía la regla de runtime caching
   `CacheFirst` para imágenes — solo cambia que no quedan disponibles la
   primera vez sin conexión (edge case aceptable para un logo, no para el
   shell de la app). Si se agregan íconos PWA adicionales más pesados,
   revisar si siguen cayendo bajo este `globIgnores` accidentalmente.

5. **Envío real de push no se pudo probar end-to-end en este entorno**
   (requiere HTTPS válido; `localhost` alcanza para registrar el SW y crear
   la suscripción, pero varios navegadores exigen un origen seguro real para
   que el push efectivamente llegue). Verificado hasta donde el entorno lo
   permite: suscripción se registra correctamente en `SuscripcionPush`
   (backend), `enviar_push()` maneja 410/404 marcando `activa=False` (test
   unitario), y el flujo de negocio (circular/mensaje/pago/mora día 5-10)
   llama a `_push_representante()` sin romper el envío por email/WhatsApp
   existente aunque no haya suscripción o VAPID no esté configurado
   (`_vapid_configurado()` corta antes de intentar). Falta prueba real en
   el colegio piloto con HTTPS.

6. **Push "nota cargada" no está conectado a ningún evento real todavía** —
   `tipos_activos` default incluye `'nota'` (siguiendo el diseño de
   `docs/PLAN_EXPANSION_V2.md`/UI brief), pero no existe hoy ningún punto en
   el código que dispare una notificación al cargar/actualizar una
   calificación (ni por email, ni por push) — es tema de Fase 3 (Portal
   Docente), que todavía no tiene ese hook. Cuando se conecte, seguir el
   mismo patrón de `_push_representante(usuario_portal, 'nota', ...)` usado
   para los otros 3 tipos.

7. **`PortalLayout.jsx` importa `user` de `usePortalAuth()` sin usarlo**
   (`no-unused-vars` de eslint) — preexistente a esta fase (no lo tocamos,
   confirmado con `git diff` antes de anotar), se dejó igual por estar fuera
   del alcance pedido. Si se toca ese archivo de nuevo, aprovechar para
   quitar la variable o usarla.

---

# PORTAL DOCENTE — MÓDULO SEPARADO (2026-08-03)

A pedido explícito del usuario, se extrajo el "Portal Docente" (que hasta ahora
vivía dentro del panel administrativo, reutilizando `/login` y el JWT admin,
según `docs/PLAN_EXPANSION_V2.md` Fase 3) a un módulo completamente separado,
espejando la arquitectura del portal de representantes: login propio
(`/portal-docente/login`), JWT propio en localStorage (`docente_token`/
`docente_refresh_token`), rutas protegidas independientes.

**Esto reintroduce a propósito lo que el plan v2 había evitado**: un segundo
flujo de login/refresh a mantener en frontend. La decisión fue explícitamente
solicitada por el usuario tras una pregunta de confirmación, no un default.

## Qué se hizo

- **Backend** (`academico/views.py` + `academico/urls_portal_docente.py`,
  montado en `config/urls.py` bajo `api/portal-docente/`): `DocenteTokenView`
  (login, reutiliza `MyTokenObtainPairSerializer` sin duplicar emisión de JWT),
  `DocenteTokenRefreshView`, `DocenteCambiarContrasenaView`. Las vistas de
  negocio existentes (`DocenteMisMateriasView`, notas, asistencia, materiales,
  incidentes) **no se tocaron** — ya autorizan leyendo `request.user.perfil.rol`
  en vivo de la BD, por lo que aceptan cualquier JWT válido del usuario sin
  importar qué endpoint lo emitió.
- **Frontend**: módulo nuevo `src/portal-docente/` (client axios, contexto de
  auth, ruta protegida, layout mobile-first, login, mis materias, detalle de
  materia con tabs Notas/Asistencia/Material, mensajes, incidentes, cambiar
  contraseña). Rutas montadas en `App.jsx`, `DocenteAuthProvider` agregado a
  `AppProviders.jsx`.
- Se **eliminaron** `src/pages/MisMaterias.jsx`, `GestionMateria.jsx`,
  `Mensajes.jsx` (admin), `hooks/useMisMaterias.js`, `hooks/useMensajes.js`,
  `components/mensajes/ListaConversaciones.jsx` y `ModalNuevaConversacion.jsx`
  del panel admin — quedaron 100% reemplazados por sus equivalentes en
  `portal-docente/` y ya no tenían ningún caller tras retirar `ROLES.DOCENTE`
  de las rutas del panel admin. `ChatMensajes.jsx` se conservó (se reutiliza
  desde ambos portales).
- Se retiró `ROLES.DOCENTE` de `allowedRoles` en las rutas admin de
  `inscripciones`, `alumnos`, `representantes`, `notas`, `asistencia`,
  `incidentes` (`App.jsx`) y de los ítems correspondientes de `Sidebar.jsx`.

## Deuda técnica / riesgo conocido, no resuelto en esta fase

1. **El docente podía seguir autenticándose por `/login` (admin)** — ✅ RESUELTO
   en la misma pasada. `LoginView.post()` (`authentication/views.py`) ahora
   rechaza con 403 cualquier login cuyo `perfil.rol == 'docente'` (mismo
   criterio que `AdminJWTAuthentication` ya aplicaba para `representante`,
   pero a nivel de emisión de token, no solo de validación posterior). El
   docente solo puede obtener un JWT desde `/api/portal-docente/login/`.
   Tests: `academico.tests.DocenteBloqueadoEnLoginAdminTests` (2/2 OK) —
   confirma 403 para docente y 200 sin cambios para otros roles.

2. **No existe endpoint "alumnos de mi sección" dedicado para el docente**
   — `useAlumnosSeccion.js` (portal-docente) reutiliza el roster que ya
   devuelve `AsistenciaView` del día actual (siempre incluye a todos los
   alumnos del grado, tengan o no asistencia marcada) para poblar los
   selectores de alumno en "Nuevo incidente" y "Nueva conversación". Funciona,
   pero acopla dos features (selector de alumnos, asistencia) a un endpoint
   pensado para otra cosa. Si se agrega un endpoint real de roster, migrar
   este hook.

3. **`comunicacion/mensajes/` sin `alumno_id` devuelve una bandeja plana de
   mensajes individuales, no conversaciones agrupadas** — `DocenteMensajes.jsx`
   agrupa del lado del cliente (`useDocenteConversaciones.js`) por
   `alumno_id`, calculando último mensaje y no-leídos en JS. Con volumen alto
   de mensajes esto puede volverse costoso; considerar un endpoint de
   conversaciones agregadas en el backend si el volumen lo justifica.

4. **`IncidenteDisciplinario.adjunto` es `ImageField` (no acepta PDF)** —
   documentado en la UI (`accept="image/*"`), pero si en algún momento se
   quiere adjuntar un documento (ej. informe médico), el modelo no lo permite
   hoy.

5. **Sin branding dinámico del colegio en `DocenteLayout.jsx`** — a
   diferencia de `PortalLayout.jsx` (portal representantes), que lee colores
   del colegio vía `getConfigColegio()`, el portal docente usa un color fijo
   (`#0fa3b1`) vía variable CSS `--docente-primary`. No se conectó a
   propósito (no fue pedido); fácil de enchufar al mismo endpoint cuando se
   necesite.

Verificación: `python manage.py test academico comunicacion authentication`
→ 50/50 OK. `npm run build` limpio (Vite + PWA). `eslint` sobre los archivos
nuevos solo reporta `react-hooks/set-state-in-effect`/preserve-memoization,
el mismo patrón preexistente ya presente en `src/portal/` (representantes) —
no es una regresión de esta fase, es deuda técnica sistémica del proyecto.

**2026-08-03 — `pywebpush`/`redis` instalados en el venv**: estaban listados
en `requirements.txt` (`pywebpush==2.3.0`, `redis==8.0.0`) pero no instalados
en este entorno, causando 5 errores en la suite completa
(`notificaciones.tests.EnviarPushTests`, `portal.tests.RecordatoriosCobranzaTests`)
no relacionados con el portal docente. Instalados con la versión exacta que
pide `requirements.txt`; los 5 tests ahora pasan (6/6 incluyendo uno
adicional del mismo módulo). Quedan sin resolver, preexistentes y fuera de
alcance: los 2 fallos de `portal.tests` (comprobantes) y el de
`secretaria.tests` (N+1 queries) documentados arriba en este archivo.

**2026-08-03 — Bug crítico encontrado y corregido: usuarios nuevos quedaban
inactivos al crearlos desde Sistemas** (`authentication/serializers.py`,
`UserSerializer.create()`). Detectado al verificar el pedido del usuario de
que "si se registra un usuario como docente, debería tener acceso al portal
docente de inmediato": un test end-to-end (crear usuario vía
`POST /api/authentication/users/` → login inmediato) falló con 401
"Credenciales incorrectas". Causa raíz: DRF completa el campo `is_active`
con `False` cuando no viene en el body del request (comportamiento de
`BooleanField` con `required=False`, que **no** hereda el `default=True` del
modelo Django) — y `Sistemas.jsx` nunca envía ese campo al crear un usuario.
Esto afectaba a **cualquier rol**, no solo docente: todo usuario creado desde
el panel de Sistemas quedaba inactivo silenciosamente y no podía iniciar
sesión (ni en el panel admin ni, para docentes, en el portal) hasta que
alguien lo activara manualmente — sin ningún error visible en el momento de
la creación (el `POST` responde 201 igual). Corregido: `create()` ahora
fuerza `is_active=True` explícitamente cuando el campo no vino en el request
crudo (`self.initial_data`), respetando el valor si alguna vez se envía a
propósito. Test de regresión:
`academico.tests.DocenteRegistroYAccesoPortalTests` (crea un docente vía el
endpoint real de Sistemas y hace login inmediato contra
`/api/portal-docente/login/`). Verificado con
`python manage.py test authentication academico usuarios secretaria` →
51/52 OK (el único fallo es el de N+1 en `secretaria`, preexistente y no
relacionado).

## PORTAL DOCENTE — REDISEÑO DASHBOARD (widgets) 2026-08-03

Rediseño de `/portal-docente` (dashboard) a layout de widgets: rail lateral
en desktop (`DesktopRail.jsx`, solo `md+`, mismos íconos del bottom nav
móvil), grid de 2 columnas en `DocenteDashboard.jsx`, widgets extraídos a
`src/portal-docente/components/widgets/`. Mobile-first sin cambios de
comportamiento (stack vertical + bottom nav fija, sin rail).

- **Endpoint nuevo**: `GET /api/academico/docente/mi-horario/?limite=N`
  (`DocenteMiHorarioView` en `academico/views.py`) — devuelve las próximas
  clases del docente autenticado usando el modelo `HorarioClase` ya
  existente (antes solo se consultaba por `grado_seccion`, no había vista
  scoped por docente). Requiere rol `docente`.
- `MateriaDocenteSerializer` ahora incluye `cantidad_alumnos`
  (`Alumno.objects.filter(grado_seccion=...).count()`) para alimentar el
  widget de perfil docente. Es un count por sección, no por inscripción
  real a la materia — si en el futuro una materia no cubre a toda la
  sección, este número quedará impreciso.
- `useDocenteConversaciones` ahora también expone `mensajes` (la lista
  plana sin agrupar, ya se descartaba tras agrupar por conversación) —
  usado por `WidgetActividadSemana` para contar mensajes por día. El
  conteo de "incidentes" en ese widget es por `fecha` de registro, no por
  fecha del incidente en sí si difieren.
- 🟡 `--docente-primary` nunca estaba definida en `:root` (siempre caía al
  fallback hardcodeado `#0fa3b1`). Se agregó `--docente-primary: #0fa3b1;`
  en `index.css`. Sigue habiendo hex literal `#0fa3b1` repetido en varios
  componentes (Tailwind arbitrary values `text-[#0fa3b1]` no puede
  referenciar la variable CSS directamente) — no se migró todo a la
  variable en este cambio, fuera de alcance.
- 🟡 `WidgetMateriasTabla` introduce el primer patrón de "tabla" real del
  módulo docente (encabezado de columnas visible desde `md`); el resto de
  las páginas (`DocenteMaterias`, `DocenteMensajes`, `DocenteIncidentes`)
  siguen usando listas de cards. Si se agregan más tablas, conviene
  extraer un componente `<DataTable>` compartido en vez de repetir el
  patrón grid a mano.
- 🟢 Pendiente, no implementado: paginar `proximasClases` más allá del
  límite fijo pasado al hook (`useDocenteHorarioSemana(4)` en el
  dashboard) — suficiente para un widget resumen, pero si se reutiliza en
  una página de horario completo habría que quitar el límite o agregar
  paginación real.

## PORTAL DOCENTE — DASHBOARD v2: paleta, grid 12 columnas, módulo de eventos 2026-08-03

Segunda iteración sobre el rediseño anterior, a pedido del usuario tras ver
capturas del primer resultado: layout tipo grid de 12 columnas (inspirado en
un dashboard de referencia con sidebar + hero + widgets), nueva paleta de
color, acciones rápidas y un módulo nuevo de eventos de calendario.

- **Paleta**: se reemplazó el teal `#0fa3b1` por un índigo/violeta
  (`--docente-primary: #5b5fef`, `--docente-primary-dark: #4a4dd6`,
  `--docente-bg: #f6f6fb`) en `index.css`. **Alcance deliberadamente
  limitado**: se migró el chrome compartido (`DocenteLayout`, `DesktopRail`),
  todos los widgets del dashboard, y las dos páginas a las que apuntan las
  nuevas "Acciones rápidas" (`DocenteIncidentes.jsx`, `DocenteMensajes.jsx`,
  porque ya se estaban tocando para el auto-open de modal). **No** se tocó
  `DocenteLogin.jsx`, `DocenteMaterias.jsx`, `DocenteMateriaDetalle.jsx`,
  `DocenteCambiarContrasena.jsx` ni `components/mensajes/ChatMensajes.jsx`
  (compartido con el portal de representantes) — siguen en teal literal
  `#0fa3b1`. Esto deja una inconsistencia visual real entre el dashboard/nav
  y esas páginas hasta que se decida repintar el resto del portal.
- **Módulo de eventos de calendario** (nuevo, alcance acotado a "recordatorios
  personales del docente", no un calendario académico institucional):
  - Modelo `EventoCalendario` (`academico/models.py`, migración
    `0010_eventocalendario`): `propietario` (FK a `AUTH_USER_MODEL`),
    `titulo`, `fecha`, `hora` (opcional), `descripcion`, `tipo`.
  - Endpoints: `GET/POST academico/eventos-calendario/?mes=&anio=`,
    `DELETE academico/eventos-calendario/<pk>/`. **No están gateados por rol
    "docente"** — cualquier usuario autenticado puede crear/listar sus
    propios eventos (filtrado por `propietario=request.user`), a diferencia
    del resto de endpoints del portal docente que sí verifican
    `_get_rol(request) == 'docente'`. Decisión deliberada para que el modelo
    sea reutilizable si en el futuro se quiere el mismo widget en el panel
    admin — revisar si esto es aceptable o si se prefiere restringirlo.
  - `WidgetCalendario.jsx` ahora tiene navegación de mes (antes solo
    mostraba el mes actual, sin poder navegar), indicador de eventos por
    día, panel de eventos del día seleccionado con borrado, y botón "+"
    que abre `ModalNuevoEvento.jsx`.
- **Acciones rápidas** (`WidgetAccionesRapidas.jsx`): en vez de solo
  enlazar a las páginas de Incidentes/Mensajes, usa `<Link state={{nuevo:
  true}}>` y ambas páginas destino ahora leen `location.state?.nuevo` en un
  `useEffect` para auto-abrir su modal existente al llegar navegando desde
  el dashboard (y limpian el state con `navigate(..., {replace:true})` para
  que un refresh de página no reabra el modal). Patrón nuevo en el módulo
  docente — si se agregan más accesos directos similares, conviene
  extraerlo a un hook pequeño en vez de repetir el `useEffect` en cada
  página destino.
- **Hero** ahora también muestra la próxima clase (reutiliza
  `useDocenteHorarioSemana`, primer elemento de la lista) en vez de solo el
  ícono decorativo que tenía antes.
- 🟡 Pendiente: si se decide adoptar la paleta índigo en todo el portal
  docente (y potencialmente en el portal de representantes, que comparte
  `ChatMensajes.jsx`), conviene hacer un barrido completo reemplazando los
  literales `#0fa3b1`/`#0d93a0` restantes por las variables CSS, en vez de
  ir migrando archivo por archivo cada vez que se tocan por otro motivo.
  — ✅ **SUPERADO 2026-08-03**: se confirmó que el índigo era un bug, no una
  decisión de diseño (ver sección siguiente). Ya no aplica.

---

# REDISEÑO PREMIUM + MÓDULO DE PERFIL — PORTAL DOCENTE (2026-08-03)

Implementado con dos agentes en paralelo (backend/frontend) a partir de un plan
previamente validado y aprobado por el usuario. Resumen consolidado de deuda
técnica detectada; no se resolvió nada de lo listado acá, solo se anota.

## Bug de color corregido (no es deuda, es el fix)

`--docente-primary`/`--docente-primary-dark`/`--docente-bg` en `index.css`
estaban en índigo/violeta (`#5b5fef`/`#4a4dd6`/`#f6f6fb`) por error de
copiado/generación, en vez del teal de marca `#0fa3b1` usado en el resto de
la plataforma. Corregido a `#0fa3b1`/`#0c828d`/`#e8f8fa`. Se reemplazaron
también los hardcodes `#0fa3b1`/`#0d93a0` en `DocenteLogin.jsx`,
`DocenteMaterias.jsx`, `DocenteMateriaDetalle.jsx` y
`DocenteCambiarContrasena.jsx` por las variables CSS correspondientes, para
que todo el módulo lea de una sola fuente de verdad.

## Backend — módulo de perfil (`authentication/`, `academico/`)

1. **`validar_tamano_adjunto` ahora está triplicada** (antes duplicada en
   `academico/models.py` y `comunicacion/models.py`, ahora también en
   `authentication/models.py` para el campo `PerfilUsuario.foto`). Decisión
   consciente de no centralizarla en esta pasada, siguiendo el patrón ya
   aceptado en el proyecto — pero cada nuevo campo de adjunto que se agregue
   hace más urgente extraerla a un `core/validators.py` compartido.
2. **`DocenteMiPerfilView.patch` escribe por `setattr`/`save(update_fields=...)`
   en vez de pasar por un serializer de escritura dedicado** — es correcto
   funcionalmente (solo 3 campos planos, sin relaciones), pero es el único
   endpoint del portal docente que no sigue el patrón "serializer valida y
   guarda" que usa el resto de vistas de escritura del proyecto. Si el campo
   editable crece (ej. teléfono, más validaciones), conviene migrarlo a un
   `UserUpdateSerializer` explícito.
3. **`PerfilUsuario.foto` se sirve como URL relativa** (`/media/perfiles/...`),
   no absoluta — mismo comportamiento que `IncidenteDisciplinario.adjunto` y
   `MaterialEstudio.archivo` (ningún serializer del proyecto recibe `request`
   en su `context`, así que DRF nunca arma `build_absolute_uri`). Funciona
   hoy porque en el entorno real frontend/backend/media quedan detrás del
   mismo origen; en un `vite dev` local sin proxy configurado hacia el
   backend, estas URLs relativas no resuelven. Es un comportamiento
   preexistente (ya afectaba a los adjuntos de incidentes/materiales antes
   de esta tarea), no una regresión nueva — pero si algún día se quiere que
   funcione en dev sin proxy, hay que pasar `context={'request': request}`
   en las vistas y usar URLs absolutas de forma consistente en todo el
   proyecto, no solo acá.

## Frontend — rediseño + perfil (`portal-docente/`)

1. **`WidgetPerfilDocente.jsx` ahora llama a `useDocentePerfil()` internamente**
   solo para leer `foto`, en vez de recibirla como prop desde
   `DocenteDashboard.jsx` — evita tocar el resto del dashboard, pero significa
   que el widget dispara su propio `GET mi-perfil/` independiente del resto
   de la carga del dashboard (una request adicional en cada visita al
   dashboard). Si se nota impacto de performance, considerar levantar el
   estado del perfil a un contexto compartido (similar a `DocenteAuthContext`)
   en vez de que cada consumidor pida su propia copia.
2. **`WidgetMateriasTabla.jsx` no muestra pill de estado "Activa"** — se
   consideró parte de las reglas de diseño premium (pills semánticas), pero
   el shape de datos actual (`MateriaDocenteSerializer`) no expone ningún
   campo de estado más allá de que la vista ya filtra `activa=True` — no se
   inventó el dato. Si se quiere el pill, habría que agregar el campo al
   serializer del backend primero.
3. **Lint preexistente sin resolver**: `useDocentePerfil.js` (nuevo) replica
   el patrón `react-hooks/set-state-in-effect` que ya generan todos los
   demás hooks del portal docente (~107 warnings preexistentes en el
   proyecto, no introducidos por esta tarea) — mismo criterio que ya se
   documentó como pendiente en el módulo Nómina (ver arriba).

---

# PLAN DE EVALUACIÓN — MATERIAS NUMÉRICAS/LITERALES Y APORTE EREC (2026-08-03)

Sistema nuevo y opcional por materia+lapso (coexiste con `Nota`/`evaluacion_1..4`,
que sigue siendo el fallback para materias sin plan configurado). Implementado
con 3 agentes en paralelo (backend + 2 frontend) a partir de un plan validado
con el usuario. Resumen de deuda técnica y limitaciones conocidas; no se
resolvió nada de lo listado, solo se anota.

## Backend (`academico/`)

1. **Modelos nuevos**: `PlanEvaluacion` → `BloqueEvaluacion` (suma/promedio,
   o letra si la materia es literal) → `ItemEvaluacion` → `NotaItemEvaluacion`.
   `Materia` ganó `tipo_evaluacion` ('numerica'|'literal'),
   `aporta_a_todas_las_materias` (bool — el "Puntos EREC") y
   `cuenta_para_promedio` (bool). Migración `0011_bloqueevaluacion_...`.
2. ✅ **RESUELTO (2026-08-03)** — `cuenta_para_promedio` ya está conectado:
   `BoletinView` ahora incluye también las materias con `PlanEvaluacion`
   (antes desaparecían del boletín por completo, porque solo se leía el
   modelo `Nota` viejo — bug real detectado al conectar esto, no solo el
   flag pendiente) y expone `cuenta_para_promedio`/`definitiva_letra` por
   materia. `useBoletin.js::promedioGeneral` y
   `boletinPdf.js::calcularPromedio` excluyen las materias marcadas
   `cuenta_para_promedio=false`, y `Boletin.jsx`/`boletinPdf.js` muestran la
   letra en la columna "Definitiva" cuando la materia es literal.
3. **Materias literales con `aporta_a_todas_las_materias=True`** (caso raro,
   no debería ocurrir en la práctica): el modelo lo permite pero
   `calcular_plan_notas` las excluye del mecanismo de aporte a otras
   materias (solo aportan materias `tipo_evaluacion='numerica'`) — no se
   resolvió por ser un caso límite fuera de lo pedido.
4. **Desempate de moda en letras** (`_moda_letras`, `academico/services.py`):
   ante empate, gana la primera letra en orden de aparición de los ítems del
   bloque (por `orden`, luego `id`) — criterio arbitrario documentado en el
   código, no hay regla de negocio definida para este caso.
5. **`DocenteMiPerfilView`-style de validación**: el endpoint de notas
   (`POST plan-evaluacion/notas/`) valida por fila (no 403 global) que el
   `item_id` pertenezca al plan de la `materia_id`/`lapso_id` declarados —
   consistente, pero es el único endpoint bulk del portal docente con ese
   nivel de validación por fila; si se agregan más endpoints bulk similares,
   conviene extraer el patrón a un helper reutilizable en vez de
   reimplementarlo cada vez.
6. **Decimales serializados como string** (`"7.00"` en vez de `7.0`) en las
   respuestas de notas — comportamiento estándar de DRF con `DecimalField`,
   consistente con el resto del proyecto (`Nota.definitiva` ya se comporta
   igual), no es un bug nuevo, pero el frontend debe seguir parseando con
   `Number()`/`parseFloat()` en vez de asumir tipo numérico nativo del JSON.

## Frontend

1. **Admin de Materias** (`ModalMateria.jsx`): se agregaron los 3 campos
   nuevos al formulario; el checkbox "aporta a todas las materias" no tiene
   ninguna validación cruzada en el frontend (ej. no avisa si ya hay otra
   materia del mismo grado con el flag activo, lo cual podría ser confuso
   si dos materias EREC-like coexisten sin querer) — deuda menor, no
   bloqueante.
2. **`PlanEvaluacionPanel.jsx`**: la edición de un plan existente reutiliza
   el mismo builder que la creación (precargado), en vez de una UI de
   edición inline distinta — decisión consciente para no duplicar
   formularios, pero significa que cualquier cambio chico (ej. renombrar un
   bloque) abre el flujo completo de edición.
3. **Decisión explícita (2026-08-04): el roster de la tabla de notas NO
   reutiliza `useAlumnosSeccion`**, a pesar de que se pidió evaluarlo. Viene
   directo de `GET plan-evaluacion/notas/` (`alumnos[]`), calculado en el
   backend por `calcular_plan_notas` a partir de
   `Alumno.objects.filter(grado_seccion=materia.grado_seccion)` — es una
   fuente más confiable que `useAlumnosSeccion` (que deriva el roster
   reutilizando el endpoint de asistencia *del día actual*, así que un
   alumno sin asistencia registrada hoy podría faltar del roster). Se
   mantienen dos fuentes de roster distintas en el módulo docente a
   propósito: si algún día divergen de forma visible (ej. un alumno
   aparece en notas pero no en asistencia), la fuente canónica para
   "alumnos de la sección" debería ser la de `calcular_plan_notas`
   (filtra directo por `grado_seccion`, sin depender de si se pasó lista
   ese día), y valdría la pena migrar `useAlumnosSeccion` a ese mismo
   criterio en vez de asistencia.
4. **Recalculo de totales en cliente** (`calcTotalBloque` en
   `PlanEvaluacionPanel.jsx`) es solo feedback inmediato mientras se tipea;
   el total real que ve el docente tras guardar viene de un refetch a
   `GET plan-evaluacion/notas/`, que ahora sí trae el desglose por ítem
   (`notas_items`, agregado en una segunda pasada tras detectar que faltaba
   — ver commit/cambio en `academico/services.py`). Si alguna vez el cálculo
   cliente y el del backend divergen (ej. redondeo), el backend es la
   fuente de verdad.
5. ✅ **RESUELTO (2026-08-03)** — Hero-slider, slide "Evaluaciones próximas":
   se agregó `GET /api/academico/docente/proximas-evaluaciones/?limite=`
   (nuevo, `academico/views.py::DocenteProximasEvaluacionesView`) que lista
   `ItemEvaluacion` con `fecha >= hoy` de cualquier materia del docente,
   ordenados por fecha. Conectado vía `useDocenteProximasEvaluaciones.js` →
   `DocenteDashboard.jsx` → `WidgetHero.jsx`. Nota: no valida que el ítem
   pertenezca a un lapso activo (muestra evaluaciones futuras de cualquier
   lapso con fecha cargada) — límite conocido, no se consideró relevante
   para un slide informativo del dashboard.

---

# AUDITORÍA — MÓDULO PLANES DE EVALUACIÓN Y CARGA DE NOTAS (2026-08-04)

El módulo ya existía (backend + la pestaña "Plan de Evaluación" en
`DocenteMateriaDetalle.jsx`, construidos en la pasada anterior) — esta fue
una auditoría contra un checklist de seguridad/negocio, no una reconstrucción.
Se encontraron 2 gaps reales de seguridad y 2 gaps de negocio, corregidos en
esta pasada; el resto del checklist ya se cumplía.

## Gaps de seguridad corregidos (🔴 — exposición real de datos, no solo UX)

1. **`PlanEvaluacionView.get()` no validaba ownership.** Cualquier docente
   autenticado podía leer la estructura completa (bloques, ítems, valores
   máximos) del plan de evaluación de una materia ajena con solo cambiar
   `materia_id` en la URL — la restricción "solo el docente dueño" solo
   se aplicaba en POST/PATCH, no en GET. Corregido: `get()` ahora llama a
   `_verificar_permiso` igual que los métodos de escritura.
2. **`PlanEvaluacionNotasView.get()` no validaba ownership en absoluto.**
   Peor que el anterior: exponía las notas reales de los alumnos (no solo
   estructura) de cualquier materia a cualquier docente autenticado, sin
   ningún chequeo de rol ni de `Materia.docente_id`. Corregido: mismo
   criterio que el resto del módulo (secretaria+ sin restricción, o docente
   dueño de la materia).

Ambos eran el tipo exacto de problema que el pedido advertía evitar
("filtrar por esto a nivel de queryset, no solo ocultar en el frontend") —
el frontend nunca mostraba el botón/ruta para ver una materia ajena, pero
el endpoint sí la servía si se llamaba directo.

## Gaps de negocio corregidos

3. **Lapso cerrado (`activo=False`) no se validaba en el backend.**
   El frontend deshabilitaba el botón "Guardar notas" cuando `!lapsoActivo`,
   pero (a) el botón "Guardar plan de evaluación" del builder no tenía esa
   misma restricción, y (b) nada lo impedía a nivel de API — un request
   directo (o un bug de UI) podía crear/editar planes o notas en un lapso
   cerrado. Decisión tomada (documentada, no implícita): **se bloquea a
   nivel de API con 409**, tanto en `PlanEvaluacionView` (POST/PATCH) como
   en `PlanEvaluacionNotasView` (POST) — mismo código de estado que ya usa
   el 409 de "plan ya existe". El frontend ahora también deshabilita el
   botón de guardar plan (antes solo el de notas) y muestra un aviso
   ámbar explicando por qué. **Nota de alcance**: el endpoint legado
   equivalente (`NotasGradoView.post`, sistema `Nota`/`evaluacion_1..4`)
   tiene el mismo gap y NO se tocó — está fuera de lo pedido en esta
   pasada, pero es la misma clase de problema y debería recibir el mismo
   fix si se vuelve a auditar ese endpoint.
4. **`NotaItemEvaluacion` no tenía auditoría de cambios.** `Nota` (el
   modelo legado equivalente) sí tiene `HistoricalRecords`. Decisión
   tomada: agregarla, por el mismo criterio de sensibilidad ante disputas
   de calificación — migración `0012_historicalnotaitemevaluacion`
   aplicada.
5. **Guardado de notas sin manejo de error granular.** El backend siempre
   respondía `200` con `{guardadas, errores}` incluso si TODAS las filas
   fallaban (ej. `item_id` de otra materia), pero el frontend
   (`useDocentePlanEvaluacion.js::guardarNotas`) solo miraba si la
   promesa HTTP resolvía o rechazaba — nunca inspeccionaba el body, así
   que mostraba "Notas guardadas correctamente" aunque el guardado real
   hubiera fallado por completo. Corregido: el hook ahora distingue éxito
   total / parcial / total-fallido con toasts distintos, y
   `PlanEvaluacionPanel.jsx` resalta en rojo (con `title` explicando el
   motivo) las celdas puntuales que fallaron, usando `alumno_id`+`item_id`
   de la respuesta.

## Puntos del checklist ya cumplidos sin cambios (verificado, no asumido)

- **Filtrado por `Materia.docente == request.user`**: correcto en todos los
  métodos de escritura desde la implementación original; el gap era solo
  en los dos GET (ver arriba).
- **Reutiliza `calcular_plan_notas`**, no hay cálculo duplicado en frontend
  ni en otro endpoint.
- **UI respeta `tipo_evaluacion` sin mezclar formatos**: `PlanEvaluacionPanel`
  bifurca completamente entre modo numérico (inputs + `valor_maximo`) y
  literal (`select` A/B/C), nunca ambos a la vez.
- **El docente no puede cambiar el sistema de evaluación**: `tipo_evaluacion`
  solo es editable desde `ModalMateria.jsx` (admin de Materias/Horarios,
  fuera del portal docente); el portal docente detecta el sistema vigente
  leyendo el campo, no lo expone como opción.
- **No se duplicaron serializers/vistas**: `PlanEvaluacionSerializer`,
  `PlanEvaluacionInputSerializer`, `NotaItemBulkSerializer`, etc. son los
  únicos existentes, reutilizados tal cual desde la implementación
  original.
- **Mobile de la grilla de notas**: decisión explícita (no "ya se verá"):
  tabla con `overflow-x-auto` + primera columna (nombre del alumno)
  `sticky left-0`, en vez de una vista alternativa de tarjeta-por-alumno.
  Se mantiene así porque el número de ítems por bloque suele ser chico
  (2-5) y el scroll horizontal con columna fija es un patrón ya usado en
  otras tablas del proyecto (`WidgetMateriasTabla.jsx`); si algún colegio
  termina con bloques de muchos ítems, reevaluar una vista de tarjetas.

---

# AUDITORÍA FUNCIONAL — ACADÉMICO / PORTAL REPRESENTANTES / PORTAL DOCENTES (2026-08-24)

Auditoría de solo lectura (3 exploraciones paralelas), sin implementar ninguna
corrección. Ver mensaje de la conversación para el reporte completo con el plan
priorizado; aquí solo queda la deuda técnica y los bugs para seguimiento futuro.

## Módulo académico — Gestión de materias

1. 🔴 **Alto — Asignación docente↔materia rota de punta a punta.**
   `ModalMateria.jsx` no tiene campo `docente`, y aunque lo tuviera,
   `MateriaSerializer.docente_id` (`academico/serializers.py:16-18`) es
   `PrimaryKeyRelatedField(source='docente', read_only=True)` — el backend
   ignora ese campo en POST/PUT. Hoy la única forma de asignar un docente a
   una materia es el admin de Django. Bloquea operación normal del colegio
   (secretaría no puede asignar docentes sin acceso a `/admin`).
2. 🟠 Medio — Doble sistema de notas coexistiendo: `Nota` clásico y el nuevo
   `PlanEvaluacion`/`BloqueEvaluacion`/`ItemEvaluacion` conviven sin
   enforcement automático de exclusividad por materia+lapso (solo un
   comentario en `models.py:180-182` advierte no mezclarlos). Riesgo de
   datos contradictorios si alguien usa ambos para la misma materia.
3. 🟡 Bajo — `grado_seccion` en `Materia` es un string libre acoplado
   implícitamente a `ConfiguracionGrado.grado_seccion` (app `secretaria`),
   sin FK real ni validación de integridad referencial entre apps.
4. 🟡 Bajo — `octopus-api/urls.py` (raíz) es código muerto: no es el
   `ROOT_URLCONF` real (`config/urls.py` lo es) y puede confundir a quien
   audite rutas por primera vez.

## Portal de representantes

5. 🟠 **Medio — Bug de paginación silencioso en historial de pagos.**
   `PortalHistorialPagosView.get` (`portal/views.py:433-440`) responde con
   la clave `total_pages`, pero `PortalHistorialPagos.jsx:83-88` solo lee
   `data.count`/`data.total_paginas` — ninguna existe en la respuesta real,
   así que `totalPaginas` queda fijo en `1` y los controles
   Anterior/Siguiente nunca se muestran aunque haya más de una página de
   pagos. No lanza error, solo oculta silenciosamente la paginación.
6. 🟡 Bajo — `portal_token` (JWT de acceso) sigue en `localStorage`,
   expuesto a XSS — ya reconocido explícitamente como deuda en el propio
   comentario de `portalClient.js:8-15` (mitigado solo por CSP en servidor).
7. 🟡 Bajo — `portal.service.js` mezcla las llamadas del flujo financiero
   (mensualidades) con las de cantina (`RecargarTarjetaModal`,
   `SaldoTarjetaCard`, etc.) en un mismo archivo — "god file" de API calls
   del portal, cohesivo pero creciendo sin separación por dominio.
8. 🟢 Info — No hay un listado dedicado de "mis comprobantes" en el portal
   (el estado Pendiente/Aprobado/Rechazado solo se ve indirecto vía
   `estatus` en el historial de pagos); parece decisión de diseño (la
   revisión Aprobar/Rechazar vive en el panel admin), pero vale confirmar
   con el negocio si el representante debería ver ese detalle directamente.

## Portal de docentes

9. 🟡 Bajo — No hay endpoint dedicado "alumnos de mi sección/materia": el
   frontend (`academico.service.js:91-96`) reutiliza `AsistenciaView` como
   roster de alumnos, acoplamiento implícito y frágil ante cambios en esa
   vista.
10. 🟢 Info — `portal-docente/context/` existe en el frontend pero está
    vacía — vestigio de un diseño de auth separada que se descartó (el
    login real es el unificado `/login` con `ProtectedRoute` +
    `allowedRoles`, confirmado también por el comentario en
    `academico/urls_portal_docente.py:5-7`). Limpiar la carpeta evitaría
    confusión futura sobre si existe o no un login propio del portal
    docente.
11. 🟢 Info — El portal docente no está aislado como microfrontend: importa
    directamente componentes compartidos genéricos (`../../components/notas/TablaNotas`,
    `../../components/asistencia/FilaAlumno`, `../../portal/components/SkeletonCard`).
    Es una decisión de reuso razonable, no un bug, pero documentarlo evita
    que alguien intente separarlo sin darse cuenta del acoplamiento.

## Conclusión de completitud (referencia rápida)

- **Módulo académico (materias)**: CRUD de materias funcional end-to-end
  (backend + `Horarios.jsx`/`ModalMateria.jsx`), pero **sin asignación de
  docente vía UI/API** — gap crítico de Fase 2. Notas, asistencia, horarios
  (con generador automático) y boletín PDF ya existen y están conectados.
- **Portal de representantes**: ~95% funcional end-to-end; único hallazgo
  real es el bug de paginación del historial (#5), de bajo esfuerzo para
  corregir.
- **Portal de docentes**: ~85-90% completo — no es un login a dashboard
  vacío; notas, asistencia, plan de evaluación, mensajería con
  representantes, incidentes y perfil están conectados a endpoints reales
  con permisos por rol/asignación.

---

# DIAGNÓSTICO — CONTROL DE ESTUDIO: NOTAS, BOLETINES, ASISTENCIA, HORARIOS (2026-08-24)

Auditoría de solo lectura del flujo completo de notas, boletines PDF,
asistencia y horarios (backend Django + frontend React), a pedido del
usuario, previa a mejoras de UX. No se modificó código. Nota: al momento de
esta auditoría había cambios sin commitear en `academico/serializers.py`,
`views.py`, `tests.py` y `ModalMateria.jsx`/`useHorarios.js` (+140/-10
líneas) que parecen estar resolviendo, en curso, el gap "sin asignación de
docente vía UI/API" ya anotado en la sección anterior — no se tocaron ni se
asumió que ya estén terminados.

## Hallazgos por área

| Sev. | Área | Archivo:línea | Descripción | Impacto |
|---|---|---|---|---|
| 🔴 Alto | Horarios | `views.py:1089-1182` (`GenerarHorarioView.post`) vs `ModalGenerador.jsx:14,58,208` | El generador automático de horarios **ignora silenciosamente** `clases_bloqueadas` y `recesos` (múltiples) que el frontend sí envía y le promete al usuario en el propio modal ("el generador las respetará y no las moverá"). Solo lee `recreo_hora`/`recreo_duracion_min` singulares. Si `reemplazar_existente=True`, borra **todas** las clases del grado (`views.py:1155-1158`), incluidas las que la UI dijo que "no se moverían". | El docente arma bloques que no quiere que el generador toque, ejecuta "generar", y esas clases se borran igual — pérdida de trabajo manual con una promesa de UI incumplida. Es el hallazgo más grave porque es silencioso: no hay error, el sistema simplemente no hace lo que dijo que haría. |
| 🔴 Alto | Horarios | `views.py:679-736` (creación/edición manual) + `models.py:360-366` | No existe validación de choque de horario **docente** ni **aula** en creación/edición manual, ni server-side ni completa en frontend. `useHorarios.js:80-87` solo detecta choque de mismo día+hora exacta **dentro del mismo grado** — no compara rangos parciales, no consulta otros grados, no valida aula. El generador automático (`_rangos_se_solapan`, `views.py:910-918`) sí valida solape de docente entre grados, pero solo ahí, no en la edición manual. | Un docente puede quedar asignado a dos secciones distintas en el mismo bloque horario si se edita manualmente, sin ningún aviso — inconsistencia grave para la operación real del colegio. |
| 🟠 Medio | Notas | `views.py:391-466` (`NotasGradoView.post`) vs `views.py:2098-2102`/`1918-1924` (Plan de Evaluación) | El sistema **clásico** de notas no valida `lapso.activo` server-side — el bloqueo de "lapso cerrado" es únicamente `disabled` en el frontend (`Notas.jsx:177`, `TablaNotas.jsx:89`), evadible con una llamada directa a la API. El sistema de **Plan de Evaluación** sí lo valida en el backend. Inconsistencia entre los dos sistemas de notas que conviven. | Un docente (o cualquier llamada directa a la API) puede modificar notas de un lapso ya cerrado sin que el backend lo impida, en el flujo "clásico" únicamente. |
| 🟠 Medio | Notas | `models.py:180-182` (comentario) vs modelo/serializer | El comentario en el modelo dice que el sistema clásico (`Nota.evaluacion_1..4`) y el Plan de Evaluación **nunca deben coexistir** para la misma materia+lapso, pero nada a nivel de modelo/serializer lo fuerza. | Riesgo de que una materia termine con datos en ambos sistemas simultáneamente (ej. por error de configuración), generando boletines o reportes inconsistentes sin que nada lo detecte. |
| 🟡 Bajo | Notas | Sin ubicación específica (ausencia) | No hay validación de "materia sin docente asignado" al cargar notas — ni frontend ni backend. Se puede cargar notas para una materia que no tiene docente. | Bajo impacto práctico hoy (probablemente el flujo de asignación de docente, en desarrollo según los cambios sin commitear, mitigue esto pronto), pero vale revisar una vez cerrado ese gap. |
| 🟡 Bajo | Boletines | `views.py:742-867` (`BoletinView.get`) | El boletín se genera correctamente desde un único endpoint agregado (sin riesgo de desincronización entre llamadas), pero no valida si el lapso ya cerró ni lo indica en el PDF — se puede generar un boletín "en vivo" con notas que aún pueden cambiar, sin ninguna marca de "provisional". | Confusión potencial si un representante o docente genera/imprime un boletín antes del cierre real del lapso y las notas cambian después. |
| 🟡 Bajo | Asistencia | `Asistencia.jsx:1-4,24` (react-datepicker) vs `ResumenAsistenciaView` (`views.py:591-642`) | El filtro con `react-datepicker` en la pantalla de carga solo permite un **día puntual**, no rango — coherente con que la carga es por día, pero el resumen (lectura) sí opera por mes. No es un bug, pero es una limitación de UX si el usuario quiere revisar/corregir varios días seguidos sin navegar uno por uno. | Fricción menor de UX, no de datos. |
| 🟢 Info | Horarios | `models.py:345-349` (`HorarioClase.materia`, CASCADE) vs `views.py:268-280` (`MateriaDetailView.delete`, soft-delete) | La vista de la API hace soft-delete de materias, pero el modelo sigue con `on_delete=CASCADE` real. Borrar una `Materia` desde el admin de Django (no la vista) elimina en cascada notas e historial de horario — mismo patrón de riesgo ya documentado para otros modelos en este archivo (representante→alumno, `on_delete` inconsistente en cobranza). | Pérdida de datos solo si alguien usa el admin de Django directamente en vez del endpoint; bajo riesgo de ocurrencia pero alto impacto si pasa. |
| 🟢 Info | Transversal | `RendimientoAlumnoView`, `RendimientoSeccionView`, `AlertasRendimientoView` (`urls.py:63-65`) | Endpoints backend sin consumidor evidente en `academico.service.js` — parecen pensados para un módulo de "seguimiento gráfico" no implementado aún, o abandonado. | Código muerto o funcionalidad pendiente de conectar; confirmar con el negocio cuál es el caso. |
| 🟢 Info | Transversal | `Boletin.jsx` (comparado con `TablaNotas`/`GrillaHorario`/`SkeletonFila`) | No tiene skeleton loader propio, a diferencia del resto del módulo académico que sí lo adoptó como patrón. | Inconsistencia de UX menor, fácil de corregir siguiendo el patrón ya establecido (`SkeletonFila.jsx`). |

## Fortalezas confirmadas (no requieren acción)

- Carga de **notas** y **asistencia** ya es bulk por grado/sección en un solo submit (no hay fricción de "un alumno a la vez"): `NotasGradoView.post`, `PlanEvaluacionNotasView.post`, `AsistenciaView.post`.
- Validación de rango de nota (0-20) presente en ambos lados (frontend y backend).
- Todas las llamadas Axios revisadas en los hooks del módulo (`useNotas`, `useAsistencia`, `useHorarios`, `useDocentes`, `useBoletin`) usan try/catch + `react-toastify` correctamente.
- Auditoría de cambios de notas vía `HistoricalRecords` (`Nota`, `NotaItemEvaluacion`), expuesta a director/sistemas.
- Scoping por sección del docente en asistencia validado server-side con tests dedicados.

## Propuesta priorizada (sin implementar — a la espera de tu aprobación)

**Rápidas (bajo esfuerzo, alto valor):**
1. Backend: agregar validación de `lapso.activo` en `NotasGradoView.post`, igual que ya existe en Plan de Evaluación — cierra el gap de seguridad más simple de los dos sistemas de notas.
2. Skeleton loader en `Boletin.jsx` siguiendo el patrón de `SkeletonFila.jsx`.
3. Indicar en el PDF del boletín si el lapso sigue abierto ("Boletín provisional — lapso en curso") cuando `lapso.activo` sea `True`.

**Estructurales (requieren más diseño/pruebas):**
4. Corregir el generador de horarios para que realmente respete `clases_bloqueadas` y `recesos` (múltiples), o si se decide simplificar el alcance, quitar esa promesa de la UI del modal para que no mienta sobre el comportamiento real — cualquiera de las dos opciones es aceptable, pero el estado actual (promesa + comportamiento distinto) no lo es.
5. Agregar validación de choque de horario docente/aula en creación y edición **manual** (no solo en el generador automático), tanto en backend (fuente de verdad) como en frontend (feedback inmediato).
6. Definir y aplicar una constraint real (a nivel de modelo o validación fuerte en el serializer) que impida que una materia+lapso tenga datos en el sistema clásico y en Plan de Evaluación simultáneamente.

Sugiero empezar por los ítems 1 y 4 primero: el primero es una línea de validación de bajo riesgo, y el 4 es el hallazgo más grave (una promesa de UI que el backend no cumple, con pérdida de datos real).

---

# AUDITORÍA COMERCIAL — FUNCIONES VENDIDAS VS. ESTADO REAL (2026-08-27)

Auditoría de solo lectura (6 exploraciones en paralelo) comparando la lista de
funciones y beneficios usada para vender los planes Básico/Intermedio/Premium
contra el código real de `octopus-api` y `octopus-frontend`, más conteo de
clics de los flujos más frecuentes. No se modificó código de producto.

## Hallazgos por área

| Sev. | Área | Archivo:línea | Descripción | Impacto |
|---|---|---|---|---|
| 🔴 Alto | Cobranza | `cobranza/models.py:509` (`CierreCaja`), sin view/URL | "Cierre de caja diario con control de lotes" (función vendida) no existe como flujo operativo: el modelo `CierreCaja` no tiene ningún endpoint que lo cree. El componente frontend `CierreCajaTab.jsx` es solo un reporte de lectura (`auditoria-diaria/`), no permite declarar monto contado ni cerrar el día. | Se vende una función de arqueo/control diario que hoy es inalcanzable desde el producto — riesgo directo si un cliente la pide en demo. |
| 🔴 Alto | Nómina/RRHH | `nomina/models.py` (motor legal correcto, sin admin/viewset) vs `constants/avec.js` + `ReciboModal.jsx` (UI real) | El cálculo automático de SSO 4%/LPH 1%/cesta ticket/bonos USD **sí existe** pero en un módulo backend sin ningún endpoint de creación (`nomina/admin.py` vacío, sin viewset). La UI que el usuario realmente usa hace el mismo cálculo duplicado **en JavaScript** (`avec.js:65-68`) y genera el PDF client-side sin guardar nada en el servidor: no hay "nómina del período" como entidad, no hay historial de recibos, la tasa BCV y el monto de cesta ticket se tipean a mano en cada recibo en vez de traerse de `cobranza.TasaCambio`. Además `rrhh.Empleado` y `nomina.Empleado` son dos fichas de personal distintas, vinculadas solo manualmente. | No hay "generar nómina del mes" en lote; se repite el proceso manual empleado por empleado, sin registro server-side ni recalculo automático real (el signal que sí lo hace en `nomina/models.py:106-122` es código muerto porque nunca se crea un `RegistroNomina`). Alto riesgo de error humano y de tasa desactualizada. |
| 🔴 Alto | Recordatorios de cobranza | `portal/tasks.py` (activa) vs `notificaciones/tasks.py`/`services.py` (completa pero no conectada) | Hay **dos implementaciones paralelas** del flujo día 0/5/10/15. La que realmente corre (`portal/tasks.py`, disparada por signal + Celery Beat) manda texto plano, no usa las plantillas HTML ya creadas y **no registra nada en `NotificacionLog`**. La otra (`notificaciones/tasks.py::task_notificar_mora`) sí usa plantillas HTML, sí loguea, y ya tiene **WhatsApp real implementado** (Twilio + Meta Business API, no placeholder) — pero nada la llama (0 referencias fuera de su propia definición). | El director/staff no ve en el panel ningún recordatorio de cobranza enviado (la pantalla de trazabilidad de `Configuracion.jsx` queda ciega para este flujo). Y el WhatsApp que se vende como "ya preparado para conectar" en realidad ya está terminado y funcional, solo desconectado — cambiar de tasks module sería la vía más rápida a producción, no reescribir desde cero. |
| 🟠 Medio | Cobranza | `cobranza/models.py:22-41` (`TransferenciaInterna`) | "Transferencias internas entre cuentas del colegio" (función vendida) es un modelo sin ningún view/endpoint — huérfano. | Función vendida inexistente en la práctica. |
| 🟠 Medio | Cobranza | `pages/Morosos.jsx:10` (`COL_HEADERS`) vs `cobranza/mora.py:150-153` | "Reporte de morosos con días de atraso" solo calcula meses vencidos, no días; la tabla del frontend no tiene columna de días de atraso. | El usuario debe inferir manualmente la gravedad de la mora en vez de verla directamente, contrario a lo prometido. |
| 🟠 Medio | Portal representantes | `PortalDashboard.jsx`, `PortalHistorialPagos.jsx`, `PortalRendimiento.jsx`, `PortalMensajes.jsx`, `PortalCantina.jsx` | El selector de hijo (para representantes con varios hijos) es un `useState` local independiente en cada una de las 5 páginas, siempre reinicializado en `alumnos[0]`, sin contexto compartido ni persistencia en URL/localStorage. | Con 2+ hijos, ver la deuda del hijo B, luego sus notas y luego su cantina obliga a re-seleccionar el mismo hijo en cada sección visitada — fricción de clics directamente evitable. |
| 🟡 Bajo | Asistencia | `useAsistencia.js`/`FilaAlumno.jsx` (ausencia) | No existe acción masiva "marcar todos presentes" ni atajos de teclado por fila; para una sección de 30 alumnos son 30 clics mínimo aunque la mayoría esté presente. | Fricción de clics alta en el flujo diario más repetido del módulo académico. |
| 🟡 Bajo | Notas | `TablaNotas.jsx:3-4` vs `PlanEvaluacionPanel.jsx` (portal-docente) | Dos sistemas de notas paralelos y desconectados: el flujo admin/secretaría (`Notas.jsx`) usa 4 evaluaciones fijas hardcodeadas; el modelo configurable de ítems/bloques (`PlanEvaluacion`) prometido en la venta solo tiene UI en el portal-docente. | Riesgo de inconsistencia de datos entre ambos sistemas para la misma materia/lapso; ya señalado también en la auditoría del 2026-08-24 de este archivo. |
| 🟡 Bajo | Auditoría del sistema | `Auditoria.jsx:338-346` → `cobranza/views.py:811-855` (`ExportarAuditoriaExcelView`) | El botón "Exportar Excel" de la pantalla de Auditoría exporta **pagos (`Pago`)**, no el log de acciones administrativas (`LogAuditoria`). La bitácora real sí existe, tiene filtro de fecha y búsqueda en frontend, pero no tiene filtro por módulo en backend, está capada a 200 registros sin paginación real, y el login vía JWT no se audita (inconsistencia ya anotada en `NOTAS_TECNICAS.md:615-617`). | "Exportación de reportes de auditoría a Excel" (función vendida) no exporta lo que dice exportar. |
| 🟡 Bajo | Cantina | `CantinaPOS.jsx` (ausencia) | No hay botón de "abrir caja" al inicio del turno — el cajero puede vender sin haber declarado apertura, dificultando el arqueo. Confirmación de "saldo negativo" y "confirmar identidad" son dos checkboxes secuenciales que podrían fusionarse cuando aplican juntos. | Fricción de clics menor; riesgo de arqueo impreciso. |
| 🟢 Info | Cobranza | `ClasificacionPagoBatchCreateView` / `ClasificacionBatchModal.jsx` | Acción masiva de clasificación de pagos ya implementada — buen ejemplo a replicar en asistencia y nómina. | Ninguno, es una fortaleza. |
| 🟢 Info | Cantina | `ScannerProducto.jsx` | Escaneo por código de barras ya implementado en el POS. | Ninguno, es una fortaleza. |
| 🟢 Info | Multisede | `multisede/` (modelos, views, `SedeSwitcher.jsx`) | No es un placeholder vacío: tiene modelos, endpoints y componentes reales en desarrollo activo, más adelantado de lo esperado para Fase 3. | Ninguno, contexto para priorización. |
| 🟢 Info | Menú principal | `Sidebar.jsx` | 21 ítems en 6 secciones agrupadas por dominio (Principal, Finanzas, Académico, Comunicación, Multi-Sede, Sistema), filtradas por rol — no está sobrecargado ni plano. | Ninguno, no requiere reorganización. |

## Propuesta priorizada (sin implementar — a la espera de tu aprobación)

**Rápidas (bajo esfuerzo, alto valor):**
1. ✅ **Resuelto (2026-08-27).** `portal/tasks.py` ya no duplica el envío: `enviar_notificacion_dia_0/5/10/15` delegan en `notificaciones.tasks.task_notificar_mora` (plantillas HTML, log en `NotificacionLog` y WhatsApp Twilio/Meta ya funcionando). Además, los días de cada hito (antes fijos en 5/10/15) ahora son configurables desde `ConfiguracionNotificaciones` (campos `dias_recordatorio_1/2`, `dias_alerta_director`), expuestos en el panel de Configuración de Notificaciones — cambiarlos no requiere deploy. Nota de comportamiento: la alerta de día 15 ahora la recibe solo el director (antes también se le mandaba un email al representante desde `portal/tasks.py`); si el negocio prefiere que el representante también reciba ese último aviso, hay que ajustarlo en `notificaciones/services.py::notificar_mora`.
2. Compartir el `alumnoActivo` del portal de representantes vía Context/URL param entre las 5 páginas — elimina la re-selección repetida.
3. Agregar columna de "días de atraso" en `Morosos.jsx` (el dato ya se puede derivar de `mora.py`).
4. Botón "Marcar todos presentes" + excepciones en `Asistencia.jsx`, siguiendo el patrón ya validado de `ClasificacionBatchModal`.
5. Corregir `ExportarAuditoriaExcelView` para que exporte `LogAuditoria`, no `Pago` (o renombrar el botón si el negocio prefiere mantenerlo como está).

**Estructurales (requieren más diseño/decisión de negocio):**
6. Decidir el futuro de `CierreCaja`: implementar el flujo real de arqueo (declarar monto contado, validación de director, bloqueo de ediciones) o renombrar `CierreCajaTab.jsx` para dejar de prometer algo que no hace.
7. Unificar `rrhh.Empleado` y `nomina.Empleado`, y conectar el motor de cálculo legal (`nomina/models.py`) a un flujo real de "generar nómina del mes en lote" con persistencia server-side, reemplazando el cálculo duplicado en `avec.js`.
8. Dar de alta el endpoint faltante para `TransferenciaInterna`, o quitar esa función de la lista comercial si no se va a construir.
9. Definir si el sistema de Notas "clásico" y el de Plan de Evaluación conviven a propósito o si uno debe reemplazar al otro (mismo hallazgo que el diagnóstico del 2026-08-24 de este archivo, ítem 6).

Los ítems 1 y 3 son los de mejor relación esfuerzo/impacto: el primero activa una función (WhatsApp) que ya está construida y pagada en horas de desarrollo, y el segundo es un cambio de una columna con datos que ya existen en el backend.

## MÓDULO DOCENTE (2026-08-28) — solo anotado, no implementado

Deuda detectada al construir `academico.Docente` (perfil de docente separado de
`Materia.docente`, que sigue apuntando a `AUTH_USER_MODEL`):

1. **Sin ViewSet/router en `academico`** — Materia y ahora Docente se sirven con
   `APIView` + `path()` explícitos en `urls.py`, no con `ModelViewSet` + router
   DRF. Es consistente con el resto de la app, pero significa que cualquier
   endpoint nuevo repite a mano el boilerplate de permisos/paginación/filtros
   que un router+viewset resolvería una sola vez. Cambiarlo ahora sería un
   refactor grande fuera de alcance de esta tarea.
2. **Sin filtro de sede real en `MateriasView`/`DocentesView`** — el modelo
   `Materia` ya tiene FK a `multisede.Sede` desde antes, y `Docente` la agrega
   también (D4 del pedido), pero ninguna de las dos vistas de listado filtra
   automáticamente por la sede del usuario autenticado — solo aceptan
   `?sede=<id>` opcional. Si multi-sede pasa a ser estricto, falta ese
   scoping automático en ambos endpoints.
3. **`useDocentes()` vs `useDocentesAdmin()`** — quedaron dos hooks distintos:
   uno liviano de solo-lectura para pickers (`useDocentes`, usado por
   `ModalMateria`) y otro con el CRUD completo (`useDocentesAdmin`, usado por
   `Docentes.jsx`). Es deliberado (evita que el picker cargue lógica de
   guardado que no usa), pero ambos golpean el mismo endpoint
   `academico/docentes/` — si se necesita cachear la lista en el futuro,
   conviene unificarlos con algo tipo React Query en vez de duplicar el
   fetch.
4bis. **Los 6 `Docente` creados por el backfill apuntan a usuarios con
   `is_active=False`** — es decir, esas cuentas ya estaban desactivadas/
   "eliminadas" en el sistema (ver `authentication/views.py:269`, el borrado
   de usuario es lógico vía `is_active=False`). `DocentesView.get()` ahora
   filtra `user__is_active=True` (fix del 2026-08-28, ver commit de API),
   así que el listado de Docentes y el selector en Materias van a aparecer
   **vacíos** hasta que existan usuarios con rol 'docente' realmente activos.
   Esto es correcto — antes del fix, se podían asignar materias a cuentas ya
   dadas de baja — pero puede sorprender si no se sabe la causa.
4. **Backfill (`sincronizar_docentes`) dejó 4 de 6 docentes sin `empleado`
   enlazado** — el emparejamiento por email o cédula/username no encontró
   coincidencia clara para `mmolina`, `beatrizleal`, `nelidaguanipa` y
   `anarelis16`. Requiere revisión manual desde el admin de Django
   (`/admin/academico/docente/`) para enlazar el `rrhh.Empleado` correcto de
   cada uno, o corregir los correos/usernames para que coincidan.

---

## ESTÁNDAR RESPONSIVE — dónde vive la norma

La deuda de responsive dejó de anotarse como hallazgo suelto: la norma
permanente está en `CLAUDE.md`, sección **ESTÁNDAR DE DISEÑO RESPONSIVE**
(breakpoints, tamaños de referencia, componentes obligatorios `ui/Modal.jsx` y
`ui/TablaScroll.jsx`, excepciones declaradas y criterio de aceptación).

## AUDITORÍA RESPONSIVE 2026-08-28 — resultado

Barrido completo del panel admin, académico, comunicación, sitio/cantina y
login en los 4 tamaños de referencia (360×640, 768×1024, 1366×768, 1920×1080).
Detalle pantalla por pantalla en el informe de la sesión (tabla del PASO 3).
Resumen de lo que quedó frágil o sin verificar:

- **Cantina (`CantinaLayout.jsx`)** — layout desktop-first documentado en el
  propio código (comentario explícito: "se opera desde una PC/tablet fija en
  la cantina"). A 360px el sidebar fijo de 240px deja ~120px de contenido:
  el botón "Nuevo producto" en Inventario queda visualmente cortado (su borde
  derecho cae 26px fuera del viewport), aunque se verificó que sigue siendo
  100% clickable en la porción visible. Cumple la excepción declarada en
  CLAUDE.md ("en 360px basta con que nada quede inalcanzable"), pero es un
  layout frágil: si se agrega contenido con textos más largos a esa franja
  de 120px, sí podría volverse inalcanzable. No se tocó — es una decisión de
  diseño explícita, no un bug.
- **Reportes** (7 pestañas, no 4 como decía el pedido original: Cierre de
  Caja, Conciliación, Clasificación de Pagos, Corrección de Pagos, Histórico
  Mensual, Business Intelligence, Puntualidad) — las 7 se verificaron a
  360×640. A 768/1366/1920 solo se re-verificó la pestaña Business
  Intelligence (mayor riesgo por gráficos). Las otras 6 pestañas en esos 3
  tamaños quedan sin re-confirmar (aunque comparten el mismo contenedor y
  patrones que BI, por lo que el riesgo real es bajo).
- **Portal de representantes (`/portal/*`)** — **NO VERIFICADO en ningún
  tamaño**. No había credenciales de prueba; se generaron 28 cuentas nuevas
  vía `python manage.py crear_usuarios_portal` (representante existente,
  usuario = cédula, password inicial = cédula), pero el login devolvió
  `400 Bad Request — "Credenciales incorrectas o acceso no habilitado."` pese
  a que `check_password` confirma la contraseña correcta desde el shell de
  Django. No se investigó la causa (podría ser el flag `debe_cambiar_password`,
  una validación adicional de rol en el serializer de `portal/views.py`, o
  algo del lado de `esta_activo`) — la auditoría se cortó antes de resolverlo
  a pedido del usuario. **Quedan 28 cuentas de prueba en la base de datos
  local** (`RepresentanteUser` con contraseña = cédula del representante);
  conviene revisar si conviene desactivarlas o dejarlas para depurar el login
  fallido más adelante.
- **Cobranza** (paso 2 — registrar pago) y **Cantina · Tarjetas/Reportes a
  360px** no se verificaron por falta de datos de prueba / tiempo — quedan
  como NO VERIFICADOS explícitos en el informe, no como "OK" supuesto.
- Un error 401 aislado apareció en consola en Cantina · Tarjetas a 1920px
  (no relacionado a layout, probablemente una llamada de fondo con token
  vencido); no se investigó por estar fuera del alcance de esta auditoría.
Aquí solo se anotan incumplimientos concretos pendientes de corregir.

---

# MIGRACIÓN VISUAL A PRIMITIVAS COMPARTIDAS (Card/PageHeader/Tabla) — bloques 1-3

Progreso de la migración de pantallas del panel administrativo a las
primitivas `src/components/ui/{Card,PageHeader,Tabla,TablaScroll,Modal}.jsx`.
Verificación estática únicamente (build + lint + grep) por indicación
expresa del usuario — sin auditoría visual en navegador.

## Hallazgo previo: primitivas sin commit

`Card.jsx`, `PageHeader.jsx` y `Tabla.jsx` llevaban commiteadas las pantallas
que ya las usaban (Dashboard, ListaAlumnos, Morosos, Cobranza) pero las
primitivas mismas nunca se habían commiteado — quedaban sueltas en el
working tree. Si alguien hubiera hecho `git stash`/clonado limpio, esas
pantallas ya "migradas" habrían roto el build por import faltante. Corregido
commiteando las 3 primitivas en un commit separado antes de seguir.

## Bloque 2 (completo): Comprobantes.jsx, Pagos.jsx

- **Comprobantes.jsx**: encabezado → PageHeader, panel de filtros y panel de
  resultados → Card. La tabla de escritorio (`hidden sm:block`) y la vista de
  tarjetas en móvil (`sm:hidden`) se dejaron con su markup propio — Tabla.jsx
  solo sabe renderizar un `<table>` único, no un modo "tarjeta" alterno; forzar
  la vista móvil a Tabla habría perdido ese layout responsive a propósito.
- **Pagos.jsx**: encabezado → PageHeader, las 3 tarjetas de acción
  (Incentivo/Nómina/Cestaticket) → Card. Las tablas de los 3 modales
  (sticky `thead`, tabs por estamento, estados vacíos con `colSpan`) quedan
  sin tocar — decisión explícita del usuario tras consulta, por no calzar
  con la API de columnas de Tabla.

## Bloque 3 (completo): Conciliador.jsx, Reportes.jsx + sus 7 pestañas

- **Conciliador.jsx**: encabezado → PageHeader, selector de banco → Card,
  tabla de transacciones → Card+Tabla. La zona de arrastre de archivos
  (`DropZone`) queda sin tocar: su borde punteado cambia de color según el
  estado de "arrastrando", un estado de interacción que Card no representa
  sin perder ese feedback visual.
- **Reportes.jsx** (shell): solo el encabezado → PageHeader.
- **CierreCajaTab.jsx**: sin tabla raíz — las 3 tarjetas de resumen
  (Total USD, Distribución por Método, Total de Pagos) → Card.
- **HistoricoMensualTab.jsx**: tabla → Card+Tabla. La fila de totales del mes
  (antes `<tfoot>`) pasó a ser la última fila del `tbody` dentro de Tabla,
  porque la primitiva no soporta `tfoot` — mismo criterio aplicado después en
  ClasificacionPagosTab (desglose por mes).
- **PuntualidadTab.jsx**: sin tabla raíz — las 3 tarjetas de métrica, la
  tarjeta de distribución total y el estado vacío → Card.
- **CorreccionPagosTab.jsx**: tabla de pagos → Card+Tabla. Los 3 modales
  (Corregir, Anular, Cargar Retroactivo) quedan sin tocar.
- **BusinessIntelligenceTab.jsx**: los 3 paneles (proyección de ingresos,
  morosidad por grado, comparativa de períodos) → Card `padding="none"`,
  conservando su encabezado propio (icono + selector de año inline, que no
  calza en el slot `titulo` de Card). La tabla comparativa interna → Tabla.
- **ConciliacionTab.jsx**: solo la barra de progreso y el estado vacío → Card.
  La lista de representantes (acordeón expandible con checklist de
  conciliación) y el historial de lotes (acordeón similar) quedan sin tocar
  a propósito — son listados de tarjetas expandibles con checkboxes
  anidados, no tablas; forzarlos a Tabla habría significado reescribir su
  estructura de interacción, no solo su presentación.
- **ClasificacionPagosTab.jsx**: filtro de concepto/banco+exportación → Card;
  desglose de dinero por mes → Card+Tabla. La tabla principal (agrupada por
  representante con filas `Fragment`, checkbox de selección múltiple y fila
  de encabezado de grupo con `colSpan=8`) mantiene su markup de tabla propio
  dentro de un `Card padding="none"` — esa estructura de grupo
  expandible/seleccionable no tiene equivalente en la API de columnas de
  Tabla sin reescribir la lógica de agrupación.

## Deuda técnica preexistente encontrada (no introducida por esta migración)

- **`react-hooks/set-state-in-effect`**: casi todos los archivos tocados en
  bloques 2 y 3 (Comprobantes, Pagos, CierreCajaTab, HistoricoMensualTab,
  PuntualidadTab, CorreccionPagosTab, BusinessIntelligenceTab,
  ConciliacionTab, ClasificacionPagosTab) disparan este error de ESLint en
  sus `useEffect` de carga inicial (`useEffect(() => { fetchX(...) }, [...])`
  que llama una función que hace `setState`). Confirmado con `git stash` que
  el error ya existía antes de esta migración en cada caso — no se corrigió
  por estar fuera de alcance (cambiar la forma en que se dispara el fetch es
  lógica, no presentación). Patrón generalizado, candidato a una pasada
  dedicada futura (ver patrón ya resuelto antes en Cobranza vía
  `SmartDateInput`, referenciado más arriba en este archivo).
- **Colores hex literales fuera de `var(--*)`**: siguen presentes en
  Comprobantes.jsx (mapas de color por método de pago/estatus/clasificación),
  Pagos.jsx (colores por tipo de módulo: azul Incentivo, púrpura Nómina,
  verde Cestaticket) y varios `components/reportes/*.jsx` (colores
  semánticos de estado). Todos preexistentes, no tocados — el alcance de
  esta migración es solo estructura de layout (Card/PageHeader/Tabla), no
  tokens de color; cambiarlos sin revisar cada caso podría alterar
  significado semántico (ej. rojo = atrasado) por accidente.

## Verificación estática final (bloques 1-3)

- `npx vite build`: verde en cada commit.
- `npx eslint <archivos tocados>`: limpio salvo los `set-state-in-effect`
  preexistentes documentados arriba (confirmados con `git stash` en varios
  casos representativos).
- `grep -rn "#[0-9a-fA-F]\{6\}" src/pages --include=*.jsx`: coincidencias solo
  en colores semánticos preexistentes (ver arriba) y en pantallas aún no
  migradas (Asistencia, Auditoria, Boletin, CobranzaDashboard — bloques
  futuros).
- `grep -rn "grid-cols-[2-9]" src/pages --include=*.jsx | grep -v "sm:grid-cols\|md:grid-cols\|lg:grid-cols"`:
  sin resultados.
- `grep -rn "\bvh\b" src/pages --include=*.jsx`: sin resultados.

## Pendiente para bloque 4 en adelante

bloque 4: Inscripciones.jsx, Representantes.jsx (Grados.jsx ya migrado).
bloque 5: Notas.jsx, Boletin.jsx, Asistencia.jsx, Horarios.jsx, Materias.jsx,
Docentes.jsx.
bloque 6: Sistemas.jsx, Configuracion.jsx, Auditoria.jsx, Nomina.jsx,
Recibos.jsx (este último: si la migración afectaría la maquetación de
impresión/PDF, debe dejarse sin migrar y reportarse).
bloque 7: Comunicacion.jsx, Incidentes.jsx, Rendimiento.jsx.

## Bloque 4 (completo): Inscripciones.jsx, Representantes.jsx

- **Representantes.jsx**: se agregó PageHeader (no tenía encabezado propio
  antes), y la tabla pasó de `TablaScroll` + `<table>` manual a Card+Tabla.
  `TablaRepresentantes.jsx` y su skeleton dejaron de envolverse en su propio
  `<tbody>` para poder usarse como children de Tabla (mismo ajuste que
  `MorososRow`/`MorososSkeleton` en bloque 1). La ficha lateral
  (`RepresentanteFicha.jsx`, panel `position: sticky` con `maxHeight`
  calculado) queda sin tocar — Card no expone un prop `style` para ese
  posicionamiento/alto especial.
- **Inscripciones.jsx** (shell): el encabezado centrado ("Admisión Octopus")
  pasó a PageHeader estándar (alineado a la izquierda) — decisión confirmada
  explícitamente con el usuario, ya que era una desviación visual intencional
  del resto de páginas.
- **PasoRepresentante.jsx**: los 2 paneles con borde (formulario de
  representante nuevo, tarjeta de confirmación de representante existente)
  → Card. El buscador de cédula (sin borde propio) y el aviso de datos
  faltantes (rojo semántico) quedan sin tocar.
- **PasoAlumno.jsx**: el panel "Datos del Nuevo Estudiante" → Card. La
  grilla de tarjetas seleccionables (alumno nuevo/existente, con estados de
  selección por color) y el aviso de datos faltantes quedan sin tocar — son
  tiles de selección tipo radio, no bloques de contenido.
- **PasoConfiguracion.jsx**: el panel "Detalles de inscripción" → Card. La
  grilla de tarjetas de grado/sección seleccionables y el aviso de período
  cerrado quedan sin tocar, mismo criterio que PasoAlumno.
- **PasoConfirmacion.jsx**: el panel completo → Card `padding="none"`,
  conservando su banda de encabezado azul con ícono (no calza en el slot
  `titulo` de Card, mismo criterio que los paneles de BusinessIntelligenceTab
  en bloque 3).

Verificación: `vite build` verde y `eslint` limpio en cada commit (salvo
errores preexistentes confirmados con `git stash`: `no-unused-vars` de
`React` sin usar en varios archivos de `inscripciones/`, y más casos de
`react-hooks/set-state-in-effect`/`react-hooks/preserve-manual-memoization`
— mismo patrón generalizado ya documentado en bloque 3). Grep de hex colors
y grids sin breakpoint: solo coincidencias semánticas preexistentes (rojo de
error/advertencia), sin hallazgos nuevos.

## Bloques 5, 6 y 7 (completos): resto del panel administrativo

Migración ejecutada en paralelo (4 subagentes + trabajo directo) sobre:
Notas.jsx, Boletin.jsx, Asistencia.jsx, Horarios.jsx, Materias.jsx,
Docentes.jsx, Sistemas.jsx, Auditoria.jsx, Nomina.jsx, Recibos.jsx,
Comunicacion.jsx, Incidentes.jsx, Rendimiento.jsx. Cada commit se verificó
individualmente (`vite build` + `eslint` + revisión de diff) antes de
aceptarse; ningún subagente hizo `git commit` por su cuenta.

- **Notas.jsx / Boletin.jsx**: encabezado → PageHeader, estado vacío → Card.
  En Boletin.jsx además se migró el panel completo de vista previa del
  boletín (banda de colegio + datos del alumno + tabla de materias +
  asistencia + firmas) a `Card padding="none"` y la tabla de materias a
  `Tabla` — se verificó primero que `generarBoletinPDF` (utils/boletinPdf.js)
  construye el PDF desde los datos con jsPDF, sin capturar este DOM (a
  diferencia de Recibos.jsx), por lo que restructurar la vista previa es
  seguro. `TablaNotas.jsx` (usado también por `DocenteMateriaDetalle.jsx` y
  `PlanEvaluacionPanel.jsx` del portal-docente, fuera de este alcance) quedó
  sin tocar a propósito.
- **Asistencia.jsx / Horarios.jsx**: encabezado → PageHeader. `GrillaHorario`
  (tipo calendario, filas=horas/columnas=días) y `PanelMaterias` (acordeón de
  chips), así como las filas de alumno con botones de estado (`FilaAlumno`),
  quedan sin tocar — no son tablas de datos homogéneas ni cards de contenido
  simple.
- **Materias.jsx / Docentes.jsx**: encabezado → PageHeader (botón "Nuevo X"
  como acción), contenedor de la lista → Card. Las listas en sí usan filas
  tipo botón (no `<table>`), se dejaron igual dentro de Card.
- **Sistemas.jsx**: solo el encabezado → PageHeader; la navegación de tabs y
  las pestañas delegadas (`UsuariosTab`, etc.) quedan sin tocar.
- **Auditoria.jsx**: encabezado con filtros de fecha y botones de exportación
  → PageHeader (`acciones`); las 4 tarjetas KPI → Card; la tabla de logs →
  Card padding="none" + Tabla, con su barra de filtros propia conservada
  como markup interno (no calza en `titulo`/`accion` de Card).
- **Nomina.jsx**: encabezado (ambos estados, loading e inicial) → PageHeader;
  tabla de empleados → Card padding="none" + Tabla con columnas dinámicas
  según estamento. Las 3 tarjetas de resumen por estamento (borde que cambia
  a `var(--pb)` cuando ese tab está activo) quedan sin tocar — Card tiene un
  borde fijo, forzarlas habría perdido la señal de tab activo.
- **Recibos.jsx**: los 7 bloques del panel izquierdo (formulario) → Card. El
  bloque "Neto a Depositar" (resaltado de color) y **todo el panel derecho**
  (`ref={previewRef}`, el insumo literal de `imprimirRecibo`) quedan sin
  tocar — ese sí es la plantilla real de impresión/PDF, a diferencia de
  Boletin.jsx.
- **Comunicacion.jsx / Incidentes.jsx / Rendimiento.jsx**: encabezado →
  PageHeader, panel de estado vacío → Card. Las listas de tarjetas propias
  (`TarjetaCircular`, `TarjetaIncidente`) y los widgets de color semántico
  (`MapaCalorSeccion`, `AlertasRiesgoList`) quedan sin tocar.

Un subagente (Notas.jsx/Boletin.jsx) falló a mitad de tarea por un error de
servidor después de terminar Notas.jsx y solo alcanzar a agregar los imports
en Boletin.jsx (sin migrar su contenido) — se detectó con `git diff` y se
completó Boletin.jsx manualmente antes de commitear.

Verificación: `vite build` verde y `eslint` limpio en todos los commits
(salvo los mismos patrones preexistentes ya documentados arriba, confirmados
archivo por archivo con `git diff`/`git stash` antes de aceptarse). Grep de
hex colors, grids sin breakpoint y `vh`: sin hallazgos nuevos en todo
`src/pages`.

### Pendiente de este batch

- **Configuracion.jsx** (1460 líneas, un solo componente monolítico sin
  dividir en sub-tabs como Reportes.jsx) — no se migró en esta pasada por su
  tamaño; requiere una revisión dedicada, no delegable a la ligera a un
  subagente en paralelo con los demás. Queda como el único pendiente real de
  bloque 6.

## TOKENS DE index.css AGREGADOS PARA CORREGIR ESQUINAS CUADRADAS (2026-08-29)

`ui/Card.jsx` y `Sidebar.jsx` ya usaban `--radius-card`, `--surface`,
`--pad-card(-lg)`, `--fw-semibold` y otros tokens que nunca se definieron en
el `:root` de `index.css` — colapsaban a su valor inválido (radio 0), por eso
toda tarjeta del sistema salía cuadrada. Se agregaron:

- `--radius-card: 14px` — un escalón por debajo de `--shell-radius` (20px),
  porque Card es un elemento interno, no el shell de la página.
- `--surface: var(--porcelain)` / `--surface-sunken: var(--bg)` — alias
  semánticos de los tokens de color ya existentes, sin hex nuevos.
- `--pad-card: 1rem` / `--pad-card-lg: 1.25rem` — el par móvil/desktop que
  `Card.jsx` ya esperaba vía `p-[var(--pad-card)] sm:p-[var(--pad-card-lg)]`.
- `--fw-medium: 500` / `--fw-semibold: 600`.
- `--ink: var(--jet)` — alias, sin uso real detectado más allá de la única
  referencia existente.
- `--gap-section` / `--gap-section-lg` — definidos por completar el listado
  pedido; sin consumidores detectados por grep al momento de agregarlos.
- **`--portal-primary` / `--portal-secondary`**: derivados de `--pb` /
  `--pb-mid` (marca genérica actual de Octopus) como placeholder. Estos dos
  también se sobrescriben en runtime por `PortalLayout.jsx` (`root.style.
  setProperty`) leyendo `color_primario`/`color_secundario` del perfil del
  colegio — **pendiente de confirmar** si el valor por defecto (antes de que
  cargue el perfil, o si el colegio no configuró colores) debe seguir siendo
  la marca de Octopus o un neutro genérico.

**Pendiente, fuera de alcance de este cambio**: los portales `portal/` y
`portal-docente/` (~31 archivos) usan un patrón de tarjeta propio y
consistente — `rounded-2xl` + `bg-white` + `border-gray-100` hardcodeado en
cada archivo — que nunca pasa por `ui/Card.jsx` ni por los tokens de arriba.
No estaba roto (ya redondeaba, era el mismo valor en los 31 archivos) así que
no se tocó sin pedirlo explícitamente; si se quiere una única fuente de
verdad para el radio en todo el proyecto, esos 31 archivos son candidatos a
migrar a `var(--radius-card)` (o a un token de radio propio del portal) en un
batch dedicado.

## MÓDULO DE BECAS (2026-09-02)

Convertido de dos campos sueltos (`Alumno.porcentaje_beca` /
`estatus_financiero='becado'`) a un modelo `Beca` auditable
(`secretaria/models.py`), con `cobranza/services.py::porcentaje_beca_vigente`
como única función de resolución y recálculo automático de mensualidades
impagas vía señal (`secretaria/signals.py`).

- **La beca solo afecta mensualidades** — decisión de producto explícita del
  encargo, no una limitación técnica: inscripción (`CuotaInscripcion`) y
  cargos especiales/proyecto de inversión (`CuotaProyectoInversion`) se
  cobran siempre a monto completo, sin importar el % de beca del alumno.
  Motivo de fondo: `CuotaProyectoInversion` se genera **una sola vez por
  representante** (no por alumno) aunque tenga varios hijos, así que una beca
  por alumno no tiene una fila individual a la que aplicarse sin prorratear
  el monto entre hermanos — se decidió no abrir esa complejidad ahora. Si en
  el futuro se pide beca sobre cargos especiales, hay que decidir primero si
  `CuotaProyectoInversion` pasa a generarse por alumno para los casos con
  beca mixta entre hermanos, o si se prorratea el monto del representante.
- **Histórico previo a este cambio sin `monto_original_usd` confiable**: las
  mensualidades creadas antes de este cambio no tienen forma de saber si ya
  traían un descuento de beca aplicado (el código viejo aplicaba el % sin
  dejar rastro del monto base). La migración de backfill
  (`cobranza/migrations/0038`) asume `monto_original_usd = monto_usd` para
  esas filas y `porcentaje_beca_aplicado = 0` — el reporte de costo de becas
  (`ReporteCostoBecasView`) solo es preciso para mensualidades generadas
  DESPUÉS de este cambio. No hay forma de reconstruir el histórico real sin
  una fuente externa (recibos, planillas) que no existe en la BD.
  Consecuencia práctica: en el arranque, `reporte_costo_becas()` puede
  mostrar $0 exonerado aunque haya alumnos becados, si sus mensualidades
  vigentes se generaron antes del backfill — es esperado, no un bug.
- **Volumen de `HistoricalRecords`**: `Mensualidad` tiene auditoría
  automática (`simple_history`); un recálculo masivo (ej. revocar la beca de
  un alumno con muchas mensualidades impagas acumuladas, o el backfill
  inicial en una BD con muchos becados) genera una fila histórica por cada
  mensualidad tocada. No se acotó ni se paginó — para una BD pequeña/mediana
  (uso típico de un colegio) no es un problema real, pero si el volumen de
  alumnos becados crece mucho podría valer la pena revisar el costo de esa
  tabla histórica.
- **Sin flujo de aprobación**: la asignación de una beca es directa
  (`director`/`administrador`/`sistemas` la otorgan sin pasos intermedios) —
  decisión de producto confirmada explícitamente en el encargo, no deuda
  pendiente.
- **`Beca.tipo` en el reporte de costo es best-effort**: `Mensualidad` no
  tiene FK a `Beca` (solo copia `porcentaje_beca_aplicado`), así que
  `reporte_costo_becas()` busca la `Beca` del alumno para ese período
  (activa o no) para mostrar su tipo agregado. Si un alumno tuvo dos becas
  distintas en el mismo período (una revocada y otra nueva), el reporte le
  asigna el tipo de la más reciente por `fecha_desde`, aunque la mensualidad
  se haya generado bajo la beca anterior — desajuste menor, aceptable para
  un reporte agregado de costo, no para auditoría fila por fila (para eso
  está el propio modelo `Beca` con su historial).

## ELIMINACIÓN DEFINITIVA MANUAL DE REPRESENTANTES (2026-09-02)

- **Bug preexistente encontrado y corregido de paso**: `RepresentanteViewSet.destroy`
  (soft-delete, `secretaria/views.py`) usaba `timezone.now()` sin importar
  `timezone` en ningún lado del método ni del módulo — el botón "Eliminar" de
  representantes (panel Representantes) crasheaba con 500 para **cualquier**
  rol, siempre, desde que se agregó el campo `fecha_eliminacion`. No hay forma
  de saber hace cuánto está roto porque no había ningún test que ejercitara
  ese endpoint end-to-end (`RepresentanteViewSetNPlusOneTest` solo cubre el
  listado). Se agregó un `from django.utils import timezone` local dentro de
  `destroy()`, mismo patrón que ya usan otros métodos del archivo. Cubierto
  ahora por `EliminacionRepresentanteTest` en `secretaria/tests.py`.
- **"Acceso al Portal" y "Cargar Proyecto de Inversión" en `RepresentanteFicha.jsx`
  quedaron gateadas por `canEditar`** (mismo grupo que create/update:
  director/administrador/sistemas) al separar el antiguo `canWrite` único en
  `canEditar`/`canEliminar`. Ninguno de esos dos flujos de portal
  (`portal/views.py`: activar/desactivar/restablecer contraseña) está
  restringido por rol en el backend (`permission_classes = [IsAuthenticated]`
  a secas) — la restricción por `canEditar` es solo de UI, no hay riesgo de
  403 sorpresa, pero tampoco hay alineación real backend/frontend ahí como sí
  la hay ahora en destroy/eliminar_definitivo_manual. Si se quiere cerrar esa
  brecha, decidir primero qué roles deberían poder gestionar el portal de un
  representante (¿los mismos que editan? ¿los mismos que atienden familias,
  `ATENCION_FAMILIAS`?) y reflejarlo también en el backend.
- **`ListaAlumnos.jsx` tiene sus propios arrays de roles hardcodeados**
  (`isSecretaria`, `isCajero`, `puedeEditarSolvencia`, línea ~31-33) con el
  mismo patrón que tenía `Representantes.jsx` antes de este cambio — no se
  tocaron por estar fuera del alcance de esta tarea, pero valdría la pena
  auditarlos contra los permisos reales del backend con el mismo criterio
  (`ROLE_GROUPS` en `constants/roles.js`) en una tarea futura.
- **`eliminar_definitivo` (histórico, Sistemas → Limpieza de Datos) y
  `eliminar_definitivo_manual` (nuevo, módulo Representantes) comparten toda
  la lógica de borrado físico** vía el helper `_eliminar_representante_fisicamente`,
  pero registran el mismo `accion="ELIMINACION_DEFINITIVA_REPRESENTANTE"` en
  `LogAuditoria` — no hay forma de distinguir en el log de auditoría cuál de
  los dos flujos disparó un borrado específico (solo el `usuario` y que no
  tenía alumnos, indirectamente). Si en algún momento se audita ese log, sería
  útil agregar de qué acción vino.

## PAGO RETROACTIVO CON TASA HISTÓRICA — MERGE BACKEND + FRONTEND (2026-09-03)

Se combinó el trabajo de dos agentes en paralelo (backend en `cobranza/`:
`PagoRetroactivoSerializer`, `TasaPorFechaView`, `fecha_pago`/`tasa_aplicada`/
`motivo` en `PagoCreateSerializer`; frontend: `useTasaPorFecha.js`,
`metodosPago.js`, interruptor "Pago retroactivo" en `CobranzaStep2.jsx` y
`CargarPagoRetroactivoModal.jsx`). 123 tests de `cobranza` en verde tras el
merge. Verificación de contrato campo por campo: sin descalces — nombres,
tipos y obligatoriedad coinciden en los tres endpoints
(`cobranza/pagos/retroactivo/`, `cobranza/registrar-pago/`,
`cobranza/tasa/por-fecha/`). En particular, `useTasaPorFecha.js` YA lee
correctamente `response.data.fecha` del backend y lo expone como su propio
`fechaReal` — no había el bug de nombres que se sospechaba antes de revisar
el código real.

Hallazgos de `/code-review` sobre el estado combinado (no aplicados, solo
anotados):

- **Bug real de negocio — recargo por pago tardío usa la fecha de HOY, no la
  fecha retroactiva** (`cobranza/views.py`, `RegistrarPagoView.post`,
  alrededor de la línea 524): `fecha_cobro = timezone.now()` se usa tanto
  para `resolver_recargo(m, fecha_cobro)` como para actualizar
  `Mensualidad.fecha_pago`, incluso cuando la operación viene con
  `fecha_pago` retroactiva explícita. Solo el objeto `Pago.fecha_pago` recibe
  la fecha real (línea ~507, `pago.fecha_pago = fecha_pago_retroactiva`, y
  ojo que se asigna DESPUÉS de construir el objeto `Pago(...)`, no antes de
  `.save()` — funciona porque se asigna antes del `.save()` de esa misma
  línea, pero queda como un campo "corregido a mano" fuera del constructor).
  Consecuencia: un pago retroactivo de una mensualidad puede cobrar (o
  escaparse de) el recargo por pago tardío según la fecha en que se **carga**
  el pago en el sistema, no la fecha en que el dinero **se recibió** — exactamente
  el bug que esta feature buscaba evitar para la tasa de cambio, pero que
  sigue vivo para el recargo. Ningún test nuevo
  (`RegistrarPagoFechaRetroactivaTest`) ejercita esta combinación
  (fecha_pago retroactiva + mensualidad con recargo aplicable). Pendiente:
  decidir si `resolver_recargo` y el `Mensualidad.fecha_pago` deben usar
  `fecha_pago_retroactiva` cuando está presente (fallback a `timezone.now()`
  si no), y agregar el test que lo cubra.

  **Resuelto (2026-11-21):** la confirmación ya evaluaba el recargo con
  `fecha_pago_retroactiva`, pero la vista previa de caja todavía cotizaba a
  hoy y podía conservar el badge/total con recargo. La búsqueda de cobranza
  ahora acepta `fecha_referencia` opcional, devuelve `fecha_cotizacion` y usa
  esa fecha para recargos/descuentos. `Cobranza.jsx` recotiza al activar o
  cambiar el pago retroactivo, conserva selección/abonos manuales y bloquea
  la confirmación si la recotización falla. Sin el parámetro, el contrato y
  el cálculo normal continúan usando hoy. Hay cobertura de frontera día
  20/21, fecha inválida/futura y actualización del resumen React.
- **Duplicación de extracción de mensaje de error de Axios**:
  `CargarPagoRetroactivoModal.jsx` repite inline el mismo patrón
  `data?.error || data?.detail || Object.values(data).flat().join(' ')` que
  ya existe en el catch de `Cobranza.jsx`, en vez de extender el helper
  compartido `getErrorMessage` (`constants/reportes.js`), que hoy solo lee
  `err.response.data.error` y no cubre errores con claves de campo (p. ej.
  `{tasa_aplicada: [...]}`). Vale la pena generalizar `getErrorMessage` una
  sola vez y que ambos call sites lo reutilicen, para no tener que actualizar
  dos copias cada vez que cambie la forma de los errores del backend.
- **Falta de tests de frontend**: ni `useTasaPorFecha.js` ni el interruptor
  "Pago retroactivo" de `CobranzaStep2.jsx`/`Cobranza.jsx` tienen tests
  (unitarios de hook o de componente) — toda la cobertura de esta feature es
  backend (123 tests de `cobranza`). Si se agrega una suite de frontend en el
  futuro, este es un buen candidato inicial: el hook tiene lógica de
  abort/404/mapeo de campos no trivial.

## PROPAGACIÓN DE MONTOS GLOBALES (`monto_personalizado` + `propagar_monto_global`)

- **Inconsistencia de auditoría entre ajuste manual y propagación masiva**:
  el ajuste individual de una mensualidad (`ActualizarMensualidadesView.patch`,
  `cobranza/views.py`) queda registrado en `HistoricalRecords` (vía
  `django-simple-history`, automático en el modelo) pero NO en
  `LogAuditoria` — a diferencia de la propagación masiva
  (`propagar_monto_global`, `cobranza/services.py`), que sí llama a
  `usuarios.models.crear_log` en cada corrida real (no en `dry_run`). Un
  cambio manual de monto por mensualidad no deja ningún rastro visible en
  el módulo de auditoría de usuarios, solo en el historial propio del
  modelo — dos caminos de auditoría distintos para el mismo tipo de cambio
  (monto de una cuota). Si se quiere trazabilidad uniforme, `patch` debería
  llamar también a `crear_log` (o el historial de `simple_history` debería
  consultarse desde la misma pantalla de auditoría que `LogAuditoria`).
- **`CuotaSolvencia` sin `ParametroGlobal` propio ni propagación**: a
  diferencia de mensualidad/inscripción/proyecto de inversión,
  `CuotaSolvencia.monto_usd` se define por alumno (ver
  `cobranza/models.py::CuotaSolvencia`, default 0, no exigible) y no tiene
  ningún valor por defecto centralizado en `ParametroGlobal` ni mecanismo de
  propagación equivalente a `propagar_monto_global`. Quedó fuera del
  alcance de esta feature — si en el futuro se agrega un monto "por
  defecto" de solvencia configurable globalmente, tendría que sumarse como
  una cuarta clave propagable (con su propio criterio de "vencida", si
  aplica, ya que hoy `CuotaSolvencia` no tiene fecha límite propia — ver
  `cobranza/mora.py::_condicion_mora`).

## DIAGNÓSTICO — TOGGLE "ADELANTOS REQUIEREN USD" SIN EFECTO EN COBRANZA (2026-09-04)

Bug reportado: al desactivar `ConfiguracionSistema.adelantos_requieren_usd`
desde Configuración, Cobranza seguía comportándose como si el toggle
estuviera activo. Diagnóstico de punta a punta con evidencia (no por
inspección a ojo):

- **Backend verificado correcto en las 3 capas**: `useConfiguracion.js`
  (`handleSaveConfig`) arma el payload con `{...config}` sin filtrar
  falsy/spread condicional, así que `adelantos_requieren_usd: false` sí
  viaja en el POST. `ConfiguracionSistemaView.post` + `ConfiguracionSistemaSerializer`
  (`fields = '__all__'`, sin overrides del campo) lo persisten normalmente.
  `PagoCreateSerializer.validate` (`cobranza/serializers.py:703-714`) lee
  `config.adelantos_requieren_usd` correctamente (`not config or
  config.adelantos_requieren_usd`, sin tratar `False` como "ausente").
  Confirmado con un script que ejecuta el flujo real GET→toggle
  false→POST→refresh_from_db()→GET, y con el nuevo test
  `AdelantoRequiereUSDFlagTest.test_desactivar_flag_desde_endpoint_de_configuracion_surte_efecto`
  (`cobranza/tests.py`) — a diferencia del test preexistente
  `test_flag_desactivado_permite_metodo_no_usd`, que hacía
  `ConfiguracionSistema.objects.filter(id=...).update(adelantos_requieren_usd=False)`
  directo en BD, **sin pasar nunca por el endpoint real de guardado** — por
  eso la suite existente pasaba en verde aunque el guardado real desde el
  frontend estuviera roto (no lo estaba, pero el test no lo habría detectado
  de estarlo).
- **Causa raíz real — hipótesis (c), lectura cacheada en el componente**:
  `Cobranza.jsx` leía `adelantos_requieren_usd` con un `useEffect(() => {...},
  [])` que corre **una sola vez, al montar el componente**. Como esta
  pantalla suele quedar abierta toda la jornada de cobranza (el cajero no
  necesariamente navega fuera y vuelve a entrar), si un admin desactivaba el
  toggle en otra pestaña/sesión mientras el cajero ya tenía Cobranza montada,
  la validación cliente seguía usando el `true` leído al abrir la pantalla —
  el backend sí habría aceptado el pago igual (es la fuente de verdad real),
  pero el frontend bloqueaba antes de llegar a enviarlo.
- **Fix aplicado** (mínimo, sin tocar comportamiento ajeno al flag):
  `fetchAdelantosRequierenUSD` se extrajo a función reutilizable y ahora se
  vuelve a invocar al inicio de `handleSubmit`, justo antes de validar
  `requiereDivisas`/`todosDivisas` — así la validación del envío usa siempre
  el valor vigente en BD, sin necesidad de recargar la página. El fetch de
  montaje (para el badge visual "ADELANTO" en `CobranzaStep1.jsx`) se dejó
  igual, ya que ahí el costo de un dato ligeramente desactualizado es solo
  cosmético.
- **Deuda adyacente anotada, no implementada**: el mismo patrón ("fetch de
  configuración una sola vez al montar, sin invalidación") existe en otros
  hooks que leen `ConfiguracionSistema` u otras configuraciones globales
  (ej. `useConfiguracion.js` mismo, `useConfiguracionNotificaciones.js`). No
  se auditaron todos por estar fuera del alcance de este bug puntual; si se
  reporta un síntoma similar en otro módulo, revisar primero si el dato se
  relee en el momento de la acción crítica (como se hizo aquí) en vez de
  solo al montar.

## DEUDA TÉCNICA — useEffect DE ADELANTOS PISA BANCO/MONTO_VES DEL CAJERO (2026-09-07)

Detectado al implementar el envío real de `montos_mensualidades` (abono
parcial) al backend. No se tocó — está fuera del alcance de ese cambio y
el síntoma no se agrava con él.

- **Dónde**: `Cobranza.jsx:219-225` (useEffect que auto-convierte las líneas
  de pago a `efectivo` cuando `restriccionAdelantoActiva` es `true`).
- **Qué hace mal**: cuando se activa la restricción (adelantos + flag
  `adelantosRequierenUSD`), el efecto fuerza **todas** las líneas de pago
  no-divisa a `{ metodo_pago: 'efectivo', banco_receptor_id: '', monto_ves:
  '' }` — incluso si el cajero ya había cargado banco y monto en Bs. antes
  de marcar el adelanto (o de que el estado recalculara
  `restriccionAdelantoActiva`). El dato tecleado se pierde sin aviso.
- **Por qué no se corrigió ahora**: el trigger de este efecto es
  `restriccionAdelantoActiva` (`adelantosRequierenUSD && hayAdelantos`), NO
  `hayParciales` — el abono parcial de mensualidades pendientes (sin
  adelanto) no lo dispara, así que el cambio de esta tarea no lo activa ni
  lo agrava. Corregirlo implicaría decidir un comportamiento distinto (¿solo
  limpiar si el método actual no es válido? ¿avisar en vez de pisar?) que no
  estaba pedido en esta tarea.
- **Sugerencia para cuando se aborde**: limitar el efecto a limpiar solo las
  líneas cuyo método de pago realmente ya no sea válido bajo la restricción
  (no todas), y/o mostrar un `toast` informativo cuando se descarta un valor
  que el cajero había cargado, en vez de pisarlo en silencio.

## DEUDA TÉCNICA — ANULAR_PAGO NO DISTINGUE ABONOS DE VARIOS PAGOS A LA MISMA MENSUALIDAD (2026-09-07)

Detectado al implementar abono parcial de `Mensualidad` (backend,
`cobranza/models.py` + `RegistrarPagoView`). No se implementó una solución
completa — está fuera del alcance de esta tarea (que era habilitar el abono
parcial hacia adelante, no rediseñar la anulación de pagos).

- **Dónde**: `cobranza/correcciones.py::anular_pago()`.
- **Qué hace hoy**: al anular un `Pago`, resetea `monto_pagado=0.00`,
  `pagado=False`, `fecha_pago=None` en TODAS las `Mensualidad` enlazadas vía
  `pago.mensualidades_pagadas` (M2M). Esto es correcto y necesario para el
  caso de siempre (una mensualidad, pagada de una sola vez, por un solo
  pago) — sin este reset, la fila quedaba inconsistente
  (`pagado=False` pero `monto_pagado=monto_usd`, saldo aparente 0).
- **Qué NO cubre**: si una mensualidad recibió abonos de **dos o más pagos
  distintos** (ej. abono parcial de $10 en una transacción, completado con
  $20 en otra), anular CUALQUIERA de esos dos pagos resetea
  `monto_pagado` a 0 sin poder distinguir cuánto correspondía a cada uno —
  se pierde el abono del pago que NO se está anulando. No existe (todavía)
  un snapshot por-pago-por-mensualidad análogo a `LineaRecargoPago` (que sí
  resuelve este problema para el recargo).
- **Precedente**: `CuotaProyectoInversion` tiene la misma categoría de
  limitación y la resuelve **bloqueando** la anulación automática
  (`anular_pago` lanza `ValidationError` si `pago.proyectos_inversion_pagados.exists()`,
  con mensaje pidiendo ajuste manual a Sistemas). `Mensualidad` no tiene ese
  bloqueo — se decidió no agregarlo en esta tarea porque el caso común
  (mensualidad pagada de una sola vez) es el mayoritario hoy y bloquear TODA
  anulación de mensualidad hubiera sido una regresión real para ese caso.
- **Sugerencia para cuando se aborde**: (a) agregar un modelo snapshot tipo
  `LineaAbonoMensualidad(pago, mensualidad, monto)` que registre cuánto
  abonó cada pago a cada mensualidad, y hacer que `anular_pago` reste
  exactamente ese monto en vez de resetear a 0; o (b) mientras tanto,
  detectar en `anular_pago` si la mensualidad tiene abonos de otros pagos
  (comparando `monto_pagado` contra el monto que efectivamente aportó ESTE
  pago, si se puede reconstruir desde `ComprobanteSerializer`/desglose) y
  bloquear con el mismo mensaje que usa `proyecto_inversion`.

## MÓDULO CONSTANCIAS — DEUDA TÉCNICA CONSOLIDADA (Fase 5 — Cierre, 2026-09-08)

Consolida en una sola sección, agrupada por tema, las notas que los agentes
2A-2D, 4A y 4B fueron dejando por separado durante el desarrollo del módulo
(los agentes de Fase 2/3 no encontraron deuda que anotar; solo 4A y 4B
dejaron entradas). Se conserva todo hallazgo real; se elimina únicamente la
redundancia de formato entre entradas. Al final, el hallazgo propio de esta
fase de cierre.

### Permisos y grupos (Fase 4 / agente 4A)

- **No hay forma de asignar el grupo `ConstanciasFirmaDelegada` desde la UI
  del panel administrativo** — hoy solo se puede hacer desde `/admin/` de
  Django (`Group` ya está registrado ahí por defecto). Si el flujo real de
  "delegar la firma del director a una secretaria" se vuelve frecuente,
  convendría una pantalla dedicada (ej. en Configuración > Firmante, ya que
  ahí vive `ConfiguracionFirmante`) en vez de depender del admin de Django.
  No implementado por estar fuera del alcance de ese agente (solo permisos,
  no UI).
- `views.py` importa `puede_firmar_como_director` desde `.permissions` (pedido
  explícito del contrato, para que 4B lo tuviera disponible) pero no lo usó
  de inmediato — quedó sin consumir hasta que 4B conectó la tercera
  condición de `salio_firmada`. No fue deuda, era intencional (evitaba que
  4B tuviera que tocar la línea de imports y chocara con ese diff); ya
  resuelto, se deja la nota solo como registro histórico.
- El test de smoke `PermisoSensibleSigueFuncionandoTests` en
  `test_permissions.py` duplica parcialmente cobertura ya existente en
  `test_views.py::PermisoSensibleNominaTests` (ambos siguen intactos y en
  verde) — se dejó como smoke test explícito para que quedara evidencia de
  la regresión dentro del archivo de ese agente; no reemplaza a la suite
  original.

### Correlativo y concurrencia (Fase 4 / agente 4B)

- **Bug de producción corregido**: `constancias/resolvers.py::generar_numero_constancia`
  combinaba `select_for_update()` con `.count()` (agregado) sobre el mismo
  queryset — PostgreSQL lo rechaza (`FeatureNotSupported`), y los tests
  pasaban solo porque SQLite ignora `FOR UPDATE` en silencio. Se corrigió
  serializando las emisiones concurrentes contra el lock de la fila única
  de `ConfiguracionFirmante` (mismo patrón documentado en
  `cantina/views.py::AperturaCajaCantinaView` sobre `ParametroCantina`) y
  haciendo el `.count()` después de adquirir ese lock, ya no combinado con
  `select_for_update`. No requirió modelo/campo/migración nueva.
- ✅ **RESUELTO (2026-09-08)** — **Fallback sin cubrir con test de concurrencia
  real**: si `ConfiguracionFirmante` nunca se configuró (`None`), no había
  fila que bloquear y `generar_numero_constancia` se degradaba a contar sin
  lock (mismo riesgo de colisión que el bug original, mínimo, pero
  documentado en el docstring del resolver). Se corrigió sin migración
  nueva: cuando `firmante is None`, se garantiza la fila singleton con
  `ConfiguracionFirmante.objects.get_or_create(pk=1, defaults={'nombre':
  '', 'cedula': '', 'cargo': ''})` **antes** de lockearla con
  `select_for_update()`. `get_or_create` sobre el `pk` (campo único) es
  race-safe bajo concurrencia según la documentación de Django: si dos
  transacciones concurrentes llegan a la vez, la perdedora choca contra el
  `IntegrityError` del pk duplicado y Django reintenta el `get()`
  internamente, sin duplicar la fila. Si ya existía una fila con pk
  distinto de 1 (creada antes de este fix, vía admin de Django o
  `FirmanteView`), el primer `select_for_update().first()` ya la
  encuentra y el bloque `get_or_create` nunca se ejecuta — sin riesgo de
  duplicados. Test nuevo:
  `test_correlativo_auditoria.py::GenerarNumeroConstanciaTests::test_sin_firmante_configurado_dos_llamadas_seguidas_no_colisionan`
  (borra `ConfiguracionFirmante`, llama dos veces seguidas, confirma
  números consecutivos y que queda una sola fila creada).
- **No hay tests de concurrencia real (threads) para el correlativo** — no
  hay precedente de esto en el repo (`cantina/tests_apertura_caja.py`
  tampoco los usa) y no es confiable contra la BD de test SQLite de este
  proyecto. Los tests de `constancias/tests/test_correlativo_auditoria.py`
  verifican el contrato de numeración de forma secuencial (no colisión entre
  llamadas, prefijos por tipo/período no se comparten, primer número de un
  prefijo nuevo es `0001`). Verificación real de la ausencia de deadlock/
  colisión bajo concurrencia real contra Postgres queda pendiente de un
  test de integración fuera de este framework de tests unitarios.
- Se conectó la cuarta condición de `salio_firmada` en
  `constancias/views.py::EmitirView.post()` usando
  `puede_firmar_como_director(request.user)`. Se confirmó con test que la
  emisión nunca se bloquea por esto (siempre 201), solo cambia el booleano.

### Testing / infraestructura de tests (Fase 4 / agente 4B)

- ✅ **RESUELTO (2026-09-08)** — **Efecto colateral detectado**: correr la
  suite de `constancias` dejaba archivos reales en
  `octopus-api/media/constancias/firmas/` y `.../sellos/`
  (`SimpleUploadedFile` en los tests de `test_pdf.py` y
  `test_correlativo_auditoria.py` escribía al storage de `MEDIA_ROOT` real
  en vez de uno aislado por test). Se corrigió en `config/settings.py`
  (no había ningún flag `TESTING`/`sys.argv`/`pytest` previo en el archivo —
  se revisó antes de agregar uno nuevo): al final del archivo, si `'test'
  in sys.argv` o `'pytest' in sys.modules`, `MEDIA_ROOT` se sobreescribe con
  un directorio temporal nuevo (`tempfile.mkdtemp(prefix='octopus_test_media_')`)
  por corrida de `python manage.py test` — cubre toda la suite del
  proyecto, no solo `constancias`. Se limpiaron los archivos basura ya
  existentes de corridas anteriores (`octopus-api/media/constancias/`, ya
  estaba en `.gitignore` desde Fase 5, confirmado con `git status` antes de
  borrar) y se verificó que correr la suite de nuevo no vuelve a escribir
  ahí. También resuelve, como efecto colateral, el hallazgo equivalente de
  `portal` anotado más arriba en este archivo ("Los tests de portal dejan
  archivos basura en `media/comprobantes/` al correr").

### ✅ RESUELTO (2026-09-08, parcial) — `familia.madre_*` / `familia.padre_*` no se resolvían

Al verificar las cuatro plantillas semilla end-to-end contra el endpoint real
`/previsualizar/` (`constancias/tests/test_plantillas_semilla.py`, Fase 5),
se había confirmado un hallazgo de integración entre el trabajo de varios
agentes que ningún test previo cubría:

- El catálogo de placeholders (`constancias/views.py::CATALOGO_PLACEHOLDERS`,
  grupo `familia`) documenta `madre_nombres`, `madre_apellidos`,
  `madre_cedula`, `padre_nombres`, `padre_apellidos` y `padre_cedula` como
  tokens válidos, y el mapeo de notación vieja
  (`constancias/render.py::_MAPEO_FIJO`) también traduce hacia esos mismos
  tokens (`apellidosmadre` -> `{{familia.madre_apellidos}}`, etc.).
- Pero `constancias/resolvers.py::resolver_datos` no poblaba esas seis
  claves — solo armaba `familia.representante_nombres`,
  `familia.representante_apellidos`, `familia.representante_cedula` y
  `familia.parentesco` a partir del único `Alumno.representante` (FK
  simple; un alumno tiene un solo representante con un solo parentesco, ver
  comentario en `secretaria/models.py::Alumno.parentesco`).
- Consecuencia real: el anexo de la plantilla semilla "Constancia de
  Estudio" (`anexo_html`, fiel al formato Word original que sí pide madre y
  padre por separado) siempre devolvía advertencia de "token desconocido"
  para los 6 placeholders `familia.madre_*`/`familia.padre_*` al
  previsualizar o emitir.

**Fix aplicado (2026-09-08)**: en el bloque `datos_familia` de
`resolver_datos()`, además de seguir poblando `representante_*` (se
conserva tal cual, sigue siendo válido), ahora se replica el mismo dato del
representante hacia `madre_*` o `padre_*` según
`alumno.parentesco` ('madre' -> `madre_nombres`/`madre_apellidos`/
`madre_cedula`; 'padre' -> los equivalentes de `padre_*`; cualquier otro
valor de `Representante.PARENTESCOS` ('tutor', 'otro') o parentesco vacío
no puebla ninguno de los dos, igual que antes). Test actualizado en
`test_plantillas_semilla.py::test_estudio_cuerpo_y_anexo_resuelven_madre_pero_no_padre`
para reflejar el comportamiento real corregido (para un alumno con
parentesco 'madre': 0 advertencias de `familia.madre_*`, 3 advertencias de
`familia.padre_*`, en vez de las 6 de antes).

**Limitación real que NO se resolvió** (fuera de alcance de este fix
puntual, documentado también como comentario en el código): el modelo de
datos actual (`Alumno` -> un único `representante` con un único
`parentesco`) solo puede resolver UN lado a la vez — madre O padre, nunca
ambos simultáneamente para el mismo alumno — porque no existe una relación
que permita cargar dos representantes (madre y padre) por alumno. Si un
colegio necesita mostrar madre Y padre en la misma constancia, hace falta
remodelar la relación alumno-representante (ej. una tabla intermedia
alumno-representante con parentesco por fila, en vez de la FK simple
actual) — cambio de alcance mayor, no cubierto aquí.

## REDISEÑO BACKEND DE HORARIOS — PAQUETES/BLOQUES/DISPONIBILIDAD (2026-09-15)

Contraparte backend del rediseño de `Horarios.jsx` documentado arriba.
Se agregaron a `academico/models.py`: `PaqueteHorario`,
`PaqueteHorarioGrado`, `BloqueHorario`, `DisponibilidadDocente` y
`GeneracionHorarioSnapshot`; y los campos `Docente.horas_semanales_tope`,
`Docente.horas_semanales_objetivo`, `HorarioClase.bloque` (FK) y
`HorarioClase.pineado`. Migración `academico/migrations/0015_...` — 100%
aditiva/nullable, sin migración de datos.

**Decisiones tomadas por cuenta propia (no estaban 100% especificadas):**

- El algoritmo legado por-grado (`_calcular_bloques`, `_ejecutar_algoritmo`,
  `_intentar_recolocar`) se dejó intacto — no se tocó ni se llama desde el
  endpoint nuevo. Se agregó un algoritmo separado,
  `_ejecutar_algoritmo_paquete()`, que opera sobre `BloqueHorario` reales del
  paquete en vez de bloques calculados on-the-fly, y cruza TODOS los grados
  del paquete en una sola pasada. Motivo: reescribir el algoritmo legado in
  situ hubiera sido mucho más riesgoso (tiene ~10 tests de regresión
  encadenados a su firma exacta) que sumar uno nuevo y solo re-cablear el
  endpoint `POST horarios/generar/` para usarlo. El legado queda como código
  muerto de facto (nada más lo invoca en producción) — candidato a
  eliminarse en una limpieza posterior, una vez el frontend confirme que no
  quedan flujos dependiendo de el.
- `_ejecutar_algoritmo_paquete()` es una heurística greedy simple (sin el
  backtracking de un paso que sí tiene el algoritmo legado vía
  `_intentar_recolocar`). Con la carga extra de cruzar N grados a la vez,
  aunque bloque_id y aula fija, se priorizó tener un resultado correcto y
  entendible sobre una tasa de colocación óptima. Si en la práctica quedan
  muchas materias en `no_colocadas` con grillas razonables, vale la pena
  portarle un mecanismo de recolocación equivalente.
- El conflicto de aula en el generador nuevo sigue usando
  `ConfiguracionGrado.aula_fija` (una sola aula "hogar" por grado), igual
  que el algoritmo legado — el ticket menciona "aula" como recurso pero no
  pide modelar aulas como catálogo propio. Si a futuro un grado necesita
  usar varias aulas distintas según la materia (ej. laboratorio vs. aula
  regular), hace falta promover `aula` a modelo propio con FK desde
  `Materia` o `HorarioClase`, en vez de heredarla siempre del grado.
- `PUT paquetes-horario/<id>/bloques/<bloque_pk>/` desplaza en cascada los
  bloques *siguientes del mismo día* al cambiar la duración, pero NO
  recalcula ni mueve los `HorarioClase` ya creados que apuntan a esos
  bloques desplazados (sus `hora_inicio`/`hora_fin` propios quedan
  congelados en el valor con el que se crearon). Consecuencia: si se edita
  la duración de un bloque después de generar/editar el horario, las clases
  ya creadas en los bloques siguientes de ese día quedan con un
  `hora_inicio`/`hora_fin` que ya no coincide con su `bloque.hora_inicio`/
  `hora_fin` actualizado, hasta que se regeneren o se muevan manualmente.
  No implementado por ser un caso de edición posterior a la generación, no
  cubierto explícitamente en el pedido — anotarlo aquí para que quien arme
  el flujo de edición de bloques en el frontend sepa que debe advertir al
  usuario o forzar una regeneración tras cambiar duraciones.
- `GeneracionHorarioSnapshot.horarios_eliminados` guarda los campos del
  `HorarioClase` borrado (materia_id, dia_semana, horas, aula, bloque_id,
  pineado) en un JSONField en vez de guardar una copia completa del modelo.
  El "deshacer" recrea filas nuevas (con PKs distintos a las originales),
  no restaura los mismos IDs. Si algo externo llegó a referenciar el PK
  exacto de un `HorarioClase` borrado durante la ventana entre generar y
  deshacer (poco probable dado que es la misma operación), esa referencia
  quedaría rota. Se consideró aceptable porque el flujo de uso es
  generar -> revisar -> deshacer inmediato, sin operaciones intermedias
  sobre esos IDs.
- El endpoint de deshacer solo revierte la generación NO deshecha más
  reciente por paquete (no hay pila de deshacer/rehacer de múltiples
  niveles). Generar dos veces seguidas sin deshacer entre medio dejará dos
  snapshots; deshacer solo revierte el último.

**Deuda técnica anotada, NO implementada (fuera de alcance de este ticket):**

- `Materia.docente` sigue siendo FK a `User` en vez de a `Docente` (la
  particularidad ya conocida y documentada en el modelo `Docente.materias_asignadas`,
  que cruza por `User` en vez de FK directa). El nuevo generador y
  `DisponibilidadDocente` heredan esa misma indirección (todo se indexa por
  `docente.user_id`, no por `Docente.id`), lo que obliga a mapear
  `Docente <-> User` en varios puntos de `_ejecutar_algoritmo_paquete()` y
  `_armar_disponibilidad_map()`. No se normalizó porque el ticket pidió
  explícitamente no tocar esa relación.
- `Docente.horas_semanales_tope`/`horas_semanales_objetivo` se agregaron al
  modelo y al serializer, pero el generador (`_ejecutar_algoritmo_paquete`)
  todavía NO los usa como restricción — no estaban en el pedido de reglas
  del generador, solo se pidió agregar los campos. Quedan disponibles para
  un futuro ajuste del algoritmo (ej. dejar de ofrecerle bloques a un
  docente que ya alcanzó su tope).
- El WhatsApp de las notificaciones de cobranza (Twilio/Meta Business API)
  sigue sin implementar — no aplica a este ticket (es de otro módulo), se
  menciona aquí solo porque comparte el mismo archivo de notas.

**Revisión post-integración (2026-09-16) — bugs corregidos y deuda pendiente:**

Al integrar los dos agentes que armaron el backend/frontend en paralelo, una
revisión de código de 8 pasadas (ángulos: eficiencia, correctitud línea por
línea, reuso, altitud/arquitectura, cumplimiento de CLAUDE.md, comportamiento
removido, y trazado cruzado front↔back) encontró varios bugs reales que ya se
corrigieron en `academico/serializers.py` y `academico/views.py`:
- `HorarioClaseSerializer.bloque_id` era `write_only` — el GET nunca lo
  devolvía, dejando la grilla siempre vacía visualmente. Corregido (ahora es
  legible).
- Crear/editar una clase sin pasar `hora_inicio`/`hora_fin` (el flujo nuevo
  desde la grilla) siempre daba 400, porque esos campos seguían siendo
  obligatorios a nivel de serializer. Corregido: se derivan de `bloque` en
  `validate()`.
- El drag-and-drop dejaba `hora_inicio`/`hora_fin` desincronizados del bloque
  real tras mover una clase (mismo root cause que el punto anterior, mismo
  fix).
- `GenerarHorarioView`: el chequeo de `reemplazar_existente` tenía una
  condición de carrera (TOCTOU, sin `select_for_update()`) — corregido
  moviendo el chequeo dentro de la misma transacción con lock.
- `PaqueteHorarioGradosView`: la validación de "un grado por paquete/periodo"
  ignoraba `sede`, rechazando falsos positivos entre sedes distintas —
  corregido.
- `PaqueteHorarioBloquesView.post` / `PaqueteHorarioBloqueDetailView.put`:
  un `ValidationError` de `BloqueHorario.full_clean()` (ej. un bloque que
  cruza medianoche) no estaba capturado y devolvía 500 en vez de 400 —
  corregido. También se agregó `select_for_update()` al calcular `orden` de
  un bloque nuevo para evitar una condición de carrera con doble-POST
  concurrente.
- `GET /horarios/` ignoraba el parámetro `?paquete=` que el frontend ya
  enviaba — un mismo `grado_seccion` reutilizado en otro paquete/periodo
  podía mezclar horarios de paquetes distintos. Corregido.
- Frontend: `CeldaDroppable.jsx` abría `ModalClase` sobre un bloque de tipo
  `receso` no unificado en la fila (jornadas con receso en horas distintas
  por día) — corregido, ahora es un hueco no interactivo.
- Frontend: `GrillaHorario.jsx` no impedía soltar una clase arrastrada sobre
  una celda ya ocupada — corregido con un guard adicional en `handleDragEnd`.

**Pendiente, NO corregido (menor severidad, documentado para más adelante):**
- `_ejecutar_algoritmo_paquete`: `aula_fija_por_grado` hace una query por
  grado en vez de una sola con `grado_seccion__in`; `DeshacerGeneracionHorarioView`
  hace un `Materia.objects.get()` por clase restaurada en vez de `in_bulk()`.
  N+1 evitables, bajo impacto salvo con paquetes muy grandes (20-30+ grados).
- El resumen de generación (`no_colocadas`) cuenta una entrada por *materia*
  con `horas_faltantes`, no una por hora-bloque faltante — cualquier lógica
  futura que sume `len(no_colocadas) + clases_creadas` esperando el total de
  horas-clase pedidas dará un número menor al real cuando una materia queda
  parcialmente colocada.
- `PaqueteHorarioBloqueDetailView.put`: al desplazar los bloques siguientes
  del mismo día tras cambiar una duración, se guardan uno por uno (N updates)
  en vez de `bulk_update()`. Bajo impacto (pocos bloques por día).
- Lógica de "agrupar por día" duplicada entre `EditorBloques.jsx` y
  `PanelDisponibilidadDocente.jsx` sin un helper compartido.
- `PanelDisponibilidadDocente.jsx` quedó sin punto de montaje real en la UI
  (no hay vista de "ficha de docente" hoy) — construido como standalone.

## Recibo de cobranza: panel vs portal (detectado al unificar el recibo)

- El recibo al registrar un cobro (`Cobranza.jsx`) se arma en el cliente con el
  estado del formulario (`construirItemsRecibo`), mientras que la reimpresión y
  el portal lo arman desde `ComprobanteSerializer`. Comparten layout
  (`printReciboCobranza`) pero no la fuente de datos; conviene que el cobro
  también lo genere desde el serializer.
- El fallback del N° de recibo cuando falta `factura_id` difiere: el cobro usa
  el id con ceros a la izquierda y la reimpresión/portal usan `#id`.
- `ComprobanteSerializer` no envía `tasa_bcv`; el panel reimprime con tasa 0 y
  el endpoint del portal la inyecta desde `pago.tasa_aplicada`. Solo cambia el
  resultado si un pago tiene `monto_ves` en 0. Pendiente aparte: la deuda debe
  marcarse a la tasa del día (fuera del alcance del recibo).
- `PortalReciboPagoView` (PDF de servidor, `generar_pdf_recibo`) quedó sin uso
  en el frontend tras usar el recibo del panel; sigue expuesto en
  `/api/portal/recibo/<id>/`.
- "Descargar recibo" abre el diálogo de impresión (iframe + `print()`); no hay
  archivo con nombre propio. El título del documento sugiere el nombre al
  "Guardar como PDF".
- Los eslint de `Cobranza.jsx`, `Comprobantes.jsx`, `PortalHistorialPagos.jsx` y
  `printReciboCobranza.jsx` ya tenían errores previos (`set-state-in-effect`,
  imports sin usar, `only-export-components`).

## Notificaciones push (2026-09-30)

Activación de punta a punta de Web Push en el Portal de Representantes. Lo que
faltaba: el `sw.js` que genera vite-plugin-pwa (`generateSW`) no tenía
listeners de `push` ni `notificationclick`, así que un push enviado por el
backend llegaba al navegador pero no se mostraba. Se agregó
`octopus-frontend/public/push-sw.js`, inyectado vía `workbox.importScripts` en
`vite.config.js`. El resto ya estaba montado (prompt en `PortalLayout.jsx`,
toggles en Ajustes, clave pública vía `config-colegio/`, claves VAPID en el
`.env` local). Se documentaron las variables VAPID en `.env.example`.

Deuda detectada, sin tocar:

1. **El logout del portal no desuscribe el push del dispositivo**
   (`PortalAuthContext.logout()`). En un teléfono compartido, el representante
   anterior sigue recibiendo sus avisos (montos, mora) en ese dispositivo hasta
   que otro representante active las notificaciones ahí mismo (el
   `update_or_create` por `endpoint` reasigna la suscripción). Decidir si al
   cerrar sesión se llama a `desuscribirPush` (costo: al volver a entrar, como
   el permiso ya está `granted`, el prompt no reaparece y hay que reactivar
   desde Ajustes).
2. **Sin handler de `pushsubscriptionchange`** en `push-sw.js`: si el navegador
   rota la suscripción, el backend la marca inactiva al primer 404/410 y el
   representante deja de recibir push sin enterarse; `NotificacionesModal` no
   reaparece porque `Notification.permission` ya es `granted`. Solo se recupera
   entrando a Ajustes.
3. **Rotar el par VAPID deja suscripciones "zombies"**: `useWebPush.subscribe()`
   reutiliza `pushManager.getSubscription()` si existe, aunque se haya creado
   con la clave pública anterior; el servicio push responde 401/403 (no
   404/410) y `enviar_push()` no la desactiva. Al rotar claves habría que
   comparar `subscription.options.applicationServerKey` con la clave actual y
   re-suscribir, o desactivar en BD todas las `SuscripcionPush` existentes.
4. **"Notas cargadas por los docentes" se ofrece en el prompt y en Ajustes pero
   sigue sin evento que lo dispare** (ver punto 6 de FASE 6). Conectarlo exige
   decidir el disparador (¿por nota individual, por lote de
   `NotasGradoView`/`PlanEvaluacionNotasView`, o al publicar boletín?) para no
   mandar un push por cada evaluación cargada.
5. **Ícono y badge de la notificación usan `icons/icon-192.png`**, que ya es un
   placeholder (punto 3 de FASE 6). Android espera un `badge` monocromo con
   transparencia; con un PNG a color se ve como un cuadrado blanco en la barra
   de estado.
6. **Envío real aún sin probar en dispositivo**: verificado solo de forma
   estática (build genera `importScripts("push-sw.js")`, par VAPID válido,
   cifrado/firma de pywebpush OK offline, tests del contrato de payload).

---

## Recibo de cobranza: motor único (2026-09-30)

Desde este cambio el recibo de cobranza se genera SOLO en el backend
(`octopus-api/cobranza/recibo_cobranza.py`) y es el mismo PDF en el panel (al
cobrar y en Comprobantes), el portal, el correo y WhatsApp. Se retiraron
`printReciboCobranza.jsx`, `imprimirReciboComprobante.js`,
`construirItemsRecibo.js`, `cobranza/utils_pdf.py` y el `generar_pdf_recibo`
viejo de `cobranza/utils.py`. Deuda detectada, sin implementar:

1. **El correo y WhatsApp automáticos solo salen si la operación incluye una
   mensualidad** (`RegistrarPagoView` encola `task_notificar_pago_exitoso`
   con una mensualidad de referencia). Un cobro solo de inscripción, solvencia
   o proyecto de inversión no le envía el recibo al representante. La tarea
   debería recibir el pago y no una mensualidad.
2. **El asunto y el cuerpo del correo (`pago_exitoso.html`) hablan de una sola
   mensualidad** (mes, año, monto) aunque el recibo adjunto cubra varias
   mensualidades o hermanos.
3. **Columna GRADO con varios hermanos**: el recibo muestra el grado del alumno
   titular del pago (`ComprobanteSerializer.grado`), igual que la reimpresión
   vieja; la impresión vieja al cobrar unía los grados de todos. Si se quiere
   todos los grados, hay que exponer el grado por línea en
   `calcular_desglose_automatico`.
4. **El recibo dice "PAGADO" aunque el pago esté anulado** (igual que antes en
   la reimpresión del panel, que solo mostraba un aviso). El enlace público y
   el botón de WhatsApp sí rechazan pagos anulados.
5. **Comentarios desactualizados**: `cantina/utils.py` y `nomina/utils.py`
   citan `cobranza.utils._get_config_colegio` / `_draw_colegio_header`, que ya
   no existen (se fueron con el recibo viejo). Las copias locales de esos
   módulos siguen funcionando.
6. **WhatsApp por Twilio no manda el PDF**: Twilio exige una URL pública del
   archivo (`media_url`) y la tarea Celery no conoce el dominio público de la
   API. Con Twilio queda el aviso de texto con el N° de recibo.
7. **WhatsApp por Meta sin plantilla**: si `WHATSAPP_PLANTILLA_RECIBO` está
   vacía, Meta solo entrega el documento dentro de la ventana de 24h; fuera de
   ella la API responde error y se cae al aviso de texto, que tampoco llega
   por la misma regla. Hay que crear y aprobar la plantilla en Meta.
8. **Tests con fecha frágil (preexistentes)**: fallan a fin de mes (verificado
   el 30/09 también en el commit `32d907f`, anterior a este cambio), porque la
   regla de descuento que arman no cubre los últimos días del mes:
   - `cobranza.test_descuento_integracion.PantallaDeCobroAdminTest.test_buscar_alumno_muestra_descuento_disponible_hoy`
   - `cobranza.test_descuento_pago.PortalCotizacionDescuentoTest.test_portal_muestra_descuento_disponible_hoy`
   - `cobranza.test_descuento_pago.PortalCotizacionDescuentoTest.test_no_repite_query_de_la_regla_al_serializar_varias_mensualidades`
9. ~~**Base de desarrollo con migraciones pendientes**~~ Resuelto el 30/09/2026: se aplicaron
   `authentication.0007`, `cobranza.0046` y `rrhh.0010` en la sqlite local.

## Portal instalable con la identidad del colegio (30/09/2026)

1. **API en otro dominio que el frontend**: el manifest sale de
   `/api/portal/manifest.webmanifest` con `start_url: "/portal"` y `scope: "/"`
   relativos. Funciona en el despliegue actual (nginx sirve `/api/` en el mismo
   dominio). Si un colegio usa la API en un dominio aparte, el navegador ignora
   `start_url`/`scope` (quedan de otro origen) y el acceso directo abre la URL
   donde se instaló; habría que pasarle al backend el origen del frontend.
2. **Solo `logo_colegio` subido genera el ícono**: si el colegio solo tiene
   `logo_url` externo, se usan los íconos genéricos (no se descarga la imagen
   desde el servidor para evitar SSRF).
3. ~~**Ícono de las notificaciones push**~~ Resuelto el 30/09/2026: el payload
   trae `icon` con el logo del colegio. El `badge` sigue genérico a propósito
   (Android lo pinta como silueta monocroma).
4. **Lint preexistente en `src/context/BrandingContext.jsx`**: 2 errores
   (`react-hooks/set-state-in-effect` en el fetch del efecto y
   `react-refresh/only-export-components` por exportar `useBranding`).

## Cuentas por Pagar (07/10/2026)

1. **Lint global preexistente**: `npm run lint` reporta 191 errores fuera del
   módulo Cuentas por Pagar, repartidos principalmente entre Cantina, Portal y
   utilidades históricas. El lint focal de CxP está limpio; esta deuda no se
   corrigió para no modificar módulos ajenos.

## Deuda técnica: Cuentas por pagar / Egresos (detectada)
- **ESLint `react-hooks/set-state-in-effect`**: ~23 errores en `pages/`, `components/cuentasPagar`, `components/egresos` y similares (setState síncrono dentro de `useEffect`). Pendiente de refactor.
- **Egresos**: el estado `pendiente_pago` existe pero no se usa en ningún flujo.
- **`aplazadas_mes`** (tablero/informes) no muestra importe: el modelo de aplazamientos no guarda monto.
- **Avisos de bandeja sin cuenta** (`AvisoBandeja` sin `cuenta`) no se filtran por sede.

## Cobranza Inteligente — Fases 3 y 4 (08/10/2026)

1. **"Cobrado al vencimiento" y "mora a N días"** (`cobranza/dashboard.py`) cuentan
   una mensualidad como cobrada solo si quedó pagada por completo dentro del
   plazo: `Mensualidad` no guarda la fecha de cada abono parcial.
2. **Atribución de recuperación**: un pago se atribuye a la gestión si llega
   dentro de 7 días de un mensaje o gestión registrada (regla del plan, visible
   en el dashboard). No distingue entre varios canales.
3. **Convenios**: las cuotas se marcan pagadas a mano; no se concilian
   automáticamente contra `Pago`. Sin intereses, refinanciamiento ni firma.
4. **Acciones de la bandeja** se aplican a todas las deudas del representante a
   la vez (una petición por ciclo, sin transacción conjunta en el frontend).
5. **Migración pendiente ajena**: `makemigrations --check` detecta un cambio
   sin migrar en `notificaciones.PlantillaWhatsApp.id`.
6. **Dependencias**: `http-ece` (vía `pywebpush`) no compila con el pip del
   Python del sistema del entorno cloud de pruebas (setuptools de Debian); en un
   venv instala bien. Por eso 4 tests de `notificaciones` fallaron solo allí.
   `deploy.sh` y CI ahora verifican que las librerías de push sean importables.
7. **Web Push para panel y docentes** (`SuscripcionPushUsuario`): avisa de
   mensajes nuevos al docente y de comprobantes pendientes a cobranza,
   administración y dirección. Otros eventos (circulares, mora, etc.) siguen
   solo por email o push de representantes; `tipos_activos` no es editable
   desde la UI (se activa todo con la campana).
## Conciliador semiautomático (07/10/2026)

1. **Código muerto**: `cobranza/conciliacion.py::ConciliadorBancario.conciliar_zelle`
   no se usa en ningún sitio.
2. **`Pago.estatus='en_revision'` sin uso**: existe en los choices y en las
   constraints, pero ningún flujo lo asigna. Los pagos del portal viven como
   `ComprobantePago`.
3. **Saldo a favor por pagos en exceso**: hoy solo se registra la diferencia en
   `ConciliacionBancaria.diferencia_ves` (decisión 6 del plan); no se acredita
   ni se descuenta ningún saldo.
4. **Tasa de cambio y tolerancia**: la validación del monto en Bs depende de la
   tasa con la que se registró el pago. Un pago registrado con una tasa errónea
   aparecerá siempre fuera de tolerancia.
5. **`activo_conciliador` en `BancoInstitucional`**: se añadió para que el Banco
   Digital de los Trabajadores exista solo en el conciliador (`activo=False`
   para caja y portal) hasta que el admin lo active. Convive con `activo`; la
   pantalla de administración de bancos aún no expone el nuevo booleano.
6. **Monto en Bs al aprobar comprobantes**: `AdminComprobantesView.patch` creaba
   el `Pago` con `monto_usd * tasa` sin redondear; con una tasa de 4 decimales
   daba más de 2 decimales y fallaba la validación del modelo. Ahora el servicio
   `portal/services.py` redondea a centavos.
7. **Monto del comprobante pendiente**: el conciliador estima su monto en Bs como
   `mensualidad.monto_usd * tasa vigente hoy` (igual que al aprobarlo); no se
   usa el monto declarado por el representante porque `ComprobantePago` no lo
   guarda.

## Conciliador: pago conjunto de hermanos (13/10/2026)

1. **Origen del problema en el portal**: `ComprobantePago` apunta a UNA
   mensualidad y su referencia es única entre comprobantes activos
   (`unique_referencia_comprobante_activo` + ANTIFRAUDE 4 en `portal/views.py`).
   Un representante que paga a dos hijos con una sola transferencia no puede
   subir el mismo comprobante para ambas mensualidades. El conciliador ya
   soporta N operaciones por línea del banco, pero el portal debería permitir
   un comprobante que cubra varias mensualidades del mismo representante
   (relación M2M o "comprobante padre"). No implementado.
2. **Caja con referencias "variantes"**: `Pago.clean` rechaza dos pagos con la
   misma referencia+método+banco, así que cuando caja registra por separado a
   los hermanos termina escribiendo variantes (otros ceros, otros dígitos
   iniciales). Lo correcto es registrarlos en UNA transacción multi-alumno
   (ya soportado por `RegistrarPagoSerializer`). Conviene un aviso en caja.
3. **Lint preexistente**: `src/hooks/useConciliacionSemiauto.js` dispara
   `react-hooks/set-state-in-effect` en `useEffect(() => { fetchLoteAbierto(); })`.
   Existía antes de este cambio; no se tocó.
4. **Copias denormalizadas**: `ConciliacionBancaria` conserva
   `monto_banco_ves`/`monto_sistema_ves`/`diferencia_ves`/`fuera_tolerancia`
   como copia del `MovimientoBancarioConciliado` para no romper consumidores
   (resumen de caja, detalle de lote). La fuente de verdad es el movimiento.

## Dashboard unificado de Cobranza Inteligente (13/10/2026)

1. **"Sin inscripción" no disponible**: la dona "Estado de pagos" muestra Al día /
   Abono parcial / Con deuda a partir de `estado-por-concepto` (mensualidades).
   Ningún endpoint de cobranza devuelve alumnos activos sin inscripción pagada
   junto con las mensualidades del mes; haría falta cruzarlo con `CuotaInscripcion`.
2. **Recordatorios sin desglose por canal**: `dashboard.py::calcular_dashboard`
   agrupa `envios_7_dias` solo por `estado`. `EnvioCobranza.canal` existe, pero no
   se agrega por canal, así que el panel no puede separar WhatsApp de correo.
3. **"Último pago" real**: la tabla muestra `fecha_pago` de la mensualidad del mes
   elegido, no el último pago del estudiante (el endpoint no lo expone).
4. **Doble consulta del mes**: los KPIs y la tabla llaman a `estado-por-concepto`
   por separado porque el `resumen` del listado respeta los filtros de grado y
   búsqueda. Un endpoint de resumen con montos cobrados por mes evitaría la
   segunda llamada (hoy `estado-por-concepto/resumen/` no trae `monto_cobrado`).
5. **Resultados restringidos por rol**: `DashboardInteligenteView` solo responde a
   director/administrador/sistemas; cobranza y cajero ven el dashboard sin las
   secciones "Recordatorios" y "Gestión inteligente".
6. **Lint preexistente**: `useEstadoPorConcepto.js` (`set-state-in-effect`, `_p`/`_ps`
   sin uso) y `MainLayout.jsx` (`set-state-in-effect`). No se tocaron.
7. **`InitialsAvatar` arma clases dinámicas** (`w-${size}`): Tailwind solo genera
   las que aparezcan literales en algún archivo; tamaños poco usados quedan sin estilo.

## Conversación de cobranza, takeover y acción sugerida (13/10/2026)

1. **WhatsApp entrante reutiliza `NotificacionLog`** (`tipo='respuesta_whatsapp'`,
   `estado='recibido'`), sin modelo nuevo ni migraciones: `destinatario` guarda el
   número de ORIGEN y `asunto` el id del proveedor (para descartar reintentos del
   webhook). Si el volumen crece conviene un modelo `MensajeWhatsApp` propio con
   índice por id externo. Twilio se valida con la URL absoluta: detrás
   de un proxy hace falta `SECURE_PROXY_SSL_HEADER`/`USE_X_FORWARDED_HOST` para que
   la firma coincida.
2. **Takeover = pausa con motivo `gestion_humana`**: reutiliza `pausar_ciclo`, así
   que el motor ya no le escribe (no hubo migraciones). Si un ciclo ya estaba en
   pausa por otro motivo (convenio, reclamo), al tomarlo solo se asigna el
   responsable y "devolver al bot" no lo reanuda.
3. **Texto de los mensajes**: `notificaciones/services.py::_log` truncaba a 500
   caracteres; se subió a 4000 (`mensaje` es `TextField`, sin migración). Los
   mensajes viejos siguen cortados. Los envíos en modo sombra no generan texto
   (no se construye el mensaje): la conversación los muestra como aviso.
4. **`proxima_accion`** se recalcula una vez al día (tarea de las 7:30, tras
   evaluar ciclos). En pantalla la acción sugerida se calcula en vivo.
5. **El bot sigue escribiendo aunque el representante responda** hasta que alguien
   toma la conversación: la bandeja lo marca ("Respondió por WhatsApp y nadie le ha
   contestado", +25) y sugiere "Responder". Evaluar si una respuesta debe pausar
   al bot automáticamente.
6. **Título del encabezado** para `/cobranza/inteligente/representantes/:id`:
   `MainLayout` solo resuelve rutas exactas y muestra "Octopus ERP" (igual que
   las demás páginas de detalle).
7. **Lint preexistente**: `src/pages/Horarios.test.jsx` (`waitFor` sin usar).

## WhatsApp entrante: adjuntos, aviso push y configuración desde la app (13/10/2026)

1. **Descarga síncrona**: el webhook descarga el adjunto antes de responder (máx.
   16 MB, timeouts de 10–20 s). Si Meta reintenta por demora, la deduplicación por
   id evita duplicados. Con mucho volumen conviene moverlo a una tarea de Celery.
2. **Tipos permitidos**: imagen (jpeg/png/webp), audio, video mp4/3gpp y PDF. El
   resto deja la nota "[Archivo no permitido: …]". No hay antivirus.
3. **Almacenamiento**: `media/whatsapp_entrante/` con nombre aleatorio. Se sirve
   por `/api/notificaciones/whatsapp/adjuntos/<id>/` (personal de cobranza con
   acceso a la sede). OJO: si en producción el servidor web publica `/media/`
   completo, esa carpeta también queda accesible por URL directa (difícil de
   adivinar, pero pública): conviene excluirla en nginx.
4. **Aviso push**: usa el tipo `mensaje` de las suscripciones del panel. Va al
   responsable del caso; si no hay, a todos los usuarios activos con rol director,
   administrador o cobranza (sin filtrar por sede).
5. **Configuración desde la app**: token de verificación (se genera solo) y App
   Secret de Meta viven en `ConfiguracionNotificaciones` (secreto cifrado). Las
   variables del .env quedan como respaldo. El .env NO se edita desde la app a
   propósito: se lee solo al arrancar, guarda secretos en texto plano y permitir
   escribirlo desde la web abriría la puerta a tomar el servidor.
6. **Lint preexistente**: `src/hooks/useConfiguracionNotificaciones.js`
   (`set-state-in-effect`, línea del `useEffect` de carga). No se tocó.

## Tasa de cambio propia de Cantina (deuda técnica detectada)

1. ~~Cambio de rol sin `accion`~~ y ~~textos "tasa BCV" en Cantina~~: corregidos
   (`editRol` ahora envía `accion: 'cambiar_rol'`). El portal general de representantes
   (`portal/views.py`) sigue mostrando la BCV a propósito.
2. Pendiente: `docs/manual` de otros módulos aún menciona la BCV donde corresponde.
3. **Sincronización**: `tasa_bcv_referencia` se copia al cambiar la tasa; si la BCV cambia
   después, la insignia muestra la BCV actual, no la copia del historial. La fuente `bcv`
   existe en el modelo pero no hay botón para "adoptar la BCV"; solo se guarda `manual`.
4. **Lint preexistente** en `CantinaTarjetas.jsx` y otras páginas de cantina
   (`set-state-in-effect`); no se tocó.
5. **Concurrencia en SQLite**: `select_for_update` no tiene efecto en SQLite (solo PostgreSQL).


## Bandeja de gestión de Cobranza Inteligente (rediseño visual)

1. **Convenios sin nombre del representante**: `GET /api/cobranza/inteligente/convenios/`
   (`_serializar_convenio` en `cobranza/views_gestion.py`) devuelve solo el id del
   representante. La tarjeta muestra "Convenio #id" y un enlace a la conversación;
   para mostrar el nombre habría que añadir `representante_nombre` en el backend.
2. **Etapas duplicadas**: `prioridad.js` define los estados del ciclo
   (`ETAPAS_CICLO`); `Chat.jsx`, `morosos/EtapaCobranza.jsx` y el dashboard
   mantienen sus propias copias de etiquetas/colores. No se unificaron.

## Auditoría de Cantina (Fase 0)

1. **Superusuario sin rol director en el frontend**: el backend deja pasar al
   superusuario (D5), pero `ProtectedRoute` solo mira `user.rol`. Un superusuario
   con otro rol no ve la sección Auditoría en la interfaz. No se tocó
   `ProtectedRoute` porque afecta a todo el panel.
2. **No hay flujo de devolución**: la anulación de venta revierte el cobro y es lo
   único auditable como "devolución" (contrato §4).
3. **Costo histórico**: `ProductoCantina.costo` nace vacío. La rentabilidad solo es
   fiable para ventas registradas después de cargar costos.
4. **Trigger de inmutabilidad**: la migración 0007 solo actúa en PostgreSQL. En
   SQLite (desarrollo) la protección es del modelo y la cadena de hash lo detecta.
5. **IP del evento**: se toma de `X-Forwarded-For` (primer valor) o `REMOTE_ADDR`,
   igual que `portal/views.py`. Es informativa: el cliente puede falsear XFF si el
   proxy no la sobrescribe.
6. **Lint preexistente en cantina** (`react-hooks/set-state-in-effect`):
   `CantinaReportes.jsx:102`, `EstadoCuentaCxc.jsx:83`,
   `RecargasPendientesList.jsx:64`. Detectado por el carril F3; no se tocó.
7. **`TotalesPorMetodo.jsx` solo muestra el total por método**: en el detalle de
   auditoría no se ve el desglose ventas / recargas / abonos que trae el API.
   Habría que darle una prop opcional a ese componente compartido.
8. ~~**Validación de adjuntos por extensión y tamaño**~~ *(Resuelto en Fase 3: ahora se verifica la firma mágica.)*: no se inspecciona el
   contenido real del archivo (firma mágica). Queda para la revisión de
   seguridad de la Fase 3.
9. **Filtro de cajero en cierres**: no hay endpoint de cajeros; el selector se
   llena con los cajeros que aparecen en los resultados (igual que Reportes).
10. **Origen del alumno en "Cargar a cuenta"**: se envía `no_aplica`; si se
    quiere contar como venta manual es un cambio de una línea en el POS.
11. ~~**Ticket PDF sin descuento**~~ *(Resuelto en Fase 3: muestra subtotal, descuento y motivo.)* (`cantina/utils.py::generar_pdf_ticket`): el
    ticket impreso muestra solo el total neto, no el subtotal ni el descuento.
12. ~~**Anulación concurrente**~~ *(Resuelto en Fase 3: la venta se bloquea con `select_for_update` y se re-verifica su estado.)* (`AnularVentaView`, preexistente): la venta no se
    bloquea con `select_for_update`; dos anulaciones simultáneas podrían
    revertir dos veces el saldo de la tarjeta. Prioridad alta para la Fase 3
    (revisión de seguridad).
13. **Descuento del 100 % en cargo a cuenta**: devuelve 400 porque `CargoCantina`
    exige monto > 0. En efectivo o tarjeta, un neto de 0 sí se permite.
14. **Eventos de inventario sobre el producto**: `objeto` es el producto y
    `despues` incluye `movimiento_id`; las salidas por venta no generan evento
    propio (ya quedan en la venta).

## Clientes generales en CxC de Cantina (16/10/2026)

Se agregó `ClienteCantina` (personal/otro) como titular alternativo de cargos y
abonos de CxC (migración `cantina/0009_clientes_cxc`). Deuda técnica detectada:

1. **Titular con dos FK nulables** (`representante` / `cliente`) en `CargoCantina`,
   `AbonoCantina` y `VentaCantina`, con CheckConstraint. Cualquier código nuevo que
   lea `cargo.representante` debe contemplar `None` (el portal y los avisos solo
   consultan por representante, por lo que no ven cargos de clientes).
2. **Avisos automáticos**: hoy no existe aviso automático de CxC; si se crea,
   debe filtrar `recibe_avisos` (`mora_cantina.cuentas_cxc_morosas`) para excluir
   clientes generales.
3. **Búsqueda unificada** (`cxc/buscar/`): hace una consulta extra de clientes
   (el test `test_sin_n_mas_uno` pasó de 4 a 5 consultas). Los ids de representante
   y cliente pueden coincidir: el frontend identifica cuentas por `tipo` + `id`.
4. **Listado de cuentas** (`cxc/cuentas/`): mezcla representantes y clientes en
   memoria (tuplas ligeras) para ordenar por deuda y paginar. Suficiente a escala
   de un colegio; si crece, pasar a una vista SQL o `UNION`.
5. **Saldos en SQLite** salen como `'5'` en vez de `'5.00'` (comportamiento ya
   existente en representantes); en PostgreSQL salen con dos decimales.
6. **Lint preexistente** `react-hooks/set-state-in-effect` en las páginas de
   cantina (patrón de carga con `useEffect`); no se tocó.

## Meta de banco (2026-10-17)

- El seguimiento se calcula desde `cobranza.Pago.monto_usd`, que ya es el snapshot
  contable. No debe reconstruirse aplicando una tasa BCV posterior ni recorrer
  cuotas/distribuciones, porque una operación puede tener varios conceptos.

## Módulo sitio institucional eliminado (2026-10-17)

Módulo sitio institucional eliminado, incluidas sus tablas `sitio_*` (migración de limpieza en secretaria).

## Auditoría del portal de representantes (2026-10-21)

Incidentes disciplinarios: confirmado que el representante NO los ve (el portal
no tiene pantalla ni endpoint de incidentes; `AdminJWTAuthentication` rechaza el
token del portal en `/api/academico/incidentes/`). Fijado con
`portal.tests.PortalSinIncidentesDisciplinariosTests`. Ya corregido en esta
auditoría: estado y motivo de rechazo de comprobantes visibles en el inicio,
elección de qué mensualidad se paga, fechas sin desfase de zona horaria
(`portal/utils/fechas.js`), montos siempre en `REF.` con formato es-VE.

Deuda técnica detectada (solo anotada, no implementada):

1. **Abonos parciales**: `MensualidadSerializer.monto_total` y
   `total_deuda_usd` del dashboard usan `monto_usd` completo e ignoran
   `monto_pagado`. Tras un abono parcial el portal muestra la mensualidad
   completa como deuda. El campo `saldo` existe pero nadie lo usa. Corregirlo
   toca el cálculo financiero (recargos/descuentos sobre saldo o sobre monto):
   decidir con cobranza antes de cambiarlo.
2. **Un comprobante por mensualidad**: si una familia paga varios meses (o
   varios hijos) en una sola transferencia, no puede reportarlo desde el
   portal: el antifraude por hash de archivo y por referencia bloquea el
   segundo envío. Hoy el modal lo explica y deriva a administración. Requiere
   un comprobante con N mensualidades (cambio de modelo).
3. **`ultimos_pagos` sin `alumno_id`**: `PagoHistorialSerializer` no expone el
   alumno; el inicio filtraba por hijo con un campo inexistente y la lista
   quedaba vacía con varios hijos. Se resolvió mostrando los pagos de la familia;
   si se quiere filtrar por hijo, exponer el alumno (titular y hermanos de pago
   conjunto vía `pagos_de_alumno`).
4. **Lista de hijos vía `dashboard/`**: Historial, Mensajes, Rendimiento, Plan y
   Cantina llaman al dashboard completo (deuda, recargos, tasa) solo para obtener
   la lista de alumnos. Conviene un endpoint liviano `portal/alumnos/` o cachear
   la lista en `AlumnoActivoContext`.
5. **Observaciones del comprobante**: el portal ahora muestra
   `ComprobantePago.observaciones` al representante cuando el comprobante es
   rechazado (el prompt del panel ya dice "motivo del rechazo para el
   representante"). Si el panel agrega notas internas, deben ir en otro campo.
6. **Prompt de notificaciones** (`NotificacionesModal`, `bottom-[70px]`) puede
   tapar el botón fijo "Reportar un pago" en móvil hasta que se descarta.
7. **Refresh del panel en el portal**: `context/AuthContext.jsx` (panel
   administrativo) envuelve toda la app y en cada carga hace
   `POST /api/token/refresh/`; en el portal responde 401 y deja un error en la
   consola del representante en todas las páginas. No afecta el portal (usa
   `portal_token`), pero conviene no montar `AuthProvider` bajo `/portal`.
   Visto en la auditoría con Playwright (360/768/1366/1920): sin desborde
   horizontal, sin controles cortados, sin `$` sueltos ni texto de incidentes,
   y el botón "Enviar comprobante" visible en 360×640.

## Recordatorios de cobranza por el portal — pospuesto (2026-10-29)

Se excluyó del flujo de revisión de comprobantes el canal "Portal" (push
gratuito + aviso en la bandeja del portal) para las reglas de Cobranza
Inteligente. Queda pendiente hasta corregir los fallos de la lista de morosos
de Cobranza Inteligente; montar el canal sobre esa lista multiplicaría avisos
erróneos a representantes al día.

1. **Canal `portal` en `ReglaCobranza.CANALES`**: agregar la opción y su
   rama en `cobranza/motor.py::_canales_permitidos` / `procesar_envio`
   (hoy solo `whatsapp`, `email`, `ambos`, `interno`).
2. **Copia en la bandeja**: todo envío con destinatario `representante`
   podría crear además un `portal.AvisoPortal` (costo cero), así el aviso
   queda visible aunque el representante no haya activado push.
3. **Textos de `_ASUNTOS` / `_INTROS` fijos en código**: deberían leerse de
   `notificaciones.PlantillaAviso` (misma tabla de las plantillas de
   comprobantes) para que el colegio los personalice.
4. **Reglas por defecto**: evaluar mover las preventivas (`-5`, `-1`, `0`) a
   canal `portal` para abaratar el envío; WhatsApp solo en etapa prioritaria.

## Revisión de comprobantes del portal (2026-10-29)

Desde este cambio el representante solo sube el archivo y el revisor del
colegio transcribe referencia, banco, método, fecha, monto y moneda. Deuda
detectada (solo anotada):

1. **Conciliación semiautomática no ve los comprobantes nuevos**:
   `cobranza/conciliacion_semiauto.py` (~l. 251) filtra los pendientes por
   `banco_receptor_id`; los comprobantes nuevos llegan sin banco hasta que se
   revisan, así que no aparecen como candidatos de conciliación.
2. **Aprobación por conciliación usa el flujo viejo**: `aprobar_comprobante`
   sin `datos_pago` acredita el monto nominal con la última tasa y no crea
   `AvisoPortal`.
3. **Excedente sin saldo a favor**: si el monto recibido supera el saldo, se
   aplica solo el saldo; el excedente queda en observaciones y advertencia.
4. **Sin recargo ni descuento**: la aprobación desde el portal no aplica
   `resolver_recargo` / `resolver_descuento` como sí hace la caja.
5. **Punto de venta no admitido en la revisión**: `Pago` exige número de lote;
   el formulario no lo pide y el backend devuelve 400.
6. **Precisión de tasa**: `Pago.save()` redondea `tasa_aplicada` a 2
   decimales; el comprobante guarda 4.
7. **Sin filtro por sede** en `AdminComprobantesView` y las vistas nuevas de
   revisión (la conciliación sí usa `filtrar_por_sede`).
8. **Código muerto**: `_METODOS_CON_REFERENCIA_OBLIGATORIA` en
   `portal/views.py` y `verificarReferencia` en `portal/api/portal.service.js`.
9. **Avisos con montos nominales**: `portal/tasks.notificar_comprobante_subido`
   y `task_notificar_mora_programada` informan el monto nominal, no el saldo
   real tras abonos parciales.
10. **Cantina**: `RecargarTarjetaModal.jsx` sigue pidiendo referencia, banco y
    método al representante; no se le aplicó la misma decisión.
11. **Dos contadores de no leídos en el portal**: la campana (`AvisoPortal`) y
    `avisosSinLeer` de `usePortalHeroExtra` (circulares).
12. **Frontend**: no hay `Input`/`Select`/`Tabs` comunes en `components/ui`
    (estilos de input y pestañas copiados); `METODOS_PAGO` duplica
    `Pago.METODOS`; `TablaScroll` trae `-mx-4 px-4` fijo; `DecimalInput` no
    acepta `id`/`aria-invalid`; `NotificacionesModal` usa `fixed` propio;
    192 avisos previos de `react-hooks/set-state-in-effect` en otros archivos.
13. **Tests de cobranza que ya fallaban en `main`** (no relacionados): 10 en
    `test_descuento_integracion`, `test_descuento_pago`, `test_metas_banco`,
    `DesgloseConceptosTest` y `DobleAbonoSucesivoTest`.

## Comprobantes del portal procesados en caja — v2 (2026-10-29)

Aprobar un comprobante = registrar el pago en caja (`POST
cobranza/registrar-pago/` con `comprobante_portal_id`). Con esto quedan
resueltos los puntos 1 a 6 de la sección anterior (conciliación sin banco,
aprobación legada, excedente, recargo/descuento, punto de venta y precisión de
tasa). Deuda nueva (solo anotada):

1. **Saldo a favor**: lo pagado de más se registra como excedente
   (`Pago.excedente_usd/ves`) y no se acredita a deudas futuras.
2. **Excedente por operación, no por línea**: igual que el vuelto, vive solo
   en el primer `Pago` de la operación; un reporte por método o banco no sabe
   de qué línea salió.
3. **Monto estimado en conciliación**: los comprobantes por procesar se
   emparejan con saldo de la mensualidad × tasa de la fecha de subida; si el
   representante pagó varias mensualidades con una transferencia, no coincide.
4. **Retorno al conciliador**: el estado de cuenta cargado se guarda en
   `sessionStorage` al ir a caja; si el navegador no lo permite (o es muy
   grande) hay que volver a cargarlo.
5. **Preselección en caja**: si la mensualidad del comprobante ya no está
   pendiente (pagada por otra vía), la caja no la marca y el cajero elige.
6. **Adjunto retroactivo de caja** (`CobranzaStep2.jsx`): el uploader está
   dentro del encabezado del bloque "Pago retroactivo" y se ve aunque el modo
   esté apagado (anterior a este cambio).
7. **Un test de notificaciones llama a la API real de Meta** (log
   `Error Meta -> +58…: HTTP 400`): falta mockear el envío de WhatsApp.

## Ajuste manual de montos de mensualidades (2026-11-02)

1. **`ActualizarCuotaInscripcionView` no valida el monto**: convierte con
   `Decimal(str(monto))` igual que hacía `ActualizarMensualidadesView` antes de
   exigir un monto mayor a 0. Un texto inválido da 500, y no se revisó si un 0
   ahí también salda la cuota sin pago.
2. **Devolver una mensualidad saldada a impaga no reabre su ciclo de Cobranza
   Inteligente**: `sincronizar_ciclo_cobranza_inteligente` solo crea el ciclo al
   crear la fila. Afecta a correcciones manuales como la de la alumna 776.
3. **`depurar_mensualidades_fuera_de_periodo` no cuenta mensualidades**: devuelve
   el total de `QuerySet.delete()`, que incluye filas borradas en cascada. Reportó
   4 al eliminar una sola en la alumna 776; no se identificó cuáles eran las otras 3.
4. **6 tests de `cobranza` ya fallan sin relación con este cambio** (mismos fallos
   con el `views.py` de `main`): `PantallaDeCobroAdminTest` (2), `DesgloseReciboTest`
   (1), `DesgloseConceptosTest` (2) y `DobleAbonoSucesivoTest` (1).

## Auditoría de saldos vencidos, cobro por WhatsApp y portal (2026-11-02)

1. **"Hoy" no se calcula igual en todo el sistema**: `item_deuda` y el cobro por
   WhatsApp usan `timezone.localdate()`, pero `cobranza/mora.py::_hoy`,
   `ListaMorososView`, el dashboard del portal y `MensualidadSerializer` usan
   `date.today()`. En un servidor sin la zona de Caracas, cerca de medianoche,
   pueden diferir en un día.
2. **El cobro por WhatsApp solo incluye cargos especiales que bloquean
   inscripción**, mientras el portal muestra todos los impagos. Un cargo no
   bloqueante (p. ej. un paseo) aparece en el portal y no en el mensaje: es
   intencional (no genera mora), pero el total del portal puede ser mayor.
3. **Tres criterios para "proyecto de inversión"**: `_condicion_mora` usa
   `bloquea_inscripcion`, `annotate_mora_detalle` filtra por la semilla
   "Proyecto de Inversión" y el portal toma todos los cargos especiales.
4. **`item_deuda` sobre deudas de `AplicacionPago`** (recibos, serializers,
   motor) lee `tipo_concepto` y `alumno` por cada deuda vía GenericForeignKey:
   posible N+1 en recibos con muchos conceptos.
5. **Código muerto de recargas del portal**: el portal ya no ofrece recargar la
   tarjeta de cantina (decisión de producto), pero quedan
   `src/portal/components/RecargarTarjetaModal.jsx`, la ruta
   `cantina/recargar/` en `portal.service.js` y el endpoint de recarga en
   `portal/views.py`.
6. **El hero del portal** (`WidgetHeroPortal`) toma la primera mensualidad
   vencida: ahora que la cuota del mes que aún no vence pasa a próximos
   vencimientos, entre el día 1 y el vencimiento el hero no la destaca.
7. **El e2e `portal-finanzas-cantina.spec.js` responde `{}` con 200 a cualquier
   ruta no mockeada**, lo que puede ocultar llamadas rotas, y no revisa errores
   de consola.

## Tasa personalizada de Cantina (2026-11-13)

1. **La infraestructura quedó parcialmente dormida**: el modelo append-only
   `cantina.TasaCantina`, su migración y el permiso
   `PerfilUsuario.puede_gestionar_tasa_cantina` permanecieron en el esquema,
   pero el endpoint de escritura fue retirado y `tasa_cantina_activa()` pasó a
   ignorar el historial propio para usar siempre `cobranza.TasaCambio`. Esta
   divergencia entre esquema y comportamiento hizo que pareciera existir una
   capacidad que ya no estaba disponible. La reactivación debe conservar una
   única función como fuente de verdad y pruebas que cubran ambos modos.
2. **El permiso delegado no forma parte del JWT administrativo**: el token solo
   contiene identidad y rol. Para no duplicar autorización en el cliente, la
   interfaz de Cantina debe usar el indicador `puede_gestionar` devuelto por el
   endpoint de tasa, mientras el backend mantiene la validación autoritativa.
   Si otras pantallas necesitan este permiso en el futuro, conviene definir un
   contrato común de capacidades en vez de seguir agregando claims al token.

## Fase 0 de Control de Estudios: seguridad por sede (2026-11-16)

1. **`Lapso` no pertenece a una sede**: el modelo conserva
   `periodo_escolar` como texto global. En Fase 0 se restringieron sus
   endpoints por capacidad, pero el aislamiento estructural requiere la
   normalización de periodo/sede prevista para la Fase 3.
2. **Relaciones académicas con `sede=NULL`**: existen campos nullable por
   compatibilidad con datos legados (`Materia`, `Alumno` y otros). En
   instalaciones multi-sede el nuevo scope es fail-closed; antes de hacer los
   campos obligatorios se necesita un reporte y reconciliación de filas
   ambiguas, también dentro de la Fase 3.
3. **`PermisoSede` no enumera `coordinador`**: el perfil global sí admite ese
   rol, pero las opciones del permiso por sede no. Django puede conservar el
   valor existente a nivel de base de datos, aunque formularios y validaciones
   de modelo no lo representan correctamente. Resolverlo exige una migración
   de esquema/datos y queda fuera de Fase 0.

## Fase 1 de Control de Estudios: motor canónico (2026-11-17)

1. **La compatibilidad legacy sigue siendo un adaptador, no una conversión
   destructiva**: `Nota` se conserva y queda detrás de
   `academico.calificaciones`. Los pares donde ya coexistían ambas fuentes se
   dejan sin autoridad hasta ejecutar `reconciliar_calificaciones`; esto evita
   escoger silenciosamente datos potencialmente contradictorios.
2. **La agregación canónica puede producir N+1 en reportes amplios**:
   `calcular_calificaciones_seccion` prioriza hoy un contrato único y correcto,
   pero calcula alumno por alumno. Conviene perfilar con matrículas reales y
   preparar una variante por lote antes de aumentar el volumen de reportes.
3. **Permanece el calculador histórico de detalle de planes**:
   `services.calcular_plan_notas` todavía arma bloques para la UI docente; el
   endpoint reemplaza su total por el resultado canónico. Debe eliminarse esa
   segunda suma cuando el contrato de desglose canónico cubra toda la edición.
4. **Los aportes globales dependen del presupuesto configurado**: ahora solo
   participan planes cuyo motor activo es `plan` y la API impide superar 20,
   pero los datos históricos importados deben revisarse con
   `auditar_calificaciones` antes de habilitarlos.

## Fase 2 de Control de Estudios: planes seguros y cierre (2026-11-17)

1. **`Lapso` continúa siendo global**: mientras no exista la relación
   normalizada con periodo y sede prevista para la Fase 3, el cierre se bloquea
   en instalaciones multi-sede cuando el actor no cubre todas las sedes activas
   o existen materias activas sin sede. Es una protección fail-closed, no el
   modelo multi-sede definitivo.
2. **Costo del checklist y del snapshot**: el cierre calcula resultados y
   boletines alumno por alumno mediante el servicio canónico. La corrección y
   reproducibilidad tienen prioridad en esta fase, pero debe perfilarse y
   convertirse a consultas por lote antes de cierres con matrículas grandes.
3. **Lint heredado del portal docente**: los archivos
   `PlanEvaluacionPanel.jsx` y `useDocentePlanEvaluacion.js` conservan avisos de
   `react-refresh/only-export-components` y
   `react-hooks/set-state-in-effect` anteriores a esta fase. Las pruebas,
   build y E2E focalizados pasan; corregir esos patrones requiere un refactor
   separado para no mezclar alcance.

## Fase 3 de Control de Estudios: contexto académico multi-sede (2026-11-20)

1. **La base actual no permite reconciliación automática**: no existe ninguna
   `Sede`, mientras 126 materias, 6 lapsos, 375 inscripciones y 15
   configuraciones de grado conservan solo contexto legado. La migración no
   inventa una sede: deja las relaciones normalizadas en `NULL` y registra 507
   incidencias para resolución explícita mediante
   `auditar_contexto_academico`.
2. **Transición con dual-write**: los campos de texto históricos permanecen
   durante la adopción de `PeriodoEscolar` y `GradoSeccion`. Deben retirarse en
   una migración posterior, únicamente cuando el reporte de pendientes llegue
   a cero y todos los consumidores usen IDs normalizados.
3. **Lint focal heredado**: los hooks y páginas académicas aún disparan reglas
   `react-hooks/set-state-in-effect`. La compilación, las pruebas unitarias
   focalizadas y los escenarios responsive pasan; corregir el patrón exige un
   refactor de estado separado.
4. **Fallo global ajeno al módulo académico**: la suite completa del frontend
   tiene una expectativa desactualizada en
   `GestionQrPanel.test.jsx`: el payload real de Cantina incluye ahora
   `client_request_id`. No se modificó por estar fuera del alcance de Fase 3;
   el build sí finaliza correctamente.

## Fase 4 Control de Estudios — Asistencia robusta (2026-11-20)

- **Media — administración del calendario lectivo:** las excepciones lectivas/no
  lectivas ya tienen modelo y administración Django, pero todavía no existe una
  pantalla dedicada en el panel React para mantenerlas. No bloquea el registro
  ni los reportes; requiere acceso al admin hasta que se planifique esa UI.
- **Media — verificación de concurrencia en SQLite:** el desarrollo local usa
  SQLite, cuyo bloqueo no reproduce exactamente `SELECT FOR UPDATE`. La lógica
  está protegida por constraint y transacción, pero la prueba de dos conexiones
  simultáneas debe repetirse sobre PostgreSQL en staging antes de producción.
- **Baja — lint histórico global:** `npm run lint -- --quiet` reporta 174 errores
  preexistentes en módulos ajenos a asistencia (principalmente
  `react-hooks/set-state-in-effect`, Fast Refresh e imports sin uso). Los archivos
  modificados por esta fase pasan ESLint de forma aislada; no se corrigió deuda
  fuera de alcance.

## Cantina CxC — fuente de tasa en prueba heredada (2026-11-22)

- **Baja — expectativa desalineada:**
  `AbonoEnBolivaresTasaBcvTests.test_abono_en_bolivares_convierte_con_la_tasa_bcv`
  crea una `TasaCantina` manual de 99, pero espera que el abono use la tasa BCV
  de 40. La implementación vigente de `tasa_cantina_activa` prioriza esa tasa
  manual. No se cambió la precedencia ni el test porque el pago CxC con tarjeta
  prepago debe quedar aislado y no alterar los demás métodos; conviene decidir
  explícitamente cuál fuente debe dominar y alinear contrato, código y prueba.

## Cobranza — trazabilidad histórica de aplicaciones (2026-11-23)

- **Alta — pagos anteriores a `AplicacionPago`:** algunas operaciones antiguas
  solo conservan el `Pago` y relaciones M2M con las deudas. El M2M demuestra
  participación, pero no cuánto dinero correspondía a cada mensualidad o cuota;
  por seguridad `sincronizar_aplicaciones_pagos` las reporta como `REVISAR` y no
  inventa una distribución. La regularización requiere evidencia bancaria y
  revisión humana, especialmente si una operación cubrió varias deudas.
- **Media — notificaciones sin FK contable:** `NotificacionLog` no conserva de
  forma uniforme `pago_id`, `operacion_uuid` o `factura_id`. Un WhatsApp enviado
  sirve como evidencia adicional, pero no permite enlazar inequívocamente el
  mensaje con la distribución del pago. Una migración futura debería agregar
  esa referencia para auditoría punta a punta.

## Fase 7 de Control de Estudios — QA integral (2026-11-24)

- **Media — migraciones académicas sin ensayo representativo en PostgreSQL:**
  la cadena completa y las pruebas unitarias migran correctamente una base de
  prueba vacía, pero todavía falta restaurar un respaldo anonimizado en una
  instancia temporal de PostgreSQL, ejecutar `0021`–`0027`, auditar incidencias,
  comprobar checksums/conteos y ensayar rollback/reaplicación. SQLite no valida
  de forma equivalente constraints ni concurrencia.
- **Media — costo N+1 en cierres y reportes canónicos:** el checklist y el
  snapshot ya aíslan el período correcto, pero calculan materia/alumno mediante
  consultas repetidas. Falta fijar un presupuesto con `assertNumQueries` para
  matrículas representativas antes de cierres masivos.
- **Media — lint global no está en verde:** ESLint reporta 82 errores con la
  regla `react-hooks/set-state-in-effect`, incluidos flujos académicos y de los
  portales, además de módulos ajenos. El build y las pruebas focales pasan; la
  corrección requiere un refactor deliberado de carga/estado y no debe hacerse
  desactivando la regla.
- **Media — falta contrato integrado panel/portal/PDF:** existen pruebas del
  motor canónico, del panel y de la tabla del PDF, pero no un escenario único
  que persista la misma captura y compare definitiva/aprobación entre panel,
  portal de representante, boletín PDF y reportes.
- **Baja — escala legacy protegida principalmente en API:** `Nota` valida 0–20
  en serializers/servicios, pero no tiene un `CheckConstraint` equivalente en
  base de datos; importadores o escrituras internas podrían eludir el rango.

# PLANES DE EVALUACIÓN — DEUDA TÉCNICA DETECTADA (2026-11-23)

- El lint focalizado sigue reportando `react-hooks/set-state-in-effect` en
  `PlanEvaluacionPanel.jsx` y `DocenteMateriaDetalle.jsx`. Son sincronizaciones
  de estado preexistentes y no bloquean el build ni el guardado de planes, pero
  conviene refactorizarlas en una tarea separada para evitar renders en cascada.

## Recordatorios WhatsApp de Cantina/Librería (2026-12-03)

- **Media — referencia polimórfica del titular en el log:** `NotificacionLog`
  no tiene campos dedicados para `ClienteCantina` ni para distinguir un
  representante de un cliente general. El recordatorio CxC conserva por ahora
  la clave estable `tipo:id` en `asunto`; una evolución futura debería agregar
  campos estructurados (`titular_tipo`, `titular_id`) e índices para consultas
  históricas y auditoría.
- **Baja — confirmación real de entrega:** el modo manual registra que se abrió
  `wa.me`, no que WhatsApp entregó o leyó el mensaje. Confirmar entrega exige
  migrar este flujo al proveedor Meta/Twilio y procesar sus webhooks de estado.

## Conciliador bancario detallado y exportación para libros de banco (2026-12-14)

- **Opcional / auditoría — snapshot histórico JSON de `detalle_concepto` al conciliar:**
  por decisión de alcance no se agregó migración de base de datos en esta primera
  versión; `cobranza/conciliacion_detalle.py` resuelve el concepto en vivo desde
  `AplicacionPago`, relaciones M2M explícitas, `ClasificacionPagoManual` y `Pago.concepto`.
  Si más adelante se requiere congelar exactamente el desglose mostrado al momento de
  conciliar (aunque luego cambien cuotas o clasificaciones manuales), conviene guardar
  un campo JSON opcional (`ConciliacionBancaria.detalle_snapshot`) en una fase posterior.
- **Media — pagos históricos sin `AplicacionPago` ni M2M enlazados:** los pagos
  antiguos que solo cuentan con `ClasificacionPagoManual` o `Pago.concepto` quedan
  marcados con confianza media/baja y `requiere_revision` cuando falta el período
  (sin inferir el mes desde `fecha_pago`). La solución definitiva sigue siendo que
  todo cobro nuevo registre `AplicacionPago`.
- **Baja — consumo de `detalle_concepto` en `Reportes > Conciliación`:** los endpoints
  de conciliación y lotes ya exponen `detalle_concepto`, `concepto_resumen`,
  `periodo_resumen` y `confianza_concepto`, pero la pestaña histórica de Reportes aún
  muestra las columnas anteriores. Puede extenderse en una iteración aparte si Finanzas
  lo solicita.
