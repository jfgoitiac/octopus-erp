# Estado de Ejecución — Consejo de Evaluación Digital

**Última actualización:** 2026-11-30  
**Rama:** `consejo_evaluacion_digital_implementation` (implementación organizada en commits; pendiente merge y validación de staging)  
**Estado global:** **REMEDIACIÓN DE AUDITORÍA Y SIGN-OFF COMPLETADOS (`AUD-01`–`AUD-11` y `SIGN-01`–`SIGN-04` cerrados y verificados; pendiente únicamente staging PostgreSQL + variables de entorno de producción `AUD-12` antes de deploy)**  

---

## Remediación de Auditoría Independiente y Sign-Off Final (2026-11-30)

| Hallazgo | Severidad | Estado | Evidencia de corrección |
|---|---|---|---|
| **AUD-01** | CRÍTICO | **Cerrado** | `collaboration.py`: `doble_confirmacion` exige dos usuarios distintos (`docente_id != gestor_id`), `is_superuser` no sustituye al docente titular, y rechaza `409 APROBACION_DUPLICADA`. Probado en `test_aud01_*`. |
| **AUD-02** | ALTO | **Cerrado** | `views_colaboracion.py`: `estado_estudiante` en `/sync/` usa `obtener_respuesta_idempotente` / `registrar_respuesta_idempotente` atómicamente (`duplicado` / `IDEMPOTENCY_CONFLICT`). Probado en `test_aud02_*`. |
| **AUD-03 / SIGN-01 / SIGN-02** | ALTO | **Cerrado** | `academico/views.py` (`BoletinView`) y `academico/services.py` (`construir_snapshot_cierre`) integran ajustes publicados de consejos cerrados sin alterar `academico.Nota` y capturan únicamente `ImportError` (sin `except Exception` silencioso). `closing.py` (`reabrir_consejo_excepcional`) bloquea reapertura con `409 LAPSO_CERRADO_BLOQUEA_REAPERTURA` si existe `CierreLapso` activo y revoca `GradeAdjustment.publicado` atómicamente al reabrir. Probado en `test_aud03_*` y `test_sign01_*`. |
| **AUD-04** | ALTO | **Cerrado** | `consejoOfflineStore.js` + `ConsejoEvaluacion.jsx` + `DocenteConsejoEvaluacion.jsx` persisten e hidratan el índice de consejos tras `page.reload()` offline real. Probado en Playwright `f6`. |
| **AUD-05 / SIGN-03 / SIGN-04** | ALTO / MEDIO | **Cerrado** | Eliminado todo fallback de sede `'0'`/`'1'` (incl. `MatrizConsejo.jsx`, que rechaza encolar si falta `sede`); añadido panel explícito de resolución de conflictos (`Reintentar sobre versión actual` / `Descartar cambio local`); `AuthContext.jsx` verifica pendientes offline (`contarPendientesOfflineUsuario`) y pide confirmación explícita antes de purgar IndexedDB en `logout()` (respetado por `MainLayout.jsx` y `DocenteLayout.jsx`), además de purgar en `octopus:session-cleared`. |
| **AUD-06** | ALTO | **Cerrado** | `views.py` valida scoping relacional estricto `sede -> periodo -> grado -> lapso` antes de crear consejos. Probado en `test_aud06_*`. |
| **AUD-07** | MEDIO | **Cerrado** | `permissions.py` restringe docentes a `CouncilParticipant` + `materias_autorizadas` (y en borrador por `grado_id`, nunca texto libre entre períodos). Probado en `test_aud07_*`. |
| **AUD-08** | MEDIO | **Cerrado** | Modal "Configurar reglas" en `ConsejoEvaluacion.jsx` + acceso visible "Consejo" en `DocenteLayout.jsx` y `DesktopRail.jsx`. |
| **AUD-09** | MEDIO | **Cerrado (UI/Offline)** | `consejo-evaluacion-f6.spec.js` ejecuta `page.reload()` real sin red y flujo real de `VERSION_CONFLICT`. *(Nota: E2E contra Django + PostgreSQL real queda como paso de staging previo a producción).* |
| **AUD-10** | MEDIO | **Cerrado** | ESLint acotado a los 10 archivos nuevos/propios del módulo: **0 errores, 0 advertencias**. |
| **AUD-11** | MEDIO | **Cerrado** | `GET /acta/?formato=pdf` ya no muta (`409 ACTA_NO_GENERADA` si falta generar); `generar_pdf_acta` usa `transaction.atomic()` + `select_for_update()`. Probado en `test_aud03_y_aud11_*`. |
| **AUD-12** | BAJO | **Entorno** | Warnings de `check --deploy` corresponden a variables de entorno de desarrollo (`DEBUG=True`, `SECRET_KEY`, SSL/HSTS) que se configuran en el VPS de producción. |

---

## Resumen de Gates F0–F8

| Fase | Gate | Evidencia ejecutada |
|---|---|---|
| **F0** | **VALIDADO** | Auditoría completa backend/frontend; línea base ejecutada (`academico` 170/177 con 7 fallos legacy preexistentes; `Vitest` 270/271 con 1 fallo preexistente en cantina); ADR-001 a ADR-007 aprobados. |
| **F1** | **VALIDADO** | App `consejo_evaluacion` + migración `0001_initial` aplicada limpia; 3/3 tests F1 OK (configuración versionada/congelada, aislamiento multi-sede fail-closed, concurrencia optimista, idempotencia y máquinas de estado). |
| **F2** | **VALIDADO** | `preparation.py` + endpoints `/preparacion/`, `/preparar/`, `/participantes/`; `ConsejoEvaluacion.jsx`; 2/2 tests backend F2 + 2/2 tests Vitest OK. |
| **F3** | **VALIDADO** | `views_matriz.py` + `MatrizConsejo.jsx` + `FichaEstudianteDrawer.jsx`; 1/1 test backend F3 + **Playwright 4/4 viewports** (`360×640`, `768×1024`, `1366×768`, `1920×1080`) OK sin desborde horizontal ni errores de consola. |
| **F4** | **VALIDADO** | `optimization_engine.py` puro determinista en `Decimal` + `/simular/` + Simulador en Ficha; 7/7 tests unitarios/propiedades/sin-mutación OK. |
| **F5** | **VALIDADO** | `collaboration.py` + `views_colaboracion.py` + `DocenteConsejoEvaluacion.jsx` (`/portal-docente/consejo-evaluacion`); 2/2 tests backend F5 (permisos negativos, políticas `docente_requerido`/`doble_confirmacion`, bloqueo, eventos delta) + **Playwright 2 contextos independientes** en laptop y `360×640` OK. |
| **F6** | **VALIDADO** | `/sync/` batch idempotente + `consejoOfflineStore.js` (IndexedDB aislado por `userId:sedeId`, sin tokens JWT, TTL 24h y purga); 1/1 test backend `test_f6_sync` + Playwright F6 offline/outbox/reconnect OK. |
| **F7** | **VALIDADO** | `closing.py` + `views_cierre.py` + controles UI en `ConsejoEvaluacion.jsx`; 2/2 tests backend `test_f7_cierre` (previsualización, cierre atómico, rollback ante fallo, idempotencia, acta PDF ReportLab `%PDF`, consistencia de boletines, reapertura auditada). |
| **F8** | **VALIDADO** | Cierre final: **61/61 tests backend** (`63.527s`), ESLint acotado sin errores ni advertencias, **5/5 Vitest**, build Vite + PWA (`2.29s`) y **12/12 Playwright** en los cuatro viewports (`30.7s`). Remediaciones AUD-01–AUD-11 y hallazgos de sign-off cerrados. |

---

## Revisión de Seguridad y Operación (A8 — Gate F8)

- **Autorización servidor:** Todos los endpoints verifican `IsConsejoRead` / `IsConsejoGestion`, scoping multi-sede fail-closed (`sede_permitida`, `consejos_queryset_para`) y ownership por materia (`puede_editar_materia_en_consejo`).
- **Inmutabilidad de origen:** `academico.Nota` y `academico.NotaItemEvaluacion` jamás se modifican; las notas originales se congelan en `GradeSnapshot` y los ajustes viven en `GradeAdjustment` con `HistoricalRecords` + `CouncilAuditLog` + `usuarios.LogAuditoria`.
- **Seguridad offline:** `consejoOfflineStore.js` nunca almacena tokens JWT/refresh, aísla por `userId:sedeId`, aplica TTL de 24h y expone `purgarDatosUsuarioOffline(userId)`. El cierre oficial exige conexión y confirmación del servidor.
- **Cierre del sign-off:** la reapertura se bloquea mientras exista un `CierreLapso` vigente; una reapertura coordinada revoca ajustes publicados de forma atómica. La integración de boletines ya no oculta errores inesperados. El logout advierte antes de descartar operaciones offline pendientes y no se admiten fallbacks de sede.
- **Plan de rollback sin pérdida:** Todas las tablas son nuevas (`consejo_evaluacion_*`), sin migraciones destructivas sobre `academico` ni `secretaria`. Desactivar la ruta en frontend o revertir la migración `consejo_evaluacion` deja intactas todas las calificaciones existentes.
- **Limitaciones documentadas:**
  - Los subagentes remotos de auditoría inicial fallaron por DNS de OAuth, por lo que A0 ejecutó los roles especializados con trazabilidad completa en estos documentos.
  - La skill/CLI `impeccable` no estaba instalada; se aplicó la alternativa autorizada en ADR-005 (`DESIGN.md`, `CLAUDE.md` Estándar Responsive, `.impeccable/config.json` y Playwright multi-viewport).
  - La sincronización colaborativa F5 opera sobre WSGI + Redis-ready delta sync (`desde_secuencia`) según ADR-007, sin alterar el servidor WSGI de producción.
