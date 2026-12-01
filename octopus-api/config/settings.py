import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

# SEGURIDAD: SECRET_KEY debe estar definida en la variable de entorno DJANGO_SECRET_KEY.
# El fallback inseguro solo se tolera en desarrollo local; en producción la ausencia
# de la variable lanzará un error explícito (ver bloque de validación al final).
_SECRET_KEY_DEFAULT = 'django-insecure-octopus-master-key-v1-SOLO-DESARROLLO'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', _SECRET_KEY_DEFAULT)

# SEGURIDAD: el default es False para que un deploy sin configurar no quede en DEBUG.
DEBUG = os.environ.get('DJANGO_DEBUG', 'False') == 'True'
# En desarrollo (DEBUG=True, HTTP puro) la cookie NO puede ser Secure o el navegador
# la descarta y se pierde el refresh token. En producción (DEBUG=False, HTTPS) default True.
# Siempre se puede forzar con la variable de entorno AUTH_COOKIE_SECURE.
AUTH_COOKIE_SECURE = os.environ.get('AUTH_COOKIE_SECURE', 'False' if DEBUG else 'True') == 'True'

# Permite manejar listas separadas por espacios o comas desde variables de entorno
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost 127.0.0.1 [::1]').replace(',', ' ').split()

# SEGURIDAD: mismo patrón que AUTH_COOKIE_SECURE — default seguro atado a DEBUG,
# override por variable de entorno. En dev (HTTP puro) forzar estos a True rompe
# el flujo local; en producción (HTTPS detrás de nginx) deben ir en True.
SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'False' if DEBUG else 'True') == 'True'
SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'False' if DEBUG else 'True') == 'True'
CSRF_COOKIE_SECURE = os.environ.get('CSRF_COOKIE_SECURE', 'False' if DEBUG else 'True') == 'True'
# HSTS le dice al navegador que recuerde usar HTTPS con este dominio — solo tiene
# sentido si SSL ya está andando de forma estable (si no, un dominio mal configurado
# queda inaccesible hasta que expire el header). Empieza en 0 salvo que se active
# explícitamente por env var una vez confirmado que HTTPS funciona en producción.
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = os.environ.get('SECURE_HSTS_INCLUDE_SUBDOMAINS', 'False') == 'True'
SECURE_HSTS_PRELOAD = os.environ.get('SECURE_HSTS_PRELOAD', 'False') == 'True'
# nginx ya hace el TLS termination — sin esto Django no sabe que la conexión
# original era HTTPS y SECURE_SSL_REDIRECT entraría en loop de redirects.
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Sin esto, un 500 en producción (DEBUG=False) se reporta por email a ADMINS —
# si ADMINS está vacío (como aquí), el error se pierde sin dejar rastro alguno,
# ni en consola ni en journalctl. Se fuerza el traceback completo a stderr.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'loggers': {
        'django.request': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
    },
}

# Definición de Aplicaciones
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    
    # Librerías de terceros
    'rest_framework',
    'corsheaders',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'simple_history',
    'django_filters',

    # Aplicaciones locales
    'usuarios.apps.UsuariosConfig',
    'authentication',
    'secretaria',
    'cobranza',
    'nomina',
    'rrhh.apps.RrhhConfig', 
    'portal',
    'academico',
    'comunicacion.apps.ComunicacionConfig',
    'multisede.apps.MultisedeConfig',
    'notificaciones.apps.NotificacionesConfig',
    'cantina.apps.CantinaConfig',
    'constancias.apps.ConstanciasConfig',
    'finanzas.apps.FinanzasConfig',
    'egresos.apps.EgresosConfig',
    'cuentas_pagar.apps.CuentasPagarConfig',
    'consejo_evaluacion.apps.ConsejoEvaluacionConfig',

]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',  # Debe ir lo más arriba posible
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'simple_history.middleware.HistoryRequestMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'notificaciones' / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Configuración de Base de Datos.
# Dev: SQLite por defecto (cero configuración). Producción: PostgreSQL vía variables
# de entorno (ver .env.example). Basta con definir DB_ENGINE=postgresql en el .env.
if os.environ.get('DB_ENGINE') == 'postgresql':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ['DB_NAME'],
            'USER': os.environ['DB_USER'],
            'PASSWORD': os.environ['DB_PASSWORD'],
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'es-ve'
TIME_ZONE = 'America/Caracas'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# SEGURIDAD: MEDIA_URL debe tener barra inicial para evitar rutas relativas incorrectas.
# Los archivos en /media/ se sirven solo en DEBUG via static(); en producción usa nginx
# con internal redirect (X-Accel-Redirect) o S3 — nunca ejecutar scripts desde media/.
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Configuración de CORS para React + Vite
# En producción agrega el origen real mediante la variable DJANGO_CORS_ORIGINS,
# separado por espacios: DJANGO_CORS_ORIGINS="https://app.micolegio.edu.ve https://portal.micolegio.edu.ve"
_cors_extra = os.environ.get('DJANGO_CORS_ORIGINS', '').split()
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
] + [o for o in _cors_extra if o]

# Requerido para que el navegador envie la cookie HttpOnly del refresh token
CORS_ALLOW_CREDENTIALS = True

# El frontend lee de aquí el nombre de los PDF descargados (Recibo_<N°>.pdf).
CORS_EXPOSE_HEADERS = [
    'Content-Disposition',
    'X-Asistencia-Jornada-Id',
    'X-Asistencia-Version',
    'X-Asistencia-Fecha-Lectiva',
]

# Configuración de CSRF necesaria para permitir peticiones desde el frontend
_csrf_extra = os.environ.get('DJANGO_CSRF_ORIGINS', '').split()
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
] + [o for o in _csrf_extra if o]

# Configuración de DRF
REST_FRAMEWORK = {
    # Normaliza errores solo en api/cuentas-por-pagar/ y api/egresos/ (config/exception_handler.py).
    'EXCEPTION_HANDLER': 'config.exception_handler.exception_handler_octopus',
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': [
        # SEGURIDAD: rechaza tokens de usuarios del portal (rol 'representante')
        # en los endpoints administrativos. Ver authentication/authentication.py.
        'authentication.authentication.AdminJWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
        # SEGURIDAD: BasicAuthentication removido — enviaba credenciales en base64 (texto plano
        # sobre HTTP) y no es necesario para esta API JWT. SessionAuthentication se mantiene
        # para el panel admin de Django (/admin/).
    ],
    # Rate throttling de login por IP: 5 intentos/minuto en cada punto de entrada.
    # 'admin_login' cubre tanto el login único de todo el staff (AdminLoginThrottle
    # en CookieTokenObtainPairView, authentication/cookie_views.py — POST /api/token/)
    # como la vista legacy sin uso LoginView (mismo throttle, ver NOTAS_TECNICAS.md).
    # docente/cajero ya no tienen scopes propios: sus endpoints de login
    # (DocenteTokenView/CantinaTokenView) se eliminaron al unificar el login.
    'DEFAULT_THROTTLE_RATES': {
        'portal_login': '5/min',
        'admin_login': '5/min',
        'portal_password_reset': '5/min',
    },
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
    ],
}
AUTH_USER_MODEL = 'usuarios.Usuario'

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),
    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'UPDATE_LAST_LOGIN': True,
    # SEGURIDAD: al refrescar, invalida el refresh token anterior (queda en blacklist)
    # y emite uno nuevo. Sin esto, un refresh token robado sigue siendo válido hasta
    # su expiración (24h) aunque el usuario "cierre sesión" — ver endpoint de logout
    # en authentication/views.py (LogoutView), que también hace blacklist explícito.
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
}
# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURACIÓN DEL PORTAL DE REPRESENTANTES
# ──────────────────────────────────────────────────────────────────────────────

# Email de origen para notificaciones del portal
PORTAL_EMAIL_FROM = os.environ.get('PORTAL_EMAIL_FROM', 'noreply@micolegio.edu.ve')

# Email del director para alertas de mora (día 15)
PORTAL_EMAIL_DIRECTOR = os.environ.get('PORTAL_EMAIL_DIRECTOR', '')

# ── WhatsApp ──────────────────────────────────────────────────────────────────
WHATSAPP_PROVIDER       = os.environ.get('WHATSAPP_PROVIDER', '')
TWILIO_ACCOUNT_SID      = os.environ.get('TWILIO_ACCOUNT_SID', '')
TWILIO_AUTH_TOKEN       = os.environ.get('TWILIO_AUTH_TOKEN', '')
TWILIO_WHATSAPP_FROM    = os.environ.get('TWILIO_WHATSAPP_FROM', '')
META_WHATSAPP_TOKEN     = os.environ.get('META_WHATSAPP_TOKEN', '')
META_WHATSAPP_PHONE_ID  = os.environ.get('META_WHATSAPP_PHONE_ID', '')
# Webhook de WhatsApp entrante (Meta): token de verificación y secreto de la app para la firma.
META_WEBHOOK_VERIFY_TOKEN = os.environ.get('META_WEBHOOK_VERIFY_TOKEN', '')
META_APP_SECRET         = os.environ.get('META_APP_SECRET', '')
# Plantilla aprobada por Meta para mandar el recibo de pago en PDF (encabezado
# DOCUMENTO; cuerpo con {{1}} = nombre del representante, {{2}} = N° de recibo).
# Vacía: el PDF solo llega si el representante escribió en las últimas 24h.
WHATSAPP_PLANTILLA_RECIBO = os.environ.get('WHATSAPP_PLANTILLA_RECIBO', '')
DIRECTOR_WHATSAPP       = os.environ.get('DIRECTOR_WHATSAPP', '')

# ── Web Push (VAPID) ──────────────────────────────────────────────────────────
VAPID_PUBLIC_KEY  = os.environ.get('VAPID_PUBLIC_KEY', '')
VAPID_PRIVATE_KEY = os.environ.get('VAPID_PRIVATE_KEY', '')
VAPID_EMAIL       = os.environ.get('VAPID_EMAIL', 'admin@octopus.app')

# ── Email ─────────────────────────────────────────────────────────────────────
EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend'  # default: consola en dev
)
EMAIL_HOST        = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT        = int(os.environ.get('EMAIL_PORT', 587))
EMAIL_USE_TLS     = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_HOST_USER   = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.environ.get('PORTAL_EMAIL_FROM', 'noreply@octopus.edu.ve')

# Advertir si director email no está configurado
if not PORTAL_EMAIL_DIRECTOR:
    import warnings
    warnings.warn('PORTAL_EMAIL_DIRECTOR no está configurado. La alerta de día 15 al director no se enviará.', RuntimeWarning)


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURACIÓN DE AUDITORÍA — django-simple-history
# ──────────────────────────────────────────────────────────────────────────────

# Deshabilitar reversiones accidentales en producción
SIMPLE_HISTORY_REVERT_DISABLED = True

# Usar UUID como PK del historial para evitar colisiones entre modelos
SIMPLE_HISTORY_HISTORY_ID_USE_UUID = True


# ── Celery Beat ────────────────────────────────────────────────────────────────
from celery.schedules import crontab

INSTALLED_APPS += ['django_celery_beat']

CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'
CELERY_TIMEZONE = 'America/Caracas'

# Ninguna tarea del proyecto lee su AsyncResult (todas son fire-and-forget vía
# .delay(), verificado por grep: no hay un solo .get()/AsyncResult en el código).
# Sin esto, cada .delay() intenta además guardar el estado en el result backend
# (Redis) y, si no está disponible, kombu reintenta con backoff durante varios
# minutos antes de fallar -- bloqueando la request completa aunque el .delay()
# esté envuelto en try/except (el error solo se lanza al agotar los reintentos).
# Con ignore_result=True esa escritura ni se intenta, y el try/except de cada
# vista atrapa el error de conexión al *broker* casi de inmediato.
CELERY_TASK_IGNORE_RESULT = True
# Modo sencillo: con CELERY_TASK_ALWAYS_EAGER=True cada `.delay()` se ejecuta en
# el mismo proceso web, sin worker ni Redis (los avisos push/email salen al
# instante, a costa de que la petición espere). Solo las tareas programadas
# (Beat: mora, cobranza) siguen necesitando worker y beat.
CELERY_TASK_ALWAYS_EAGER = os.environ.get('CELERY_TASK_ALWAYS_EAGER', 'False') == 'True'
CELERY_BEAT_SCHEDULE = {
    # Cobranza Inteligente: evaluar ciclos antes del flujo anterior de las 8am
    'evaluar-ciclos-cobranza-inteligente': {
        'task': 'cobranza.tasks.evaluar_ciclos_cobranza_inteligente',
        'schedule': crontab(hour=7, minute=30),
    },
    'evaluar-reglas-cobranza-inteligente': {
        'task': 'cobranza.tasks.evaluar_reglas_cobranza_inteligente',
        'schedule': crontab(hour=7, minute=40),
    },
    'revisar-convenios-cobranza-inteligente': {
        'task': 'cobranza.tasks.revisar_convenios_cobranza_inteligente',
        'schedule': crontab(hour=7, minute=20),
    },
    'procesar-envios-cobranza-inteligente': {
        'task': 'cobranza.tasks.procesar_envios_cobranza_inteligente',
        'schedule': crontab(minute=5, hour='8-18'),
    },
    # Revisar mensualidades vencidas cada día a las 8am y programar notificaciones pendientes
    'revisar-mensualidades-vencidas': {
        'task': 'notificaciones.tasks.revisar_y_programar_notificaciones_pendientes',
        'schedule': crontab(hour=8, minute=0),  # cada día a las 8am
    },
    # Sincronizar tasa BCV cada 2 horas en horario bancario (lun-vie, 8am-6pm)
    'sincronizar-tasa-bcv': {
        'task': 'cobranza.tasks.actualizar_tasa_bcv_automatica',
        'schedule': crontab(minute=0, hour='8,10,12,14,16,18', day_of_week='1-5'),
    },
    # Marcar alumnos en mora / solventes según la mensualidad del mes actual
    'verificar-solvencia-diaria': {
        'task': 'cobranza.tasks.verificar_solvencia_estudiantil_automatica',
        'schedule': crontab(hour=0, minute=30),
    },
    # Generar la mensualidad del mes en curso para todos los alumnos activos
    # (día 1 a las 00:05, antes de verificar-solvencia-diaria de las 00:30)
    'generar-mensualidades-mes': {
        'task': 'cobranza.tasks.generar_mensualidades_mes_actual',
        'schedule': crontab(hour=0, minute=5, day_of_month='1'),
    },
    # Alertas académicas: diario a las 6am (Fase 4 — Seguimiento Gráfico)
    'alertas-rendimiento-diario': {
        'task': 'academico.tasks.generar_alertas_rendimiento',
        'schedule': crontab(hour=6, minute=0),
    },
    # Cantina: tarjetas en saldo negativo sostenido, diario (Fase 6 — §5.5)
    'verificar-saldos-negativos-cantina': {
        'task': 'cantina.tasks.verificar_saldos_negativos_cantina',
        'schedule': crontab(hour=7, minute=0),
    },
    # Auditoría de Cantina: motor de alertas cada hora en horario escolar, para
    # que `cierre_faltante` dispare apenas pase ParametroAuditoriaCantina.hora_tope_cierre
    'evaluar-alertas-auditoria-cantina': {
        'task': 'cantina.auditoria.tasks.evaluar_alertas_auditoria_cantina',
        'schedule': crontab(minute=0, hour='7-19'),
    },
    # Respaldo diario PostgreSQL + media a Google Drive, conservando copia local
    # con rotación. Requiere variables GOOGLE_DRIVE_* y BACKUP_ALERT_EMAILS;
    # ver RESTAURACION_EMERGENCIA.md.
    'respaldo-diario-bd': {
        'task': 'usuarios.tasks.respaldo_diario_automatico',
        'schedule': crontab(hour=3, minute=0),
    },
    'generar-cuentas-recurrentes': {
        'task': 'cuentas_pagar.tasks.generar_recurrentes_diarias',
        'schedule': crontab(hour=0, minute=15),
    },
    'enviar-recordatorios-cxp': {
        'task': 'cuentas_pagar.tasks.enviar_recordatorios_diarios',
        'schedule': crontab(hour=7, minute=30),
    },
    'enviar-resumen-cxp': {
        'task': 'cuentas_pagar.tasks.enviar_resumen_diario_cxp',
        'schedule': crontab(hour=7, minute=0),
    },
}
# ── Fin Celery Beat ────────────────────────────────────────────────────────────

# ──────────────────────────────────────────────────────────────────────────────
# VALIDACIÓN DE SEGURIDAD EN PRODUCCIÓN
# Si DEBUG=False y la SECRET_KEY es el valor de desarrollo, el arranque falla
# explícitamente para evitar un deploy inseguro accidental.
# ──────────────────────────────────────────────────────────────────────────────
if not DEBUG and SECRET_KEY == _SECRET_KEY_DEFAULT:
    raise ValueError(
        "ERROR DE SEGURIDAD: La variable de entorno DJANGO_SECRET_KEY no está configurada. "
        "No se puede iniciar el servidor en modo producción (DEBUG=False) con la clave por defecto."
    )

# Si DEBUG=False y la base de datos sigue siendo SQLite, el arranque falla
# explícitamente — evita que un deploy de producción quede corriendo sobre
# SQLite por accidente (olvido de configurar DB_ENGINE en el .env).
if not DEBUG and DATABASES['default']['ENGINE'].endswith('sqlite3'):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured(
        "ERROR DE SEGURIDAD: La base de datos está configurada como SQLite con DEBUG=False. "
        "No se puede iniciar el servidor en modo producción sobre SQLite. "
        "Configura DB_ENGINE=postgresql (junto con DB_NAME, DB_USER, DB_PASSWORD, etc.) en el .env."
    )

FRONTEND_URL           = os.environ.get('FRONTEND_URL', 'http://localhost:5173')

# ── Validación de configuración crítica al arrancar ────────────────────────────
import warnings as _warnings

# Advertir si CELERY_BROKER_URL no está definida explícitamente en el entorno de producción
if not DEBUG and not os.environ.get('CELERY_BROKER_URL'):
    _warnings.warn(
        'CELERY_BROKER_URL no está definida en el entorno — usando redis://localhost:6379/0 por defecto.',
        RuntimeWarning
    )

# ── MEDIA_ROOT aislado durante los tests ────────────────────────────────────
# `python manage.py test` (cualquier app, no solo constancias) ejercita
# ImageField/FileField con SimpleUploadedFile (firma/sello de
# ConfiguracionFirmante, comprobantes de pago, etc.) y sin esto los archivos
# se escriben en el MEDIA_ROOT real de desarrollo (octopus-api/media/), sin
# limpiarse solos. No había ningún flag TESTING/pytest existente en este
# archivo (se revisó antes de agregar este) -- se usa la misma detección por
# `sys.argv` que Django documenta para `manage.py test`. Un directorio
# temporal nuevo por corrida, nunca reutilizado ni comiteado.
import sys as _sys

if 'test' in _sys.argv or 'pytest' in _sys.modules:
    import tempfile as _tempfile

    MEDIA_ROOT = _tempfile.mkdtemp(prefix='octopus_test_media_')

    # ── Broker de Celery en memoria durante los tests ───────────────────────
    # Causa raíz de la lentitud de `manage.py test`: CELERY_BROKER_URL apunta
    # a redis://localhost:6379/0 (línea de arriba, y también en el .env real
    # vía CELERY_BROKER_URL/CELERY_RESULT_BACKEND) y la mayoría de las vistas
    # llaman a `.delay()`/`.apply_async()` sin mockear (solo unos pocos tests
    # puntuales mockean la tarea concreta que verifican, ver cobranza/tests.py,
    # cantina/tests_recargas.py, multisede/tests.py). Sin un Redis local,
    # kombu reintenta la conexión con backoff antes de fallar — varios minutos
    # multiplicados por cada `.delay()` no mockeado de toda la suite.
    #
    # No basta con reasignar las constantes CELERY_BROKER_URL/
    # CELERY_RESULT_BACKEND de este módulo: `Settings.broker_url` y
    # `Settings.result_backend`, en celery/app/utils.py, leen primero
    # `os.environ.get('CELERY_BROKER_URL')` / `os.environ.get(
    # 'CELERY_RESULT_BACKEND')` directamente y solo caen a la configuración
    # (namespace CELERY_* de Django settings) si esa variable de entorno no
    # está definida. Como `load_dotenv()` (arriba, línea 7) ya cargó esas dos
    # claves desde `.env` a `os.environ`, cualquier override que solo toque
    # estas constantes del módulo settings.py es ignorado por Celery en tests
    # -- hay que pisar `os.environ` mismo.
    #
    # El transporte "memory://" de kombu resuelve el problema sin cambiar
    # semántica: sigue sin haber un worker consumiendo la cola en los tests
    # (igual que hoy), así que las tareas no mockeadas siguen sin ejecutarse
    # de verdad -- simplemente el encolado ya no intenta una conexión de red
    # real y es instantáneo. Los tests que verifican el manejo de una caída
    # de Celery/Redis (try/except alrededor de `.delay()`) siguen cubiertos
    # porque mockean la tarea explícitamente (con `side_effect`),
    # independiente del transporte configurado aquí.
    #
    # No afecta producción: solo se activa bajo la misma detección por
    # sys.argv de arriba, y el `.env` real (fuera de tests) sigue apuntando a
    # Redis real (ver validación al inicio del bloque de Celery Beat).
    os.environ['CELERY_BROKER_URL'] = 'memory://'
    os.environ['CELERY_RESULT_BACKEND'] = 'cache+memory://'
    CELERY_BROKER_URL = 'memory://'
    CELERY_RESULT_BACKEND = 'cache+memory://'
    CELERY_TASK_EAGER_PROPAGATES = False
