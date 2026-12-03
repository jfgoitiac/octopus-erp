"""Servicios de dominio para mensajería directa docente <-> representante.

Centraliza la elegibilidad de docentes por alumno (respetando sección, sede
y período escolar activo) para que tanto el portal de representantes como
el portal docente compartan una única fuente de verdad y se prevenga acceso
indebido a docentes de otras secciones o sedes.
"""
from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import MensajeDirecto

User = get_user_model()


def nombre_docente(user):
    """Nombre legible del docente (nombre y apellido, con fallback a username)."""
    if not user:
        return None
    completo = getattr(user, 'nombre_completo', None)
    if callable(completo):
        completo = completo()
    if completo and str(completo).strip():
        return str(completo).strip()
    full = f'{getattr(user, "first_name", "")} {getattr(user, "last_name", "")}'.strip()
    return full or user.username


def foto_usuario(user):
    if not user:
        return None
    try:
        perfil = user.perfil
        return perfil.foto.url if perfil and perfil.foto else None
    except Exception:
        return None


def _materias_activas_alumno(alumno):
    """Materias activas con docente activo asignado en la sección/sede del alumno."""
    if not alumno or not alumno.grado_seccion:
        return []
    from academico.models import Materia, PeriodoEscolar

    qs = Materia.objects.filter(
        grado_seccion__iexact=alumno.grado_seccion,
        activa=True,
        docente__isnull=False,
        docente__is_active=True,
    ).select_related('docente', 'docente__perfil')

    if alumno.sede_id:
        qs = qs.filter(Q(sede_id=alumno.sede_id) | Q(sede__isnull=True))
        periodo_activo = PeriodoEscolar.objects.filter(
            sede_id=alumno.sede_id, estado='activo'
        ).first()
        if periodo_activo:
            qs = qs.filter(Q(periodo_id=periodo_activo.id) | Q(periodo__isnull=True))

    return list(qs.order_by('nombre'))


def docente_tiene_seccion_alumno(user, alumno):
    """True si el docente dicta al menos una materia activa en la sección/sede del alumno."""
    if not user or not alumno or not alumno.grado_seccion:
        return False
    from academico.models import Materia

    qs = Materia.objects.filter(
        docente=user,
        grado_seccion__iexact=alumno.grado_seccion,
        activa=True,
    )
    if alumno.sede_id:
        qs = qs.filter(Q(sede_id=alumno.sede_id) | Q(sede__isnull=True))
    return qs.exists()


def docentes_disponibles_para_alumno(alumno):
    """Mapa {docente_id: {'docente': User, 'materias': [...]}} de docentes activos
    que dictan materias en la sección/sede del alumno."""
    por_docente = {}
    for materia in _materias_activas_alumno(alumno):
        docente = materia.docente
        entrada = por_docente.get(docente.id)
        if entrada is None:
            entrada = {'docente': docente, 'materias': []}
            por_docente[docente.id] = entrada
        if materia.nombre not in entrada['materias']:
            entrada['materias'].append(materia.nombre)
    return por_docente


def docente_es_valido_para_alumno(alumno, docente_id, rep_user):
    """Retorna el User del docente si puede recibir mensajes del representante
    sobre este alumno:
      1. Dicta al menos una materia activa en la sección/sede del alumno, O
      2. Ya existe historial de mensajes previos entre ambos sobre este alumno.
    Retorna None si el docente no existe, está inactivo o no tiene vínculo.
    """
    try:
        docente_id_int = int(docente_id)
    except (TypeError, ValueError):
        return None

    disponibles = docentes_disponibles_para_alumno(alumno)
    if docente_id_int in disponibles:
        return disponibles[docente_id_int]['docente']

    tiene_historial = MensajeDirecto.objects.filter(
        alumno=alumno,
    ).filter(
        Q(remitente_docente_id=docente_id_int, destinatario_representante=rep_user)
        | Q(remitente_representante=rep_user, destinatario_docente_id=docente_id_int)
    ).exists()
    if not tiene_historial:
        return None

    return User.objects.filter(pk=docente_id_int, is_active=True).first()


def docentes_con_conversaciones_portal(alumno, rep_user):
    """Lista ordenada de docentes con los que el representante puede chatear
    sobre `alumno`, enriquecida con materias, último mensaje y no leídos."""
    disponibles = docentes_disponibles_para_alumno(alumno)

    mensajes = list(
        MensajeDirecto.objects.filter(alumno=alumno)
        .filter(
            Q(remitente_representante=rep_user)
            | Q(destinatario_representante=rep_user)
        )
        .select_related(
            'remitente_docente', 'remitente_docente__perfil',
            'destinatario_docente', 'destinatario_docente__perfil',
        )
        .order_by('fecha', 'id')
    )

    stats_por_docente = {}
    docentes_historicos = {}
    for m in mensajes:
        docente = m.remitente_docente or m.destinatario_docente
        if not docente:
            continue
        docentes_historicos[docente.id] = docente
        info = stats_por_docente.get(docente.id)
        if info is None:
            info = {'ultimo_mensaje': None, 'no_leidos': 0}
            stats_por_docente[docente.id] = info
        info['ultimo_mensaje'] = m
        if m.remitente_docente_id == docente.id and not m.leido:
            info['no_leidos'] += 1

    todos_ids = set(disponibles.keys()) | set(docentes_historicos.keys())
    items = []
    for docente_id in todos_ids:
        en_seccion = docente_id in disponibles
        docente = disponibles[docente_id]['docente'] if en_seccion else docentes_historicos[docente_id]
        if not docente or not docente.is_active:
            continue
        materias = disponibles[docente_id]['materias'] if en_seccion else []
        stats = stats_por_docente.get(docente_id)
        ultimo = stats['ultimo_mensaje'] if stats else None
        items.append({
            'docente_id': docente.id,
            'nombre_completo': nombre_docente(docente),
            'materias': materias,
            'foto': foto_usuario(docente),
            'activo_en_seccion': en_seccion,
            'tiene_conversacion': ultimo is not None,
            'no_leidos': stats['no_leidos'] if stats else 0,
            'ultimo_mensaje': {
                'id': ultimo.id,
                'cuerpo': ultimo.cuerpo,
                'fecha': ultimo.fecha,
                'es_propio': ultimo.remitente_representante_id == rep_user.id,
            } if ultimo else None,
        })

    # Primero quienes tienen conversación (más reciente primero), luego alfabético
    items.sort(
        key=lambda it: (
            0 if it['ultimo_mensaje'] else 1,
            -(it['ultimo_mensaje']['fecha'].timestamp()) if it['ultimo_mensaje'] else 0,
            (it['nombre_completo'] or '').lower(),
        )
    )
    return items
