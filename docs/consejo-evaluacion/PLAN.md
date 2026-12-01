# Plan Maestro de Integración — Consejo de Evaluación Digital (Octopus Schools)

**Documento maestro de referencia:** `octopus_consejo_evaluacion_implementation_plan.md` (v2.0)  
**Rama de trabajo:** `consejo_evaluacion_digital_implementation` (git worktree de `C:/Octopus`)  
**Fecha de auditoría F0:** 2026-11-26  

---

## 1. Arquitectura existente auditada (F0)

El módulo se integrará de forma incremental sobre el repositorio existente de **Octopus Schools** sin construir una aplicación paralela.

### 1.1 Backend (`octopus-api/`)
- **Stack verificado (`requirements.txt`, `config/settings.py`):**
  - Django 6.0.4, Django REST Framework 3.17.1, `djangorestframework_simplejwt` 5.5.1, `django-filter` 25.2.
  - Auditoría: `django-simple-history` 3.11.0 (`SIMPLE_HISTORY_REVERT_DISABLED = True`, `SIMPLE_HISTORY_HISTORY_ID_USE_UUID = True`) + `usuarios.models.LogAuditoria` (`crear_log()`).
  - Tareas asíncronas: Celery 5.6.3 + `django-celery-beat` 2.9.0 + Redis 8.0.0.
  - Base de datos: SQLite en dev / PostgreSQL (`psycopg2-binary`) en producción.
  - Reportes: `reportlab`, `fpdf2`, `openpyxl`, `python-docx`.
  - **Hallazgo crítico de infraestructura:** `django-channels`, `daphne` y configuración ASGI **no están instalados ni configurados** actualmente (`WSGI_APPLICATION = 'config.wsgi.application'`).

- **Modelos reutilizables en `academico/models.py`:**
  - `PeriodoEscolar` (`sede`, `nombre`, `fecha_inicio`, `fecha_fin`, `estado`: planificado/activo/cerrado).
  - `GradoSeccion` (`periodo`, `nombre`, `codigo`, `activo`).
  - `Materia` (`nombre`, `codigo`, `grado_seccion`, `docente`, `activa`, `sede`, `periodo`, `grado`, `tipo_evaluacion`: `'numerica'|'literal'`, `aporta_a_todas_las_materias` ("Puntos EREC"), `cuenta_para_promedio`).
  - `Lapso` (`nombre`: 1er/2do/3er Lapso, `periodo_escolar`, `fecha_inicio`, `fecha_fin`, `activo`, `periodo`).
  - `Nota` (legacy: `alumno`, `materia`, `lapso`, `evaluacion_1..4`, `definitiva`, `observaciones`, `HistoricalRecords`).
  - `ConfiguracionCalificacion` (`materia`, `lapso`, `motor`: `'legacy'|'plan'|None`, `evaluaciones_esperadas`).
  - `PlanEvaluacion`, `VersionPlanEvaluacion`, `BloqueEvaluacion` (`modo`: `'puntos'|'promedio'`), `ItemEvaluacion`, `NotaItemEvaluacion` (`valor_numerico` / `valor_letra` A/B/C, `HistoricalRecords`).
  - `CierreLapso` (`lapso`, `version`, `checklist`, `snapshot`, `override`, `justificacion`, `cerrado_por`, `reabierto_por`, `motivo_reapertura`).
  - `Asistencia` (`alumno`, `fecha`, `presente`, `justificada`, `estado`: P/A/J/R, `jornada`, `HistoricalRecords`), `JornadaAsistencia`, `DiaCalendarioEscolar`.
  - `AlertaRendimiento`.

- **Servicios canónicos reutilizables:**
  - `academico/calificaciones.py`: motor canónico de calificaciones (`resolver_fuente`, `validar_configuracion`, `validar_captura`, `calcular_calificacion`, `calcular_calificaciones_seccion`).
    - Constantes actuales: `ESCALA_MAXIMA = Decimal('20')`, `UMBRAL_APROBATORIO = Decimal('10')`, `ORDEN_LITERAL = {'A': 0, 'B': 1, 'C': 2}`, redondeo `ROUND_HALF_UP` a `0.01`.
  - `academico/services.py`: `construir_checklist_cierre(lapso)`, `construir_snapshot_cierre(lapso)`, `calcular_rendimiento_alumno(alumno)`, `calcular_rendimiento_seccion(...)`.
  - `academico/views.py`: `ChecklistCierreLapsoView`, `CerrarLapsoView`, `ReabrirLapsoView`, `UltimoCierreLapsoView`, `BoletinView` (ya sirve el snapshot cerrado de `CierreLapso` cuando `lapso.activo == False`).

- **Tenancy, roles y permisos (`academico/permissions.py`, `authentication/models.py`, `multisede/models.py`):**
  - Roles en `PerfilUsuario.ROLES`: `directivo_red`, `director`, `sistemas`, `administrador`, `cajero`, `secretaria`, `cobranza`, `docente`, `coordinador`, `representante`.
  - Aislamiento multi-sede **fail-closed** vía `PermisoSede` (`sedes_academicas_ids`, `filtrar_sedes_academicas`, `sede_permitida`).
  - Scoping por objeto: `materia_queryset_para(user, qs)` (docente solo ve sus materias activas) y `alumno_queryset_para(user, qs)`.
  - `ROLES_ACADEMICOS_GESTION`: `director`, `directivo_red`, `sistemas`, `administrador`, `coordinador`.
  - `CerrarLapsoView`: actualmente restringido a `director`, `sistemas` y `superuser`.

### 1.2 Frontend (`octopus-frontend/`)
- **Stack verificado (`package.json`):**
  - React 19.2.5, Vite 8.3.1, `react-router-dom` 7.18.4, Tailwind CSS 4.2.4, Axios 1.20.0, `lucide-react`, `react-toastify`, `date-fns` 4.3.0, `recharts`, `jspdf` + `jspdf-autotable`, `xlsx`, `vite-plugin-pwa` 1.3.0.
  - Pruebas: `vitest` 5.0.0 (`npm test`), `@playwright/test` 1.64.0 (`npm run test:e2e`).
- **Componentes y patrones reutilizables:**
  - `src/components/ui/Modal.jsx` (único modal permitido por `CLAUDE.md`).
  - `src/components/ui/TablaScroll.jsx` (wrapper obligatorio para tablas anchas).
  - `src/components/ui/PageHeader.jsx`, `Card.jsx`, `Tabla.jsx`, `ErrorCampo.jsx`.
  - `src/components/academico/PeriodoEscolarSelect.jsx`, `src/components/GradoSelect.jsx`.
  - `src/hooks/useContextoAcademico.js`, `src/utils/calificaciones.js`, `src/utils/boletinPdf.js`.
  - `src/constants/roles.js` (`ROLE_GROUPS.ACADEMICO_LECTURA`, `ACADEMICO_GESTION`, `ACADEMICO_REGISTRO`, `ACADEMICO_ANALITICA`, `LAPSOS_GESTION`).
  - Rutas separadas: Panel administrativo (`MainLayout`) vs. Portal Docente (`/portal-docente`, `DocenteLayout`).
- **Playwright existente (`playwright.config.js`):**
  - Configurado con los 4 viewports obligatorios del estándar responsive (`celular-360x640`, `tablet-768x1024`, `laptop-1366x768`, `escritorio-1920x1080`) y `trace: 'retain-on-failure'`.
- **Impeccable:**
  - Existe `.impeccable/config.json` en la raíz del repositorio, pero la skill `impeccable` y el binario/CLI no están disponibles en el entorno actual del agente (ver bloqueo B-02 en `STATUS.md`).

---

## 2. Fases de ejecución y propiedad de archivos

| Fase | Objetivo | Agentes | Gate de salida |
|---|---|---|---|
| **F0** | Descubrimiento, inventario y línea base | A0, A1, A4, A7 | Mapa de integración, riesgos, bloqueos y línea base documentados |
| **F1** | Dominio, configuración versionada, máquina de estados y contratos | A1, A2, A3, A8 | Contratos aprobados, migraciones verificadas, pruebas de aislamiento/transiciones |
| **F2** | Preparación del consejo y snapshot consistente | A2, A5, A7 | Validación de notas faltantes/inconsistencias, panel de preparación sin hardcodeo |
| **F3** | Matriz interactiva de calificaciones + ficha académica | A4, A5, A7 | Revisión Impeccable + Playwright (teclado, scroll, filtros, edición, 4 viewports + proyección) |
| **F4** | Motor determinista de sugerencias y simulación | A3, A2, A5 | Pruebas unitarias y de propiedades (exactitud decimal, límites, imposibilidad, no mutación) |
| **F5** | Colaboración coordinador/docente y aprobaciones | A2, A5, A8, A7 | Playwright 2 contextos, permisos negativos, conflicto optimista, reconexión |
| **F6** | Continuidad web offline-first (IndexedDB + outbox) | A6, A2, A5, A7 | Playwright offline/reload/reconnect, idempotencia, conflictos y aislamiento de usuario |
| **F7** | Cierre atómico, actas y boletines | A2, A5, A8, A7 | Rollback, idempotencia, bloqueo post-cierre, consistencia de boletines |
| **F8** | Endurecimiento, piloto y entrega | A7, A8, A0 | Sin defectos críticos/altos, evidencia completa y aprobación institucional |

---

## 3. Reglas de orquestación y modo de ejecución

- Durante F0, el entorno presentó un error de red/OAuth al lanzar subagentes en segundo plano (`lookup oauth2.googleapis.com: no such host`). Conforme al Plan Maestro §1, se asumen los roles especializados secuencialmente/en paralelo desde A0 declarando explícitamente esta limitación, y se volverán a usar subagentes reales cuando el entorno lo permita.
- No se avanzará de fase hasta validar todos los criterios y desbloquear las decisiones críticas del Gate correspondiente.
