# Registro de Decisiones Arquitectónicas (ADR) y Bloqueos — Consejo de Evaluación Digital

---

## Decisiones Arquitectónicas Registradas (F0)

### ADR-001: Ubicación del módulo backend
- **Estado:** Propuesto (revisar en F1)
- **Decisión:** Crear una app Django dedicada `consejo_evaluacion` (o subpaquete `academico.consejo`) que referencie directamente a `multisede.Sede`, `academico.PeriodoEscolar`, `academico.GradoSeccion`, `academico.Lapso`, `academico.Materia`, `secretaria.Alumno` y `usuarios.Usuario`, reutilizando `academico.calificaciones` y `academico.permissions` sin duplicar fuentes de verdad.
- **Justificación:** `academico/models.py` ya supera 1,265 líneas y `academico/views.py` supera 4,279 líneas. Separar en app dedicada `consejo_evaluacion` mantiene bajo acoplamiento, migraciones limpias e independientes y propiedad clara de archivos.

### ADR-002: Preservación de notas originales (inmutabilidad de origen)
- **Estado:** Adoptado (restricción no negociable del Plan Maestro)
- **Decisión:** Nunca sobrescribir `Nota` ni `NotaItemEvaluacion` durante la simulación ni durante la sesión del consejo. Las notas originales se congelan en `GradeSnapshot` al iniciar la sesión; las propuestas y ajustes aprobados se almacenan en entidades propias y solo al **cierre oficial atómico (F7)** se consolidan los resultados definitivos preservando la trazabilidad completa (`GradeSnapshot`, `GradeAdjustment`, `CouncilAuditLog`).

### ADR-003: Registro persistente en `docs/consejo-evaluacion/`
- **Estado:** Adoptado
- **Decisión:** Mantener `PLAN.md`, `DECISIONS.md`, `CONTRACTS.md`, `TEST_MATRIX.md` y `STATUS.md` dentro de `docs/consejo-evaluacion/`, siguiendo la convención existente en `docs/`.

### ADR-004: Entorno de pruebas del worktree (Resolución B-01)
- **Estado:** Aprobado por el usuario (2026-11-26)
- **Decisión:** Enlazar/reutilizar el `venv` de Python y `node_modules` existentes en `C:/Octopus` para ejecutar las suites de Django, Vitest y Playwright en este worktree.

### ADR-005: Protocolo de calidad Frontend sin CLI Impeccable (Resolución B-02)
- **Estado:** Aprobado por el usuario (2026-11-26)
- **Decisión:** Aplicar auditoría UI estructurada basada en `DESIGN.md`, el Estándar Responsive de `CLAUDE.md`, las reglas de `.impeccable/config.json` y verificación visual real con Playwright en los 4 viewports de referencia (`360x640`, `768x1024`, `1366x768`, `1920x1080`) más modo proyección.

### ADR-006: Reglas académicas configurables y política de permisos/cierre (Resolución B-03a)
- **Estado:** Aprobado por el usuario (2026-11-26)
- **Decisión:**
  - Todas las reglas académicas (escala, umbral, redondeo, topes de ajuste por materia y por estudiante, elegibilidad, semáforo, orden de discusión, permisos de edición/aprobación) viven en `CouncilConfiguration` versionada por institución/sede, congelada al iniciar cada sesión.
  - Por defecto, el consejo opera sobre materias `numerica` con `cuenta_para_promedio=True` (configurable por institución si desea incluir literales o excluir materias específicas).
  - Roles: `coordinador`, `director`, `directivo_red`, `administrador`, `sistemas` pueden crear, configurar, conducir y cerrar sesiones de consejo de su sede; `docente` solo propone y aprueba ajustes en sus materias asignadas activas.
  - El cierre del consejo consolida atómicamente los resultados de la **sección** (generando snapshot definitivo, acta y alimentación de boletines) **sin cerrar automáticamente el `Lapso` global**, preservando `Nota` y `NotaItemEvaluacion` originales intactos.

### ADR-007: Sincronización en tiempo real sobre WSGI + Redis (Resolución B-03b)
- **Estado:** Aprobado por el usuario (2026-11-26)
- **Decisión:** Mantener el servidor WSGI existente + Redis, implementando colaboración en tiempo real mediante **Server-Sent Events (SSE) / sincronización incremental versionada** respaldada por Redis pub/sub (con fallback a polling delta por `version` cuando Redis no esté disponible en dev/tests). Sin migración destructiva a ASGI/Channels.

---

## Decisiones Bloqueantes Pendientes

*(Ninguna abierta al cierre de F0 — B-01, B-02 y B-03 resueltos mediante ADR-004 a ADR-007.)*
