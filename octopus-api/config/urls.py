from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from authentication.cookie_views import CookieTokenObtainPairView, CookieTokenRefreshView
from authentication.views import LogoutView
from pagos_comunes.media_views import ComprobanteProtegidoView
from .views import healthcheck

urlpatterns = [
    path('api/health/', healthcheck, name='healthcheck'),
    path('admin/', admin.site.urls),
    path('api/token/', CookieTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', CookieTokenRefreshView.as_view(), name='token_refresh'),
    # Debe vivir bajo /api/token/: la cookie refresh_token está limitada a
    # ese Path y el navegador no la enviaría a /api/authentication/logout/.
    path('api/token/logout/', LogoutView.as_view(), name='token_logout'),
    path('api/authentication/', include('authentication.urls')),
    path('api/usuarios/', include('usuarios.urls')),
    path('api/secretaria/', include('secretaria.urls')),
    path('api/cobranza/', include('cobranza.urls')),
    path('api/finanzas/', include('finanzas.urls')),
    path('api/egresos/', include('egresos.urls')),
    path('api/cuentas-por-pagar/', include('cuentas_pagar.urls')),
    path('api/nomina/', include('nomina.urls')),
    path('api/rrhh/', include('rrhh.urls')),
    path('api/constancias/', include('constancias.urls')),
    path('api/portal/', include('portal.urls')),
    path('api/portal/comunicacion/', include('comunicacion.urls_portal')),
    path('api/academico/', include('academico.urls')),
    path('api/consejo-evaluacion/', include('consejo_evaluacion.urls')),
    path('api/portal/academico/', include('academico.urls_portal')),
    path('api/portal-docente/', include('academico.urls_portal_docente')),
    path('api/comunicacion/', include('comunicacion.urls')),
    path('api/multisede/', include('multisede.urls')),
    path('api/notificaciones/', include('notificaciones.urls')),
    path('api/portal/notificaciones/', include('notificaciones.urls_portal')),
    path('api/cantina/', include('cantina.urls')),
    path('api/dashboard-auditoria/', include('dashboard_auditoria.urls')),
    # Bajo /api/ para que nginx la reenvíe a Django (ver pagos_comunes.media_views).
    path('api/media-protegido/comprobantes/<str:filename>/', ComprobanteProtegidoView.as_view()),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
