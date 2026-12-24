import { lazy, Suspense } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, Outlet } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { ToastContainer } from 'react-toastify';
import { ROLE_GROUPS, ROLES } from './constants/roles';
import AppProviders from './components/AppProviders';
import ProtectedRoute from './components/ProtectedRoute';
import PortalProtectedRoute from './portal/components/PortalProtectedRoute';
import PortalLayout from './portal/components/PortalLayout';
import DocenteLayout from './portal-docente/components/DocenteLayout';
import CantinaLayout from './cantina/components/CantinaLayout';
import MainLayout from './components/MainLayout';
import BrandingHead from './components/BrandingHead';
import RouteErrorBoundary from './components/ui/RouteErrorBoundary';

// ── Portal de Representantes ──────────────────────────────────────────────────
const PortalLogin              = lazy(() => import('./portal/pages/PortalLogin'));
const PortalOlvideContrasena   = lazy(() => import('./portal/pages/PortalOlvideContrasena'));
const PortalRestablecerContrasena = lazy(() => import('./portal/pages/PortalRestablecerContrasena'));
const PortalDashboard          = lazy(() => import('./portal/pages/PortalDashboard'));
const PortalHistorialPagos     = lazy(() => import('./portal/pages/PortalHistorialPagos'));
const PortalCambiarContrasena  = lazy(() => import('./portal/pages/PortalCambiarContrasena'));
const PortalComunicaciones     = lazy(() => import('./portal/pages/PortalComunicaciones'));
const PortalMensajes           = lazy(() => import('./portal/pages/PortalMensajes'));
const PortalRendimiento        = lazy(() => import('./portal/pages/PortalRendimiento'));
const PortalBoletines          = lazy(() => import('./portal/pages/PortalBoletines'));
const PortalPlanEvaluacion     = lazy(() => import('./portal/pages/PortalPlanEvaluacion'));
const PortalPerfil             = lazy(() => import('./portal/pages/PortalPerfil'));
const PortalCantina            = lazy(() => import('./portal/pages/PortalCantina'));

// ── Panel administrativo ──────────────────────────────────────────────────────
const Login                    = lazy(() => import('./pages/Login'));
const Dashboard                = lazy(() => import('./pages/Dashboard'));
const MultiSedeDashboard       = lazy(() => import('./pages/MultiSedeDashboard'));
const SedeDetalle              = lazy(() => import('./pages/SedeDetalle'));
const GestionSedes             = lazy(() => import('./pages/GestionSedes'));
const Inscripciones            = lazy(() => import('./pages/Inscripciones'));
const CobranzaDashboard        = lazy(() => import('./pages/CobranzaDashboard'));
const Cobranza                 = lazy(() => import('./pages/Cobranza'));
const Comprobantes             = lazy(() => import('./pages/Comprobantes'));
const RevisionComprobantes     = lazy(() => import('./pages/RevisionComprobantes'));
const RevisarComprobante       = lazy(() => import('./pages/RevisarComprobante'));
const PlantillasAvisosPortal   = lazy(() => import('./pages/PlantillasAvisosPortal'));
const ConsultaSolvencia        = lazy(() => import('./pages/ConsultaSolvencia'));
const ListaAlumnos             = lazy(() => import('./pages/ListaAlumnos'));
const ConsultaInscripcion      = lazy(() => import('./pages/ConsultaInscripcion'));
const Preinscripcion           = lazy(() => import('./pages/Preinscripcion'));
const Grados                   = lazy(() => import('./pages/Grados'));
const Morosos                  = lazy(() => import('./pages/Morosos'));
const PlantillasWhatsApp       = lazy(() => import('./pages/PlantillasWhatsApp'));
const HistorialMensajesWhatsApp = lazy(() => import('./pages/HistorialMensajesWhatsApp'));
const Representantes           = lazy(() => import('./pages/Representantes'));
const Reportes                 = lazy(() => import('./pages/Reportes'));
const Sistemas                 = lazy(() => import('./pages/Sistemas'));
const Nomina                   = lazy(() => import('./pages/Nomina'));
const Pagos                    = lazy(() => import('./pages/Pagos'));
const Recibos                  = lazy(() => import('./pages/Recibos'));
const EgresosLayout            = lazy(() => import('./pages/EgresosLayout'));
const Egresos                  = lazy(() => import('./pages/Egresos'));
const EgresoForm               = lazy(() => import('./pages/EgresoForm'));
const EgresoDetalle            = lazy(() => import('./pages/EgresoDetalle'));
const ReportesEgresos          = lazy(() => import('./pages/ReportesEgresos'));
const TableroEgresos           = lazy(() => import('./pages/TableroEgresos'));
const Proveedores              = lazy(() => import('./pages/Proveedores'));
const CuentasPorPagar          = lazy(() => import('./pages/CuentasPorPagar'));
const CuentaPorPagarForm       = lazy(() => import('./pages/CuentaPorPagarForm'));
const CuentaPorPagarDetalle    = lazy(() => import('./pages/CuentaPorPagarDetalle'));
const TableroCuentasPorPagar   = lazy(() => import('./pages/TableroCuentasPorPagar'));
const CalendarioPagos          = lazy(() => import('./pages/CalendarioPagos'));
const ReportesCuentasPorPagar  = lazy(() => import('./pages/ReportesCuentasPorPagar'));
const PlantillasRecurrentes    = lazy(() => import('./pages/PlantillasRecurrentes'));
const ConfiguracionRecordatorios = lazy(() => import('./pages/ConfiguracionRecordatorios'));
const Conciliador              = lazy(() => import('./pages/Conciliador'));
const Auditoria                = lazy(() => import('./pages/Auditoria'));
const Configuracion            = lazy(() => import('./pages/Configuracion'));
const ConfiguracionNotificaciones = lazy(() => import('./pages/ConfiguracionNotificaciones'));
const CobranzaInteligenteGestion = lazy(() => import('./pages/CobranzaInteligenteGestion'));
const CobranzaInteligenteDashboard = lazy(() => import('./pages/CobranzaInteligenteDashboard'));
const CobranzaInteligenteConversacion = lazy(() => import('./pages/CobranzaInteligenteConversacion'));
const PlantillasConstancias    = lazy(() => import('./pages/constancias/PlantillasConstancias'));
const PlantillaEditorConstancia = lazy(() => import('./pages/constancias/PlantillaEditorConstancia'));
const EmisionConstancias       = lazy(() => import('./pages/constancias/EmisionConstancias'));
const HistoricoConstancias     = lazy(() => import('./pages/constancias/HistoricoConstancias'));
const FirmanteConstancias      = lazy(() => import('./pages/constancias/FirmanteConstancias'));
const CobrosConstancias        = lazy(() => import('./pages/constancias/CobrosConstancias'));

// ── Módulo Académico ──────────────────────────────────────────────────────────
const Notas                    = lazy(() => import('./pages/Notas'));
const Boletin                  = lazy(() => import('./pages/Boletin'));
const ConfiguracionBoletines   = lazy(() => import('./pages/boletines/ConfiguracionBoletines'));
const LotesBoletines           = lazy(() => import('./pages/boletines/LotesBoletines'));
const Asistencia               = lazy(() => import('./pages/Asistencia'));
const Horarios                 = lazy(() => import('./pages/Horarios'));
const PaquetesHorario           = lazy(() => import('./pages/PaquetesHorario'));
const Materias                 = lazy(() => import('./pages/Materias'));
const Docentes                 = lazy(() => import('./pages/Docentes'));
const Incidentes               = lazy(() => import('./pages/Incidentes'));
const Rendimiento              = lazy(() => import('./pages/Rendimiento'));
const ConsejoEvaluacion        = lazy(() => import('./pages/ConsejoEvaluacion'));
const PeriodosEscolares        = lazy(() => import('./pages/PeriodosEscolares'));

// ── Módulo Comunicación ────────────────────────────────────────────────────────
const Comunicacion             = lazy(() => import('./pages/Comunicacion'));

// ── Portal Docente (login unificado con el resto del staff — ver /login) ──────
const DocenteDashboard         = lazy(() => import('./portal-docente/pages/DocenteDashboard'));
const DocenteMaterias          = lazy(() => import('./portal-docente/pages/DocenteMaterias'));
const DocenteMateriaDetalle    = lazy(() => import('./portal-docente/pages/DocenteMateriaDetalle'));
const DocenteMensajes          = lazy(() => import('./portal-docente/pages/DocenteMensajes'));
const DocenteIncidentes        = lazy(() => import('./portal-docente/pages/DocenteIncidentes'));
const DocenteCambiarContrasena = lazy(() => import('./portal-docente/pages/DocenteCambiarContrasena'));
const DocentePerfil            = lazy(() => import('./portal-docente/pages/DocentePerfil'));
const DocenteConsejoEvaluacion = lazy(() => import('./portal-docente/pages/DocenteConsejoEvaluacion'));
const DocenteObservacionesBoletin = lazy(() => import('./portal-docente/pages/DocenteObservacionesBoletin'));

// ── Módulo Cantina (login unificado con el resto del staff — ver /login) ──────
const CantinaPOS               = lazy(() => import('./cantina/pages/CantinaPOS'));
const CantinaInventario        = lazy(() => import('./cantina/pages/CantinaInventario'));
const CantinaTarjetas          = lazy(() => import('./cantina/pages/CantinaTarjetas'));
const CantinaCierreCaja        = lazy(() => import('./cantina/pages/CantinaCierreCaja'));
const CantinaReportes          = lazy(() => import('./cantina/pages/CantinaReportes'));
const CantinaMorosos           = lazy(() => import('./cantina/pages/CantinaMorosos'));
const CantinaCuentasPorCobrar  = lazy(() => import('./cantina/pages/CantinaCuentasPorCobrar'));
const PlantillasRecordatorioCxc = lazy(() => import('./cantina/pages/PlantillasRecordatorioCxc'));
// Auditoría de Cantina — exclusiva del Director (PLAN_AUDITORIA_CANTINA.md)
const AuditoriaPanel           = lazy(() => import('./cantina/auditoria/pages/AuditoriaPanel'));
const AuditoriaCierres         = lazy(() => import('./cantina/auditoria/pages/AuditoriaCierres'));
const AuditoriaCierreDetalle   = lazy(() => import('./cantina/auditoria/pages/AuditoriaCierreDetalle'));
const AuditoriaReportes        = lazy(() => import('./cantina/auditoria/pages/AuditoriaReportes'));
const AuditoriaBitacora        = lazy(() => import('./cantina/auditoria/pages/AuditoriaBitacora'));

// ── 404 ───────────────────────────────────────────────────────────────────────
const NotFound                 = lazy(() => import('./pages/NotFound'));

const SuspenseFallback = () => (
  <div
    className="flex flex-col gap-3 justify-center items-center min-h-[100dvh]"
    style={{ background: 'var(--bg)' }}
  >
    <Loader2 className="animate-spin" size={32} style={{ color: 'var(--pb)' }} />
    <span className="text-sm font-medium" style={{ color: 'var(--jet-mid)' }}>
      Cargando...
    </span>
  </div>
);

function App() {
  return (
    <AppProviders>
      <Router>
        <BrandingHead />
        <RouteErrorBoundary>
          <Suspense fallback={<SuspenseFallback />}>
          <Routes>

            {/* ── Portal de Representantes ── */}
            <Route path="/portal/login" element={<PortalLogin />} />
            <Route path="/portal/olvide-contrasena" element={<PortalOlvideContrasena />} />
            <Route path="/portal/restablecer-password" element={<PortalRestablecerContrasena />} />
            <Route
              path="/portal"
              element={
                <PortalProtectedRoute>
                  <PortalLayout />
                </PortalProtectedRoute>
              }
            >
              <Route index element={<PortalDashboard />} />
              <Route path="historial" element={<PortalHistorialPagos />} />
              <Route path="cambiar-contrasena" element={<PortalCambiarContrasena />} />
              <Route path="comunicaciones" element={<PortalComunicaciones />} />
              <Route path="mensajes" element={<PortalMensajes />} />
              <Route path="rendimiento" element={<PortalRendimiento />} />
              <Route path="boletines" element={<PortalBoletines />} />
              <Route path="plan-evaluacion" element={<PortalPlanEvaluacion />} />
              <Route path="perfil" element={<PortalPerfil />} />
              <Route path="cantina" element={<PortalCantina />} />
            </Route>

            {/* ── Portal Docente (login unificado — ver /login) ── */}
            <Route
              path="/portal-docente"
              element={
                <ProtectedRoute allowedRoles={[ROLES.DOCENTE]}>
                  <DocenteLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<DocenteDashboard />} />
              <Route path="materias" element={<DocenteMaterias />} />
              <Route path="materias/:materiaId" element={<DocenteMateriaDetalle />} />
              <Route path="mensajes" element={<DocenteMensajes />} />
              <Route path="incidentes" element={<DocenteIncidentes />} />
              <Route path="cambiar-contrasena" element={<DocenteCambiarContrasena />} />
              <Route path="perfil" element={<DocentePerfil />} />
              <Route path="consejo-evaluacion" element={<DocenteConsejoEvaluacion />} />
              <Route path="observaciones-boletin" element={<DocenteObservacionesBoletin />} />
            </Route>

            {/* ── Cantina (login unificado — ver /login) ── */}
            <Route
              path="/cantina"
              element={
                <ProtectedRoute allowedRoles={['cajero', 'administrador', 'director']}>
                  <CantinaLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<Navigate to="inventario" replace />} />
              {/* Decisión explícita del cliente: el Cajero opera la cantina de
                  punta a punta (inventario, tarjetas, reportes incluidos), no
                  solo POS/Cierre como asumía el borrador original de
                  cantina.md §2/§6.1 — todas las rutas usan el mismo set de
                  roles. */}
              <Route path="inventario" element={<CantinaInventario />} />
              <Route path="pos" element={<CantinaPOS />} />
              <Route path="tarjetas" element={<CantinaTarjetas />} />
              <Route path="cierre" element={<CantinaCierreCaja />} />
              <Route path="reportes" element={<CantinaReportes />} />
              <Route path="morosos" element={<CantinaMorosos />} />
              <Route path="cuentas" element={<CantinaCuentasPorCobrar />} />
              <Route path="recordatorios" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <PlantillasRecordatorioCxc />
                </ProtectedRoute>
              } />
              {/* La Auditoría de Cantina vive en el panel administrativo
                  (/auditoria-cantina); la ruta vieja redirige allí. */}
              <Route path="auditoria/*" element={<Navigate to="/auditoria-cantina" replace />} />
            </Route>

            {/* ── Autenticación admin ── */}
            <Route path="/login" element={<Login />} />

            {/* ── Panel administrativo (requiere auth) ── */}
            <Route
              element={
                <ProtectedRoute>
                  <MainLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<Navigate to="/dashboard" replace />} />
              <Route path="dashboard" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA, ROLES.DIRECTIVO_RED]}>
                  <Dashboard />
                </ProtectedRoute>
              } />

              {/* Multi-Sede */}
              <Route path="multisede" element={
                <ProtectedRoute allowedRoles={[...ROLE_GROUPS.RED_DIRECTIVA, ROLES.SISTEMAS]}>
                  <MultiSedeDashboard />
                </ProtectedRoute>
              } />
              <Route path="multisede/:sedeId" element={
                <ProtectedRoute allowedRoles={[...ROLE_GROUPS.RED_DIRECTIVA, ROLES.SISTEMAS]}>
                  <SedeDetalle />
                </ProtectedRoute>
              } />
              <Route path="sedes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.RED_DIRECTIVA}>
                  <GestionSedes />
                </ProtectedRoute>
              } />

              {/* Gestión de alumnos */}
              <Route path="inscripciones" element={
                <ProtectedRoute allowedRoles={[...ROLE_GROUPS.SECRETARIA_ADMIN, ROLES.COBRANZA]}>
                  <Inscripciones />
                </ProtectedRoute>
              } />
              <Route path="alumnos" element={
                <ProtectedRoute allowedRoles={[...ROLE_GROUPS.STAFF_SEDE, ROLES.COORDINADOR]}>
                  <ListaAlumnos />
                </ProtectedRoute>
              } />
              <Route path="grados" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.SECRETARIA_ADMIN}>
                  <Grados />
                </ProtectedRoute>
              } />
              <Route path="consulta-inscripcion" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.TODOS.filter(r => r !== ROLES.SISTEMAS)}>
                  <ConsultaInscripcion />
                </ProtectedRoute>
              } />
              <Route path="preinscripcion" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.SECRETARIA_ADMIN}>
                  <Preinscripcion />
                </ProtectedRoute>
              } />
              <Route path="representantes" element={
                <ProtectedRoute allowedRoles={[...ROLE_GROUPS.ATENCION_FAMILIAS, ROLES.SISTEMAS]}>
                  <Representantes />
                </ProtectedRoute>
              } />
              <Route path="morosos" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.MORA}>
                  <Morosos />
                </ProtectedRoute>
              } />
              <Route path="cobranza/plantillas-whatsapp" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.MORA}>
                  <PlantillasWhatsApp />
                </ProtectedRoute>
              } />
              <Route path="cobranza/historial-whatsapp" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.MORA}>
                  <HistorialMensajesWhatsApp />
                </ProtectedRoute>
              } />

              {/* Cobranza */}
              <Route path="cobranza/dashboard" element={
                <ProtectedRoute allowedRoles={[...ROLE_GROUPS.FINANZAS, ROLES.DIRECTIVO_RED]}>
                  <CobranzaDashboard />
                </ProtectedRoute>
              } />
              <Route path="cobranza" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.CAJA}>
                  <Cobranza />
                </ProtectedRoute>
              } />
              <Route path="comprobantes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.CAJA}>
                  <Comprobantes />
                </ProtectedRoute>
              } />
              <Route path="comprobantes/revision" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.SISTEMAS, ROLES.ADMINISTRADOR, ROLES.COBRANZA]}>
                  <RevisionComprobantes />
                </ProtectedRoute>
              } />
              <Route path="comprobantes/revision/:id" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.SISTEMAS, ROLES.ADMINISTRADOR, ROLES.COBRANZA]}>
                  <RevisarComprobante />
                </ProtectedRoute>
              } />
              <Route path="cobranza/avisos-portal" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.SISTEMAS, ROLES.ADMINISTRADOR, ROLES.COBRANZA]}>
                  <PlantillasAvisosPortal />
                </ProtectedRoute>
              } />
              <Route path="cobranza/solvencia" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.TODOS.filter(r => r !== ROLES.SISTEMAS)}>
                  <ConsultaSolvencia />
                </ProtectedRoute>
              } />
              <Route path="conciliador" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.FINANZAS}>
                  <Conciliador />
                </ProtectedRoute>
              } />
              <Route path="recibos" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <Recibos />
                </ProtectedRoute>
              } />

              {/* Egresos: acceso exclusivo de administrador y director */}
              <Route element={<EgresosLayout />}>
              <Route path="egresos" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <Egresos />
                </ProtectedRoute>
              } />
              <Route path="egresos/reportes" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <ReportesEgresos />
                </ProtectedRoute>
              } />              <Route path="egresos/tablero" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <TableroEgresos />
                </ProtectedRoute>
              } /><Route path="cuentas-por-pagar" element={<ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}><CuentasPorPagar /></ProtectedRoute>} /><Route path="cuentas-por-pagar/tablero" element={<ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}><TableroCuentasPorPagar /></ProtectedRoute>} /><Route path="cuentas-por-pagar/calendario" element={<ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}><CalendarioPagos /></ProtectedRoute>} /><Route path="cuentas-por-pagar/reportes" element={<ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}><ReportesCuentasPorPagar /></ProtectedRoute>} /><Route path="cuentas-por-pagar/recurrentes" element={<ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}><PlantillasRecurrentes /></ProtectedRoute>} /><Route path="cuentas-por-pagar/configuracion" element={<ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}><ConfiguracionRecordatorios /></ProtectedRoute>} />
              </Route>              <Route path="egresos/nuevo" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <EgresoForm />
                </ProtectedRoute>
              } />              <Route path="egresos/:id" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <EgresoDetalle />
                </ProtectedRoute>
              } />
              <Route path="proveedores" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <Proveedores />
                </ProtectedRoute>
              } />
                            <Route path="cuentas-por-pagar/nueva" element={<ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}><CuentaPorPagarForm /></ProtectedRoute>} />
                                                                                    <Route path="cuentas-por-pagar/:id" element={<ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}><CuentaPorPagarDetalle /></ProtectedRoute>} />

              {/* Constancias */}
              <Route path="constancias/plantillas" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.SECRETARIA_ADMIN}>
                  <PlantillasConstancias />
                </ProtectedRoute>
              } />
              <Route path="constancias/plantillas/nueva" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <PlantillaEditorConstancia />
                </ProtectedRoute>
              } />
              <Route path="constancias/plantillas/:id/editar" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <PlantillaEditorConstancia />
                </ProtectedRoute>
              } />
              <Route path="constancias/emitir" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.SECRETARIA_ADMIN}>
                  <EmisionConstancias />
                </ProtectedRoute>
              } />
              <Route path="constancias/historico" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.SECRETARIA_ADMIN}>
                  <HistoricoConstancias />
                </ProtectedRoute>
              } />
              <Route path="constancias/firmante" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <FirmanteConstancias />
                </ProtectedRoute>
              } />
              <Route path="constancias/cobros" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <CobrosConstancias />
                </ProtectedRoute>
              } />


              {/* Reportes y nómina */}
              <Route path="reportes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.FINANZAS}>
                  <Reportes />
                </ProtectedRoute>
              } />
              <Route path="nomina" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <Nomina />
                </ProtectedRoute>
              } />
              <Route path="pagos" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ADMIN_CENTRAL}>
                  <Pagos />
                </ProtectedRoute>
              } />

              {/* Administración del sistema */}
              <Route path="sistemas" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.SISTEMAS]}>
                  <Sistemas />
                </ProtectedRoute>
              } />
              <Route path="auditoria" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR]}>
                  <Auditoria />
                </ProtectedRoute>
              } />
              {/* Auditoría de Cantina: módulo del panel, exclusivo del
                  Director (supervisa sin operar la caja). Cajero,
                  administrador y demás roles quedan fuera; el backend exige
                  lo mismo (EsDirector). */}
              <Route
                path="auditoria-cantina"
                element={
                  <ProtectedRoute allowedRoles={[ROLES.DIRECTOR]}>
                    <Outlet />
                  </ProtectedRoute>
                }
              >
                <Route index element={<Navigate to="panel" replace />} />
                <Route path="panel" element={<AuditoriaPanel />} />
                <Route path="cierres" element={<AuditoriaCierres />} />
                <Route path="cierres/:id" element={<AuditoriaCierreDetalle />} />
                <Route path="reportes" element={<AuditoriaReportes />} />
                <Route path="bitacora" element={<AuditoriaBitacora />} />
              </Route>
              <Route path="configuracion" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.SISTEMAS]}>
                  <Configuracion />
                </ProtectedRoute>
              } />
              <Route path="configuracion/notificaciones" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.SISTEMAS]}>
                  <ConfiguracionNotificaciones />
                </ProtectedRoute>
              } />
              <Route path="cobranza/inteligente" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA, ROLES.CAJERO, ROLES.SISTEMAS]}>
                  <CobranzaInteligenteDashboard />
                </ProtectedRoute>
              } />
              <Route path="cobranza/inteligente/gestion" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA, ROLES.CAJERO, ROLES.SISTEMAS]}>
                  <CobranzaInteligenteGestion />
                </ProtectedRoute>
              } />
              <Route path="cobranza/inteligente/representantes/:id" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR, ROLES.COBRANZA, ROLES.CAJERO, ROLES.SISTEMAS]}>
                  <CobranzaInteligenteConversacion />
                </ProtectedRoute>
              } />
              <Route path="cobranza/inteligente/resultados" element={<Navigate to="/cobranza/inteligente" replace />} />
              {/* El toggle vive ahora dentro de Configuración */}
              <Route path="configuracion/cobranza-inteligente" element={
                <Navigate to={{ pathname: '/configuracion', hash: '#cobranza-inteligente' }} replace />
              } />

              {/* Módulo Académico */}
              <Route path="configuracion/periodos-escolares" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_GESTION}>
                  <PeriodosEscolares />
                </ProtectedRoute>
              } />
              <Route path="notas" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Notas />
                </ProtectedRoute>
              } />
              <Route path="boletin" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Boletin />
                </ProtectedRoute>
              } />
              <Route path="boletines/configuracion" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <ConfiguracionBoletines />
                </ProtectedRoute>
              } />
              <Route path="boletines/lotes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <LotesBoletines />
                </ProtectedRoute>
              } />
              <Route path="asistencia" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Asistencia />
                </ProtectedRoute>
              } />
              <Route path="horarios" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Horarios />
                </ProtectedRoute>
              } />
              <Route path="horarios/paquetes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_GESTION}>
                  <PaquetesHorario />
                </ProtectedRoute>
              } />
              <Route path="materias" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Materias />
                </ProtectedRoute>
              } />
              <Route path="docentes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Docentes />
                </ProtectedRoute>
              } />
              <Route path="incidentes" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_LECTURA}>
                  <Incidentes />
                </ProtectedRoute>
              } />
              <Route path="rendimiento" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.ACADEMICO_ANALITICA}>
                  <Rendimiento />
                </ProtectedRoute>
              } />
              <Route path="consejo-evaluacion" element={
                <ProtectedRoute allowedRoles={ROLE_GROUPS.CONSEJO_GESTION}>
                  <ConsejoEvaluacion />
                </ProtectedRoute>
              } />

              {/* Módulo Comunicación */}
              <Route path="comunicacion" element={
                <ProtectedRoute allowedRoles={[ROLES.DIRECTOR, ROLES.ADMINISTRADOR]}>
                  <Comunicacion />
                </ProtectedRoute>
              } />

              {/* 404 dentro del panel */}
              <Route path="*" element={<NotFound />} />
            </Route>

            {/* 404 global (rutas fuera del panel) */}
            <Route path="*" element={<Navigate to="/login" replace />} />

          </Routes>
          </Suspense>
        </RouteErrorBoundary>

        <ToastContainer
          position="bottom-right"
          autoClose={5500}
          hideProgressBar={false}
          newestOnTop
          closeOnClick
          pauseOnFocusLoss
          draggable
          pauseOnHover
          theme="light"
        />
      </Router>
    </AppProviders>
  );
}

export default App;
