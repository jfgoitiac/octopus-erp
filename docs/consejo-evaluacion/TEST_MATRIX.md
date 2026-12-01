# Matriz de Pruebas y Verificación — Consejo de Evaluación Digital

---

## 1. Línea base de pruebas existentes (F0)

| Suite | Ubicación | Comando | Resultado F0 | Observaciones |
|---|---|---|---|---|
| Backend `academico` | `octopus-api/academico/test*.py` | `python manage.py test academico` | **170/177 OK** | 6 fallos + 1 error **preexistentes** en tests legacy de `Horarios` y `MateriaDocenteAsignacionTests`. 0 fallos en calificaciones, permisos, multisede y cierre de lapso. |
| Frontend Unit (Vitest) | `octopus-frontend/src/**/*.test.jsx` | `npx vitest run --configLoader native` | **270/271 OK** | 1 fallo **preexistente** en `cantina/tarjetas/GestionQrPanel.test.jsx`. 100 % verde en tests académicos. |

---

## 2. Matriz de pruebas del módulo Consejo de Evaluación Digital (F1–F8)

| ID | Fase | Suite / Archivo | Escenario verificado | Estado |
|---|---|---|---|---|
| T-F1-01 | F1 | `consejo_evaluacion/tests.py` | Aislamiento multi-sede fail-closed, roles, creación/validación de configuración versionada e inmutabilidad PATCH | **validado** |
| T-F1-02 | F1 | `consejo_evaluacion/tests.py` | Congelamiento de `configuracion_snapshot`, concurrencia optimista (`409 VERSION_CONFLICT`), idempotencia (`201` / `409 IDEMPOTENCY_CONFLICT`) | **validado** |
| T-F1-03 | F1 | `consejo_evaluacion/tests.py` | Máquinas de estado de Consejo, Estudiante y Propuesta (incl. política de reapertura) | **validado** |
| T-F2-01 | F2 | `consejo_evaluacion/test_f2_preparacion.py` | Bloqueo ante notas faltantes/inconsistencias y override excepcional solo si política lo autoriza + justificación auditada | **validado** |
| T-F2-02 | F2 | `consejo_evaluacion/test_f2_preparacion.py` | Snapshot consistente de notas originales, orden configurable (`promedio_asc`) y concurrencia optimista | **validado** |
| T-F2-03 | F2 | `src/pages/ConsejoEvaluacion.test.jsx` | Panel de preparación: estado incompleto bloqueado vs. completo habilitado (2/2 Vitest) | **validado** |
| T-F3-01 | F3 | `consejo_evaluacion/test_f3_matriz.py` | Endpoints `/matriz/`, `/ficha/`, `/estudiantes/<id>/` y `/sesion/` (modo proyección restringido a gestor) | **validado** |
| T-F3-02 | F3 | `e2e/consejo-evaluacion-f3.spec.js` | Playwright 4 viewports (`360×640`, `768×1024`, `1366×768`, `1920×1080`): teclado, edición/undo, filtros, semáforo on/off, ficha, proyección y 0 desborde | **validado** |
| T-F4-01 | F4 | `consejo_evaluacion/test_f4_motor.py` | Motor determinista `Decimal`: reglas incompletas, entradas inválidas, objetivo ya alcanzado, imposibilidad demostrada, materias bloqueadas, ponderaciones, redondeos, truncamiento y desempate estable | **validado** |
| T-F4-02 | F4 | `consejo_evaluacion/test_f4_motor.py` | Endpoint `/simular/` verifica cero mutación en `Nota`, `GradeSnapshot` y `GradeAdjustment` | **validado** |
| T-F5-01 | F5 | `consejo_evaluacion/test_f5_colaboracion.py` | Permisos negativos por materia (`403`), fundamento obligatorio, `docente_requerido`, `doble_confirmacion`, bloqueo docente, conflicto optimista y feed delta `/eventos/` | **validado** |
| T-F5-02 | F5 | `e2e/consejo-evaluacion-f5.spec.js` | Playwright 2 contextos independientes (Coordinador + Docente) en laptop y `360×640`: materia no autorizada solo lectura, propuesta -> aprobación -> convergencia coherente | **validado** |
| T-F6-01 | F6 | `consejo_evaluacion/test_f6_sync.py` | Endpoint batch `/sync/`: sincronización idempotente sin duplicados y detección explícita de `VERSION_CONFLICT` | **validado** |
| T-F6-02 | F6 | `e2e/consejo-evaluacion-f6.spec.js` | Playwright offline/reconnect: snapshot en IndexedDB, outbox con aviso de guardado local, sync automático al reconectar sin duplicados | **validado** |
| T-F7-01 | F7 | `consejo_evaluacion/test_f7_cierre.py` | Previsualización, cierre atómico, rollback ante fallo, idempotencia, bloqueo post-cierre, acta PDF ReportLab (`%PDF`), consistencia de boletines y reapertura auditada | **validado** |
| T-F8-01 | F8 | Regresión integral + Remediación auditoría + Sign-Off (`SIGN-01`–`SIGN-04`) | `manage.py test consejo_evaluacion academico.test_calificaciones academico.test_permissions academico.test_fase3_multisede` (**61/61 OK**, 42.1s, incluye **23/23** `consejo_evaluacion`), ESLint acotado al módulo (**0 errores / 0 warnings**), `vitest` (**2/2 OK**), `vite build` + PWA SW OK, Playwright F3+F5+F6 con `reload()` offline y `VERSION_CONFLICT` (**6/6 OK**, 16.3s) | **validado** |
