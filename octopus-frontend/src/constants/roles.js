export const ROLES = {
  DIRECTOR:      'director',
  SISTEMAS:      'sistemas',
  ADMINISTRADOR: 'administrador',
  COBRANZA:      'cobranza',
  CAJERO:        'cajero',
  SECRETARIA:    'secretaria',
  DIRECTIVO_RED: 'directivo_red',
  DOCENTE:       'docente',
  COORDINADOR:   'coordinador',
};

export const ROL_OPTIONS = [
  { value: 'director',      label: 'Director' },
  { value: 'sistemas',      label: 'Sistemas' },
  { value: 'administrador', label: 'Administrador' },
  { value: 'cobranza',      label: 'Cobranza' },
  { value: 'cajero',        label: 'Cajero' },
  { value: 'secretaria',    label: 'Secretaria' },
  { value: 'directivo_red', label: 'Directivo de Red' },
  { value: 'docente',       label: 'Docente' },
  { value: 'coordinador',   label: 'Coordinador Académico' },
];

// Roles con acceso al panel de Sistemas
export const ROLES_SISTEMAS = ['director', 'sistemas'];

// Ruta de aterrizaje dentro del panel administrativo cuando ProtectedRoute
// deniega el acceso a una ruta específica por rol (fallback "in-panel").
// 'docente' apunta fuera del panel porque, con el login unificado, un
// docente ya no tiene ninguna ruta propia dentro de MainLayout — antes
// apuntaba a '/alumnos', una ruta que STAFF_SEDE tampoco le permitía ver
// (fallback roto que nunca se ejercitó porque el docente ni siquiera podía
// loguearse aquí).
export const FIRST_ACCESSIBLE_ROUTE = {
  'director': '/dashboard',
  'cobranza': '/dashboard',
  'administrador': '/dashboard',
  // 'sistemas' quedó restringido a los módulos de administración del
  // sistema (Sistemas, Configuración, Notificaciones)
  // — ya no tiene acceso a /cobranza/dashboard.
  'sistemas': '/sistemas',
  'secretaria': '/inscripciones',
  'cajero': '/cobranza',
  'directivo_red': '/multisede',
  'docente': '/portal-docente',
  'coordinador': '/alumnos',
};

// Ruta de aterrizaje justo después del login — antes de esto cada portal
// (docente/cantina) redirigía manualmente dentro de su propia página de
// login; ahora que el login es único, el destino se decide acá según el
// rol embebido en el JWT.
export const ROLE_REDIRECT_MAP = {
  docente: '/portal-docente',
  cajero: '/cantina',
};

export const getLandingRoute = (rol) => ROLE_REDIRECT_MAP[rol] || FIRST_ACCESSIBLE_ROUTE[rol] || '/dashboard';

// Clases Tailwind para el badge de rol en tablas
export const getRolStyle = (rol) => {
  switch (rol) {
    case 'director':      return 'bg-slate-800 text-white';
    case 'sistemas':      return 'bg-blue-100 text-blue-700';
    case 'administrador': return 'bg-purple-100 text-purple-700';
    case 'cobranza':      return 'bg-orange-100 text-orange-700';
    case 'cajero':        return 'bg-green-100 text-green-700';
    case 'secretaria':    return 'bg-teal-100 text-teal-700';
    case 'directivo_red': return 'bg-indigo-100 text-indigo-700';
    case 'docente':       return 'bg-yellow-100 text-yellow-700';
    case 'coordinador':   return 'bg-pink-100 text-pink-700';
    default:              return 'bg-gray-100 text-gray-500';
  }
};

// Grupos semánticos — usar estos en las rutas, no strings sueltos
//
// 'sistemas' no participa de los grupos operativos generales. Su inclusión
// explícita en capacidades académicas refleja el contrato del backend para
// administración técnica y gestión de lapsos.
export const ROLE_GROUPS = {
  // Solo administración central
  ADMIN_CENTRAL: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR],

  // Admin + roles operativos que necesitan ver finanzas
  FINANZAS: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA],

  // Finanzas + cajero (acceso a caja pero no a configuración)
  CAJA: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA, ROLES.CAJERO],

  // Secretaría + administración (gestión de alumnos/inscripciones)
  SECRETARIA_ADMIN: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.SECRETARIA],

  // Todos los roles operativos (cualquier staff de la sede)
  STAFF_SEDE: [
    ROLES.DIRECTOR, ROLES.ADMINISTRADOR,
    ROLES.SECRETARIA, ROLES.COBRANZA, ROLES.CAJERO,
  ],

  // Gestión multi-sede
  RED_DIRECTIVA: [ROLES.DIRECTIVO_RED, ROLES.DIRECTOR],
  SOLO_RED: [ROLES.DIRECTIVO_RED],

  // Acceso a representantes (secretaría + caja + cobranza)
  ATENCION_FAMILIAS: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.SECRETARIA, ROLES.CAJERO, ROLES.COBRANZA],

  // Crear/editar representantes — debe coincidir exactamente con
  // authentication/views.py::IsSystemAdminOrDirector (secretaria/views.py
  // RepresentanteViewSet.get_permissions: create/update/partial_update).
  REPRESENTANTES_EDITAR: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.SISTEMAS],

  // Eliminar representantes (soft-delete) y eliminación definitiva manual —
  // debe coincidir exactamente con secretaria/views.py::IsFinanzasOrAbove
  // (RepresentanteViewSet.get_permissions: destroy/eliminar_definitivo_manual).
  REPRESENTANTES_ELIMINAR: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA],

  // Crear/editar datos de contacto del representante — debe coincidir con
  // secretaria/views.py::IsSecretariaOrAbove (RepresentanteViewSet.get_permissions:
  // create/update/partial_update). La carga del Proyecto de Inversión sigue
  // siendo solo REPRESENTANTES_EDITAR (es financiera).
  REPRESENTANTES_CRUD: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.SISTEMAS, ROLES.SECRETARIA],

  // Activar, desactivar y restablecer acceso al Portal de Representantes —
  // debe coincidir exactamente con portal/views.py::ActivarPortalRepresentanteView.
  PORTAL_REPRESENTANTES: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.SISTEMAS, ROLES.COBRANZA],

  // Morosos y Cobros WhatsApp: personal que cobra. La secretaria no cobra, así
  // que no ve montos adeudados (coincide con authentication/views.py::EsPersonalCobranza).
  MORA: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.CAJERO, ROLES.COBRANZA],

  // Capacidades del módulo académico. Estas listas son la única fuente de
  // verdad del router, el menú y los controles de las páginas; la autoridad
  // final sigue siendo el backend y su scoping por sede.
  ACADEMICO_LECTURA: [
    ROLES.DIRECTOR, ROLES.SISTEMAS, ROLES.ADMINISTRADOR,
    ROLES.SECRETARIA, ROLES.DIRECTIVO_RED, ROLES.COORDINADOR,
  ],

  // Crear/editar materias, docentes y horarios.
  ACADEMICO_GESTION: [
    ROLES.DIRECTOR, ROLES.DIRECTIVO_RED, ROLES.SISTEMAS,
    ROLES.ADMINISTRADOR, ROLES.COORDINADOR,
  ],

  // Captura operativa de notas y asistencia desde el panel. Los docentes
  // conservan su portal separado y nunca entran a estas rutas administrativas.
  ACADEMICO_REGISTRO: [
    ROLES.DIRECTOR, ROLES.SISTEMAS, ROLES.ADMINISTRADOR,
    ROLES.SECRETARIA, ROLES.DIRECTIVO_RED, ROLES.COORDINADOR,
  ],

  // Reportes de rendimiento agregados: comparten la capacidad administrativa
  // del backend y no están disponibles para secretaría.
  ACADEMICO_ANALITICA: [
    ROLES.DIRECTOR, ROLES.DIRECTIVO_RED, ROLES.SISTEMAS,
    ROLES.ADMINISTRADOR, ROLES.COORDINADOR,
  ],

  // Gestión de lapsos (creación, edición, cierre y reapertura) — coincide con
  // academico/views.py::ROLES_LAPSOS_GESTION.
  LAPSOS_GESTION: [ROLES.DIRECTOR, ROLES.SISTEMAS, ROLES.COORDINADOR, ROLES.SECRETARIA],

  // Acceso total al Consejo de Evaluación y ajustes de notas — coincide con
  // consejo_evaluacion/permissions.py::ROLES_CONSEJO_GESTION.
  CONSEJO_GESTION: [
    ROLES.DIRECTOR, ROLES.DIRECTIVO_RED, ROLES.SISTEMAS,
    ROLES.ADMINISTRADOR, ROLES.COORDINADOR, ROLES.SECRETARIA,
  ],

  // Docente: solo banco de estudiantes, representantes e inscripciones
  DOCENTE: [ROLES.DOCENTE],

  // Todos los roles del sistema
  TODOS: Object.values(ROLES),

  // Dashboard: bloque "Solvencia por grado" — director, administrador,
  // cobranza y sistemas. Nota: 'sistemas' normalmente NO participa de estos
  // grupos (ver comentario arriba), pero el requerimiento de este bloque lo
  // pide explícitamente en la lista de roles con acceso.
  SOLVENCIA_DASHBOARD: [ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA, ROLES.SISTEMAS],
};
