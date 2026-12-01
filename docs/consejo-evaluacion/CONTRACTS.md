# Contratos de Integración, Dominio y API — Consejo de Evaluación Digital

**Versión:** 1.0 (F1)  
**Fecha:** 2026-11-26  
**Estado:** Aprobado para implementación F1 (alineado con ADR-001 a ADR-007)

---

## 1. Contratos existentes reutilizados (verificados en F0)

- **Motor canónico (`academico/calificaciones.py`)**: `calcular_calificacion`, `calcular_calificaciones_seccion`, `validar_configuracion`, `resolver_fuente`.
- **Cierre de lapso y boletines (`academico/services.py`, `views.py`)**: `CierreLapso`, `BoletinView` (`GET /api/academico/boletin/`), `octopus-frontend/src/utils/boletinPdf.js`.
- **Autorización multi-sede (`academico/permissions.py`)**: `filtrar_sedes_academicas`, `sede_permitida`, `materia_queryset_para`, `alumno_queryset_para`, `ROLES_ACADEMICOS_GESTION`, `ROLES_ACADEMICOS_LECTURA`.

---

## 2. Entidades del dominio (`octopus-api/consejo_evaluacion/models.py`)

| Modelo | Rol | Reglas de integridad clave |
|---|---|---|
| `CouncilConfiguration` | Configuración institucional versionada por `sede` | `Unique(sede, version)`, `escala_maxima > escala_minima`, `escala_minima <= umbral_aprobatorio <= escala_maxima`, `max_ajuste_por_materia >= 0`, `max_ajuste_por_estudiante >= 0`. Se congela copia JSON inmutable en `EvaluationCouncil.configuracion_snapshot` al iniciar sesión. |
| `EvaluationCouncil` | Consejo por `(sede, periodo, grado, lapso)` | `Unique` parcial para consejos activos (`borrador`, `preparado`, `en_sesion`, `suspendido`) por `(sede, periodo, grado, lapso)`. Campo `version` para concurrencia optimista. |
| `CouncilSession` | Sesión de trabajo (soporta suspender/reanudar y proyección) | `Unique(council, numero)`, `estudiante_activo`, `modo_proyeccion`, `version`. |
| `CouncilParticipant` | Participantes y materias autorizadas | `Unique(council, usuario)`, `rol_consejo` (`coordinador`, `docente`, `director`, `observador`). |
| `CouncilStudent` | Fila de estudiante en la matriz + estado de revisión | `Unique(council, alumno)`, `estado`, `promedio_original`, `promedio_ajustado`, `version`. |
| `GradeSnapshot` | Nota original congelada (inmutable) por `(council_student, materia)` | `Unique(council_student, materia)`. Nunca modifica `Nota` ni `NotaItemEvaluacion`. Incluye `bloqueada_por_docente`. |
| `AdjustmentProposal` | Propuesta de ajuste separada de aprobación | `nota_original`, `nota_propuesta`, `diferencia`, `fundamento_academico`, `estado` (`borrador`, `propuesta`, `aprobada`, `rechazada`, `retirada`), `idempotency_key`, `version`. |
| `AdjustmentApproval` | Decisión auditable sobre una propuesta | `decision` (`aprobada`, `rechazada`), `decidido_por`, `rol_decisor`, `comentario`. |
| `GradeAdjustment` | Ajuste aprobado y consolidado por `GradeSnapshot` | `OneToOne(snapshot)`, `publicado`, `publicado_en`, `HistoricalRecords`. |
| `CouncilMinutes` | Acta del consejo (generación reintentable e idempotente) | `Unique(council, version)`, `estado_generacion` separado de publicación (`pendiente`, `generando`, `generada`, `error`). |
| `CouncilAuditLog` | Bitácora inmutable y feed incremental (`secuencia`) para SSE/polling | `Unique(council, secuencia)`. |
| `CouncilIdempotencyRecord` | Control de idempotencia HTTP/offline | `Unique(usuario, idempotency_key, endpoint)`. |

---

## 3. Máquinas de estados y transiciones autorizadas

### 3.1 `EvaluationCouncil.estado`
- `borrador` -> `preparado` | `anulado`
- `preparado` -> `en_sesion` | `borrador` | `anulado`
- `en_sesion` -> `suspendido` | `cerrado`
- `suspendido` -> `en_sesion` | `anulado`
- `cerrado` -> `en_sesion` *(solo si `configuracion_snapshot.permitir_reapertura == True`, rol `director`/`coordinador`/`sistemas`, y `motivo_reapertura` obligatorio)*
- `anulado` -> *(terminal)*

### 3.2 `CouncilStudent.estado`
- `pendiente` -> `en_discusion`
- `en_discusion` -> `pendiente_aprobacion` | `revisado_sin_cambios` | `revisado_con_ajustes` | `pendiente`
- `pendiente_aprobacion` -> `en_discusion` | `revisado_con_ajustes` | `revisado_sin_cambios`
- `revisado_sin_cambios` -> `en_discusion` *(mientras consejo esté `en_sesion`)*
- `revisado_con_ajustes` -> `en_discusion` *(mientras consejo esté `en_sesion`)*

### 3.3 `AdjustmentProposal.estado`
- `borrador` -> `propuesta` | `retirada`
- `propuesta` -> `aprobada` | `rechazada` | `retirada`
- `aprobada` -> `retirada` *(solo si consejo sigue `en_sesion` y el decisor autorizado revierte antes de cierre)*
- `rechazada`, `retirada` -> *(terminales)*

---

## 4. Contrato API REST (`/api/consejo-evaluacion/`)

### 4.1 Errores estructurados, concurrencia optimista e idempotencia
- **Formato de error estándar:**
  ```json
  {
    "error": "Mensaje legible en español",
    "codigo": "CODIGO_MAQUINA",
    "detalles": {}
  }
  ```
- **Códigos estándar:** `VERSION_CONFLICT` (409), `TRANSICION_INVALIDA` (409), `SEDE_NO_AUTORIZADA` (403), `MATERIA_NO_AUTORIZADA` (403), `CONSEJO_CERRADO` (409), `REQUISITOS_INCOMPLETOS` (409), `IDEMPOTENCY_CONFLICT` (409), `VALIDACION_ERROR` (400).
- **Concurrencia optimista:** Toda operación mutante sobre `EvaluationCouncil` o `CouncilStudent` acepta `expected_version` en el body (o header `If-Match`). Si no coincide con `obj.version`, responde `409 Conflict` (`VERSION_CONFLICT`) con la versión y estado actuales del servidor.
- **Idempotencia:** Header opcional `Idempotency-Key` (obligatorio para sincronización offline F6). Reintentos con la misma clave y mismo hash de payload retornan la respuesta original sin duplicar escritura; misma clave con distinto payload retorna `409 IDEMPOTENCY_CONFLICT`.

### 4.2 Endpoints F1–F7
- `GET/POST /api/consejo-evaluacion/configuraciones/` — listar/crear versión de `CouncilConfiguration` (scoping por sede; creación reservada a `ROLES_ACADEMICOS_GESTION`).
- `GET/PATCH /api/consejo-evaluacion/configuraciones/<id>/` — detalle y activación/vigencia (no altera snapshots congelados de consejos ya iniciados).
- `GET/POST /api/consejo-evaluacion/consejos/` — listar consejos por sede/periodo/lapso; crear consejo en estado `borrador`.
- `GET /api/consejo-evaluacion/consejos/<id>/` — detalle completo del consejo, configuración congelada, participantes y resumen.
- `GET /api/consejo-evaluacion/consejos/<id>/preparacion/` — validación previa (F2): notas faltantes, inconsistencias, materias incompletas, indicadores.
- `POST /api/consejo-evaluacion/consejos/<id>/preparar/` — crea/refresca `GradeSnapshot` y `CouncilStudent`, pasa a `preparado` (bloquea si faltan requisitos salvo política + justificación).
- `POST /api/consejo-evaluacion/consejos/<id>/iniciar/` — congela `configuracion_snapshot`, abre `CouncilSession` y pasa a `en_sesion`.
- `POST /api/consejo-evaluacion/consejos/<id>/suspender/` y `/reanudar/` — pausa/reanuda sesión.
- `GET /api/consejo-evaluacion/consejos/<id>/matriz/` — matriz de estudiantes × materias con original, ajustada, diferencia, promedios, estado y bloqueos.
- `PATCH /api/consejo-evaluacion/consejos/<id>/estudiantes/<student_id>/` — cambiar estado/observación de `CouncilStudent` (con `expected_version`).
- `POST /api/consejo-evaluacion/consejos/<id>/estudiantes/<student_id>/simular/` — motor determinista de sugerencias (F4, sin escritura).
- `POST /api/consejo-evaluacion/consejos/<id>/propuestas/` — crear propuesta de ajuste (validando rol/materia/límites/fundamento).
- `POST /api/consejo-evaluacion/consejos/<id>/propuestas/<prop_id>/decidir/` — aprobar o rechazar propuesta según `politica_aprobacion`.
- `POST /api/consejo-evaluacion/consejos/<id>/snapshots/<snap_id>/bloqueo/` — bloquear/desbloquear materia por docente/coordinador.
- `GET /api/consejo-evaluacion/consejos/<id>/eventos/?desde_secuencia=N` — delta incremental / SSE (F5).
- `POST /api/consejo-evaluacion/consejos/<id>/sync/` — sincronización batch del outbox offline (F6).
- `GET /api/consejo-evaluacion/consejos/<id>/previsualizar-cierre/` y `POST /api/consejo-evaluacion/consejos/<id>/cerrar/` — cierre atómico (F7).
- `POST /api/consejo-evaluacion/consejos/<id>/reabrir/` — reapertura excepcional auditada (F7).
- `GET/POST /api/consejo-evaluacion/consejos/<id>/acta/` — generar/descargar acta PDF (reintentable e idempotente, F7).
