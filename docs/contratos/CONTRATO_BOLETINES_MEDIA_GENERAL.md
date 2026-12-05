# Contrato Técnico y API — Boletines de Media General (Fase 0)

> **Contexto rápido para agente nuevo (≤ 15 líneas)**
> - **Worktree / rama:** `fase_cero_boletines` · Backend: `octopus-api/` (Django/DRF) · Frontend: `octopus-frontend/` (React 19 + Vite 8 + Tailwind v4).
> - **Fuente canónica de notas:** `octopus-api/academico/calificaciones.py` (`calcular_calificacion`, `calcular_calificaciones_seccion`). Nunca recalcular en frontend.
> - **Legacy preservado:** `GET /api/academico/boletin/?alumno_id=&lapso_id=` (`BoletinView`) NO se elimina ni se rompe durante la transición.
> - **Rutas nuevas:** `/api/academico/boletines/...` (staff/docente) y `/api/portal/academico/boletines/...` (representantes con `PortalJWTAuthentication`).
> - **Aprobación y publicación:** exclusivamente `rol == 'director'` (o `is_superuser`). Secretaría y Coordinador configuran, revisan, generan y descargan internamente.
> - **Ciclo editorial independiente:** `LoteBoletin` y `VersionLoteBoletin` no mezclan estados ni snapshots con `CierreLapso`.
> - **Orden de impresión independiente:** `OrdenMateriaBoletin` por `(periodo, grado, materia)`; no altera `Materia.Meta.ordering`.
> - **Autoridad de promedio:** `Materia.cuenta_para_promedio` (solo lectura en configuración del boletín).
> - **UI obligatoria:** `Modal.jsx`, `TablaScroll.jsx`, `PageHeader.jsx`, `Card.jsx`, `PeriodoEscolarSelect.jsx`; responsive en `360×640`, `768×1024`, `1366×768`, `1920×1080`.

---

## 1. Resolución explícita de riesgos de Fase 0

| Riesgo identificado | Resolución congelada en contrato |
|---|---|
| Endpoint individual legacy `/api/academico/boletin/` | Se mantiene operativo sin cambios destructivos durante todas las fases. Los nuevos flujos viven bajo `/api/academico/boletines/...`. |
| Orden de materias vs `Materia.Meta.ordering` | Se crea `OrdenMateriaBoletin` por `(periodo, grado, materia)` con `orden` y `visible`. `Materia.Meta.ordering` permanece `['grado_seccion', 'nombre']`. |
| Autoridad de `cuenta_para_promedio` | `Materia.cuenta_para_promedio` es la única fuente de verdad. La configuración del boletín lo lee y lo muestra como indicador solo lectura; nunca se duplica el flag. |
| Cierre académico (`CierreLapso`) vs ciclo editorial del boletín | `LoteBoletin` y `VersionLoteBoletin` mantienen sus propios estados (`borrador`, `incompleto`, `listo`, `aprobado`, `publicado`, `reabierto`) y snapshots inmutables independientes de `CierreLapso`. |
| Permiso `IsAcademicoRead` incluye `docente` | Ningún endpoint administrativo de boletines usa `IsAcademicoRead`. Se crean permisos explícitos por acción (`CanConfigBoletines`, `CanGestionBoletines`, `CanAprobarPublicarBoletines`, `CanObservacionesBoletinDocente`). |
| Multi-sede en datos del colegio | La configuración del boletín se asocia por `sede` (nullable solo para compatibilidad single-sede) y lee datos institucionales desde `sede.configuracion` (fallback `ConfiguracionSistema.objects.first()`). |
| `definitiva` vs `valor_provisional` en `calificaciones.py` | En vista previa / borrador se lee `definitiva` si existe o `valor_provisional` indicando estado provisional; para aprobación (`aprobado`), toda materia sin excepción `N/E` debe estar completa y sin inconsistencias. |

---

## 2. Matriz de Permisos por Acción

Roles del sistema (`authentication.models.PerfilUsuario.ROLES`):
`director`, `directivo_red`, `sistemas`, `administrador`, `secretaria`, `coordinador`, `docente`, `cobranza`, `cajero`, `representante`.

| Acción / Recurso | Director | Secretaría | Coordinador | Admin / Sistemas / Directivo Red | Docente Guía (su sección) | Docente (otra sección) | Cajero / Cobranza | Representante (Portal JWT) |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Ver / editar configuración global y firmante | ✅ | ✅ | ✅ | ✅ | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Ver / editar orden de materias por grado-sección | ✅ | ✅ | ✅ | ✅ | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Ver / asignar profesores guía por grado-sección | ✅ | ✅ | ✅ | ✅ | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Leer / editar observaciones de su sección (Fase 2) | ✅ (lectura) | ✅ (lectura) | ✅ (lectura) | ✅ (lectura) | ✅ | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Autorizar / revocar excepción `N/E` (Fase 2) | ✅ | ✅ | ✅ | ✅ | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Crear / editar lote, excluir alumnos, ver checklist, vista previa y descargar PDF interno (Fase 3) | ✅ | ✅ | ✅ | ✅ | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Aprobar lote, publicar para representantes, reabrir lote (Fase 4) | ✅ | ❌ 403 | ❌ 403 | ❌ 403* | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 401/403 |
| Ver y descargar boletines publicados de sus hijos (Fase 5) | — | — | — | — | — | — | — | ✅ (solo suyos y publicados) |

> `*` **Regla estricta del plan:** Solo `rol == 'director'` (o `user.is_superuser`) puede aprobar, habilitar edición/reabrir y publicar para representantes. Ningún otro rol (incluyendo Secretaría, Coordinador, Administrador o Sistemas) tiene acceso a esas acciones ni ve los botones en UI.

### Clases de permiso a definir en `octopus-api/academico/permissions.py`
- `ROLES_BOLETINES_GESTION = frozenset({'director', 'directivo_red', 'sistemas', 'administrador', 'coordinador', 'secretaria'})`
- `CanGestionBoletines`: requiere `tiene_rol(request.user, ROLES_BOLETINES_GESTION)` y validación de sede (`sede_permitida`).
- `CanAprobarPublicarBoletines`: requiere `user.is_authenticated and (user.is_superuser or rol_usuario(user) == 'director')` y validación de sede.
- `CanObservacionesBoletinDocente`: para docentes, valida registro activo en `ProfesorGuiaSeccion` para `(periodo, grado, docente__user=request.user)` y sede; para staff en `ROLES_BOLETINES_GESTION`, solo lectura (`SAFE_METHODS`).

---

## 3. Modelo de Datos Congelado

### 3.1 Fase 1 — Configuración global, orden de materias y profesores guía (`octopus-api/academico/models.py`)

1. **`ConfiguracionBoletin`**:
   - `sede`: `ForeignKey('multisede.Sede', on_delete=models.PROTECT, null=True, blank=True, related_name='configuraciones_boletin')`
   - `nivel`: `CharField(max_length=20, choices=[('media_general', 'Media General'), ('primaria', 'Primaria')], default='media_general')`
   - `titulo_encabezado`: `CharField(max_length=200, blank=True, default='BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO')`
   - `subtitulo_encabezado`: `CharField(max_length=255, blank=True, default='Educación Media General')`
   - `pie_pagina`: `TextField(blank=True, default='')`
   - `firmante_cargo`: `CharField(max_length=120, default='Director(a)')`
   - `firmante_nombres`: `CharField(max_length=120, blank=True, default='')`
   - `firmante_apellidos`: `CharField(max_length=120, blank=True, default='')`
   - `firmante_cedula`: `CharField(max_length=30, blank=True, default='')`
   - `mostrar_inasistencias`: `BooleanField(default=True)`
   - `mostrar_retardos`: `BooleanField(default=False)`
   - `mostrar_observaciones`: `BooleanField(default=True)`
   - `mostrar_posicion_seccion`: `BooleanField(default=True)`
   - `mostrar_promedio_seccion`: `BooleanField(default=True)`
   - `actualizado_por`: `ForeignKey(AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='configuraciones_boletin_actualizadas')`
   - `creado_en`: `DateTimeField(auto_now_add=True)`, `actualizado_en`: `DateTimeField(auto_now=True)`
   - `history = HistoricalRecords()`
   - **Unicidad**: `UniqueConstraint(fields=['sede', 'nivel'], condition=Q(sede__isnull=False), name='uniq_config_boletin_sede_nivel')` y `UniqueConstraint(fields=['nivel'], condition=Q(sede__isnull=True), name='uniq_config_boletin_global_nivel')`.

2. **`OrdenMateriaBoletin`**:
   - `sede`: `ForeignKey('multisede.Sede', on_delete=models.PROTECT, null=True, blank=True, related_name='ordenes_materias_boletin')`
   - `periodo`: `ForeignKey('academico.PeriodoEscolar', on_delete=models.CASCADE, related_name='ordenes_materias_boletin')`
   - `grado`: `ForeignKey('academico.GradoSeccion', on_delete=models.CASCADE, related_name='ordenes_materias_boletin')`
   - `materia`: `ForeignKey('academico.Materia', on_delete=models.CASCADE, related_name='ordenes_boletin')`
   - `orden`: `PositiveIntegerField(default=0)`
   - `visible`: `BooleanField(default=True)`
   - `actualizado_por`: `ForeignKey(AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')`
   - `actualizado_en`: `DateTimeField(auto_now=True)`
   - `history = HistoricalRecords()`
   - **Unicidad**: `UniqueConstraint(fields=['periodo', 'grado', 'materia'], name='uniq_orden_materia_boletin')`.
   - **Orden por defecto**: `Meta.ordering = ['orden', 'materia__nombre']`.

3. **`ProfesorGuiaSeccion`**:
   - `sede`: `ForeignKey('multisede.Sede', on_delete=models.PROTECT, null=True, blank=True, related_name='profesores_guia_boletin')`
   - `periodo`: `ForeignKey('academico.PeriodoEscolar', on_delete=models.CASCADE, related_name='profesores_guia')`
   - `grado`: `ForeignKey('academico.GradoSeccion', on_delete=models.CASCADE, related_name='profesores_guia')`
   - `docente`: `ForeignKey('academico.Docente', on_delete=models.CASCADE, related_name='secciones_guia')`
   - `es_principal`: `BooleanField(default=False)`
   - `activo`: `BooleanField(default=True)`
   - `asignado_por`: `ForeignKey(AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')`
   - `creado_en`: `DateTimeField(auto_now_add=True)`, `actualizado_en`: `DateTimeField(auto_now=True)`
   - `history = HistoricalRecords()`
   - **Unicidad**:
     - `UniqueConstraint(fields=['periodo', 'grado', 'docente'], name='uniq_profesor_guia_seccion_docente')`
     - `UniqueConstraint(fields=['periodo', 'grado'], condition=Q(es_principal=True, activo=True), name='uniq_profesor_guia_principal_activo')`

### 3.2 Fases 2–4 — Resumen de modelos comprometidos
- **Fase 2**: `ObservacionBoletin` (`periodo`, `grado`, `lapso`, `alumno`, `texto`, `estado` ∈ `borrador|listo`, `version`, `actualizado_por`, `actualizado_en`, `history`) y `ExcepcionNoEvaluado` (`periodo`, `grado`, `lapso`, `materia`, `alumno` nullable, `motivo`, `autorizado_por`, `autorizado_en`, `activa`, `history`).
- **Fase 3–4**: `LoteBoletin` (`sede`, `periodo`, `grado`, `lapso`, `nivel`, `estado` ∈ `borrador|incompleto|listo|aprobado|publicado|reabierto`, `version_actual`, `creado_por`, `aprobado_por`, `publicado_por`, `creado_en`, `actualizado_en`), `LoteBoletinEstudiante` (`lote`, `alumno`, `incluido`, `motivo_exclusion`, `excluido_por`, `excluido_en`), `VersionLoteBoletin` (`lote`, `numero_version`, `snapshot` JSON inmutable, `aprobado_por`, `aprobado_en`, `publicada`, `publicada_en`, `suspendida_en`, `motivo_reapertura`), `AuditoriaLoteBoletin` (`lote`, `accion`, `usuario`, `motivo`, `detalle` JSON, `creado_en`).

---

## 4. Contrato API (baseURL `/api/`)

### Convención uniforme de errores
- **400 Bad Request**: `{ "error": "Mensaje resumen.", "campos": { "<campo>": "Detalle del error" } }`
- **403 Forbidden**: `{ "detail": "No tiene permisos para realizar esta acción." }`
- **404 Not Found**: `{ "error": "Recurso no encontrado." }`
- **409 Conflict**: `{ "error": "Conflicto de estado o versión.", "codigo": "VERSION_CONFLICT | ESTADO_INVALIDO", "version_actual": 3 }`

---

### 4.1 Endpoints de Fase 1 — Configuración (Staff: `CanGestionBoletines`)

#### `GET /api/academico/boletines/configuracion/?sede=<id>&nivel=media_general`
Devuelve la configuración activa de la sede (si aún no existe registro, retorna valores iniciales por defecto con `id: null` sin crear basura en BD hasta que se guarde, o crea/retorna de forma idempotente; **contrato**: retorna valores efectivos + `persistida: bool` + `version_timestamp: ISO8601`).
```json
{
  "id": 1,
  "persistida": true,
  "sede_id": 1,
  "nivel": "media_general",
  "titulo_encabezado": "BOLETÍN INFORMATIVO DE RENDIMIENTO ACADÉMICO",
  "subtitulo_encabezado": "Educación Media General",
  "pie_pagina": "Documento oficial sin enmendaduras.",
  "firmante": {
    "cargo": "Director(a)",
    "nombres": "María Elena",
    "apellidos": "Pérez Gómez",
    "cedula": "V-12.345.678"
  },
  "indicadores": {
    "mostrar_inasistencias": true,
    "mostrar_retardos": false,
    "mostrar_observaciones": true,
    "mostrar_posicion_seccion": true,
    "mostrar_promedio_seccion": true
  },
  "actualizado_por_nombre": "María Pérez",
  "actualizado_en": "2026-12-04T20:00:00-04:00"
}
```

#### `PATCH /api/academico/boletines/configuracion/`
Actualiza parcial o totalmente encabezado, pie, firmante e indicadores globales para `(sede_id, nivel)`.
- **Body**:
```json
{
  "sede_id": 1,
  "nivel": "media_general",
  "titulo_encabezado": "BOLETÍN DE CALIFICACIONES",
  "subtitulo_encabezado": "Media General",
  "pie_pagina": "Emitido por Control de Estudios.",
  "firmante": {
    "cargo": "Director",
    "nombres": "Carlos",
    "apellidos": "Mendoza",
    "cedula": "V-10.111.222"
  },
  "indicadores": {
    "mostrar_inasistencias": true,
    "mostrar_retardos": true
  }
}
```
- **Validaciones**:
  - `nivel` debe ser `'media_general'` (si llega `'primaria'` → `400` indicando que Primaria aún no está habilitada para edición, o se acepta solo `media_general` en esta fase).
  - Si se envía `firmante.nombres` o `firmante.apellidos`, `firmante.cargo` no puede quedar vacío.
  - Si se envía `actualizado_en_esperado` y difiere del persistido → `409 Conflict`.
- **Respuesta 200**: mismo payload que `GET`.

#### `GET /api/academico/boletines/orden-materias/?periodo_id=<id>&grado_id=<id>`
Lista todas las materias activas del `(periodo_id, grado_id)` (compatibilizando `grado` FK y `grado_seccion` legacy dentro de la misma sede/período), ya separadas/anotadas con su orden configurado y visibilidad.
```json
{
  "periodo_id": 5,
  "grado_id": 12,
  "grado_nombre": "1er Año A",
  "materias": [
    {
      "materia_id": 41,
      "codigo": "MAT-1A",
      "nombre": "Matemática",
      "tipo_evaluacion": "numerica",
      "cuenta_para_promedio": true,
      "docente_nombre": "Prof. Ana Ruiz",
      "orden": 1,
      "visible": true,
      "configurada": true
    },
    {
      "materia_id": 42,
      "codigo": "ORI-1A",
      "nombre": "Orientación y Convivencia",
      "tipo_evaluacion": "literal",
      "cuenta_para_promedio": false,
      "docente_nombre": "Prof. Luis Soto",
      "orden": 2,
      "visible": false,
      "configurada": false
    }
  ]
}
```

#### `PUT /api/academico/boletines/orden-materias/`
Guarda en una sola transacción atómica el orden y visibilidad de las materias de un `(periodo_id, grado_id)`.
- **Body**:
```json
{
  "periodo_id": 5,
  "grado_id": 12,
  "materias": [
    { "materia_id": 41, "orden": 1, "visible": true },
    { "materia_id": 42, "orden": 2, "visible": false }
  ]
}
```
- **Validaciones**:
  - Todas las `materia_id` deben pertenecer a `(periodo_id, grado_id)` y a la sede permitida del usuario.
  - No se permiten `materia_id` duplicados en el payload (`400`).
  - Se normaliza `orden` secuencialmente (`1..N`) respetando el orden recibido.
  - Nunca modifica `Materia.cuenta_para_promedio` ni `Materia.Meta.ordering`.
- **Respuesta 200**: mismo payload que `GET /api/academico/boletines/orden-materias/`.

#### `GET /api/academico/boletines/profesores-guia/?periodo_id=<id>&grado_id=<id>`
Lista los profesores guía asignados a `(periodo_id, grado_id)` (o a todos los grados del período si se omite `grado_id`).
```json
{
  "periodo_id": 5,
  "grado_id": 12,
  "guias": [
    {
      "id": 9,
      "docente_id": 3,
      "user_id": 18,
      "nombre_completo": "Ana Ruiz",
      "especialidad": "Matemática",
      "es_principal": true,
      "activo": true
    },
    {
      "id": 10,
      "docente_id": 7,
      "user_id": 22,
      "nombre_completo": "Luis Soto",
      "especialidad": "Orientación",
      "es_principal": false,
      "activo": true
    }
  ]
}
```

#### `PUT /api/academico/boletines/profesores-guia/`
Guarda en una sola operación atómica el profesor guía principal y los guías adicionales de `(periodo_id, grado_id)`.
- **Body**:
```json
{
  "periodo_id": 5,
  "grado_id": 12,
  "principal_docente_id": 3,
  "adicionales_docente_ids": [7]
}
```
- **Validaciones**:
  - `principal_docente_id` puede ser `null` solo si `adicionales_docente_ids` está vacío (no puede haber adicionales sin un principal).
  - `principal_docente_id` no puede repetirse en `adicionales_docente_ids` (`400`).
  - Todos los `docente_id` deben existir, estar `activo=True` y pertenecer a la sede del período (`400`/`403`).
- **Respuesta 200**: mismo payload que `GET /api/academico/boletines/profesores-guia/`.

---

### 4.2 Endpoints comprometidos para Fases 2–5 (Resumen congelado)

- **Fase 2 — Observaciones y Excepciones `N/E`**:
  - `GET /api/academico/boletines/observaciones/?periodo_id=&grado_id=&lapso_id=` (Guía de la sección o Gestión lectura)
  - `PUT /api/academico/boletines/observaciones/` (Guía de la sección: guarda borradores masivos con `version` para detectar conflictos `409` y flag `marcar_listo`)
  - `GET /api/academico/boletines/excepciones-ne/?periodo_id=&grado_id=&lapso_id=` (`CanGestionBoletines`)
  - `POST /api/academico/boletines/excepciones-ne/` (`CanGestionBoletines`)
  - `DELETE /api/academico/boletines/excepciones-ne/<int:pk>/` (`CanGestionBoletines`, revoca con auditoría)
- **Fase 3 — Lotes y Vista Previa / Datos PDF**:
  - `GET /api/academico/boletines/lotes/?periodo_id=&lapso_id=&grado_id=&estado=` (`CanGestionBoletines`)
  - `POST /api/academico/boletines/lotes/` (crea lote preseleccionando todos los alumnos activos)
  - `GET /api/academico/boletines/lotes/<int:pk>/` (detalle + checklist de completitud + lista de estudiantes incluidos/excluidos)
  - `PATCH /api/academico/boletines/lotes/<int:pk>/estudiantes/` (incluir/excluir con `motivo_exclusion` obligatorio)
  - `GET /api/academico/boletines/lotes/<int:pk>/datos-pdf/` (datos canónicos completos para vista previa y generación de PDF A4 vertical)
- **Fase 4 — Ciclo de Vida Editorial (Exclusivo Director)**:
  - `POST /api/academico/boletines/lotes/<int:pk>/aprobar/` (`CanAprobarPublicarBoletines`) → genera `VersionLoteBoletin` inmutable
  - `POST /api/academico/boletines/lotes/<int:pk>/publicar/` (`CanAprobarPublicarBoletines`) → habilita descarga a representantes
  - `POST /api/academico/boletines/lotes/<int:pk>/reabrir/` (`CanAprobarPublicarBoletines`, exige `motivo`) → suspende inmediatamente publicación
  - `GET /api/academico/boletines/lotes/<int:pk>/versiones/` (`CanGestionBoletines`)
- **Fase 5 — Portal de Representantes (`PortalJWTAuthentication`)**:
  - `GET /api/portal/academico/boletines/` (lista versiones vigentes publicadas exclusivamente de los hijos del representante derivado del JWT)
  - `GET /api/portal/academico/boletines/<int:version_id>/alumno/<int:alumno_id>/` (datos del snapshot publicado; `404` si no pertenece al representante, no está publicado o fue reabierto)

---

## 5. Arquitectura Frontend y Flujo Responsive

### 5.1 Inventario de componentes existentes a reutilizar
- `src/components/ui/Modal.jsx` (único modal permitido)
- `src/components/ui/TablaScroll.jsx` y `src/components/ui/Tabla.jsx`
- `src/components/ui/PageHeader.jsx` y `src/components/ui/Card.jsx`
- `src/components/academico/PeriodoEscolarSelect.jsx`
- `src/hooks/useContextoAcademico.js`
- `src/api/apiClient.js` (staff/docente) y `src/portal/api/portalClient.js` (representantes)

### 5.2 Estructura nueva propuesta (Fase 1+)
- `src/api/boletines.service.js`: cliente Axios dedicado para todos los endpoints `/api/academico/boletines/...`.
- `src/pages/boletines/ConfiguracionBoletines.jsx`: pantalla de **Parámetros del Boletín** con 3 pestañas/secciones claras:
  1. **Formato y Firmante** (encabezado, subtítulo, pie de página, datos del Director, interruptores globales de indicadores).
  2. **Orden de Materias** (selector de período + grado-sección, dos paneles: *Visibles en boletín* y *Ocultas*, drag & drop HTML5 nativo + botones accesibles Subir/Bajar/Mover con soporte teclado, badge solo lectura de `cuenta_para_promedio` y tipo numérica/literal, y un único botón *Guardar orden*).
  3. **Profesores Guía** (selector de período + grado-sección, guía principal + guías adicionales, guardado único con confirmación).
- `src/components/boletines/`:
  - `FormularioConfigGlobal.jsx`
  - `OrdenadorMateriasPanel.jsx`
  - `ProfesoresGuiaPanel.jsx`
- **Rutas en `App.jsx`**:
  - `/boletin` (se mantiene el boletín individual actual y se enlaza a configuración / lotes)
  - `/boletines/configuracion` (protegida con `ROLE_GROUPS.ACADEMICO_LECTURA` que equivale a `director`, `directivo_red`, `sistemas`, `administrador`, `coordinador`, `secretaria` — excluye `docente`, `cajero`, `cobranza`)
- **Flujo completo de Fases 1–4**: `Configuración` → `Selección de estudiantes` → `Validación / Checklist` → `Vista previa` → `Aprobación (Director)` → `Publicación (Director)`.
- **Responsive obligatorio**: validado en `360×640`, `768×1024`, `1366×768` y `1920×1080`, sin scroll horizontal en `body`, usando solo breakpoints estándar de Tailwind v4 (`sm`, `md`, `lg`, `xl`).

---

## 6. Línea Base de Pruebas (Fase 0)

| Suite | Comando | Resultado |
|---|---|---|
| Frontend unitarias (Vitest) | `cd octopus-frontend && npm test` | **PASS** — 62 archivos, 324 pruebas pasadas (incluye `boletinPdf.test.js`, `calificaciones.test.js`, `academico.service.test.js`, `ModalLapso.test.jsx`). |
| Backend académico (Django) | `cd octopus-api && python manage.py test academico --verbosity=1` | **196/201 PASS** (5 errores preexistentes fuera de alcance en `AsistenciaEdicionRetroactivaRolesTests` (`rol='docente'`) y `AsistenciaSincroniaPanelDocenteTests`: `IndexError` al leer lista de asistencia como docente en la rama base `fff29a86`). Toda la suite de `test_calificaciones`, `test_permissions`, `test_fase3_multisede`, `test_periodos_escolares`, `test_fase7_cierre_periodo`, `test_migracion_calificaciones` y `CierreLapsoSeguroTests` pasó al 100%. |

---

## 7. Deuda Técnica Detectada Fuera de Alcance (para `NOTAS_TECNICAS.md`)

1. `BoletinView` (L2020) y `construir_snapshot_cierre` (L192) usan `ConfiguracionSistema.objects.first()` en vez de resolver `alumno.sede.configuracion` en multi-sede.
2. En `BoletinView` con lapso cerrado, el retorno directo del snapshot de `CierreLapso` omite `materia_queryset_para` cuando consulta un docente.
3. `multisede.models.PermisoSede.ROLES` no incluye `'coordinador'` ni `'docente'` en `choices`, pese a que `academico/permissions.py` exige `PermisoSede` en multi-sede.
4. En `useBoletin.js`, cambiar `periodoId`/`sedeId` no resetea `alumnoSeleccionado` y `buscarAlumnos` no filtra por `periodo_id`/`sede`.
5. En `portal-docente/`, las listas de navegación están duplicadas entre `DocenteLayout.jsx` y `DesktopRail.jsx`.
6. En `portal/`, `useRendimientoPortal.js` re-invoca `getDashboard()` en lugar de leer `dashboardData` del `Outlet` context.


---

## 8. Registro Final de Ejecución y Certificación (Fase 6 — 2026-12-04)

| Fase | Estado | Commits | Evidencia principal |
|---|---|---|---|
| 0 — Contratos y línea base | **APROBADA** | `f6debb95` | Contrato API, matriz de permisos, deuda técnica y línea base |
| 1 — Configuración global, materias y guías | **APROBADA** | `9efc7757`, `b7beb962` | `ConfiguracionBoletin`, `OrdenMateriaBoletin`, `ProfesorGuiaSeccion`, UI responsive 4 viewports |
| 2 — Observaciones docentes y `N/E` | **APROBADA** | `f8cbc1ad`, `f40beb7f` | `ObservacionBoletin`, `ExcepcionNoEvaluado`, conflicto `409`, checklist, portal docente + `ModalExcepcionNE` |
| 3 — Lotes y PDF moderno A4 | **APROBADA** | `4ae9ad6e`, `07ae8dc8` | `LoteBoletin`, `LoteBoletinEstudiante`, redondeo `ROUND_HALF_UP`, posición competitiva `1, 1, 3`, PDF A4 1 pág./estudiante |
| 4 — Aprobación, snapshot, versiones y publicación | **APROBADA** | `d5e14c8f`, `1cbe9d99` | `VersionLoteBoletin` inmutable, `AuditoriaLoteBoletin`, ciclo exclusivo Director, corte inmediato al reabrir |
| 5 — Portal de representantes | **APROBADA** | `cc0b092a`, `3fd34376` | `PortalJWTAuthentication`, aislamiento estricto `404`, `PortalBoletines` mobile-first, navegación condicional |
| 6 — Integración final, regresión y cierre | **APROBADA** | *(commit de cierre)* | `101/101` Django PASS + `0` migraciones pendientes + suite completa Vitest PASS + `vite build` (`7.95s`) + `40/40` Playwright en 4 viewports + `graphify update .` |
