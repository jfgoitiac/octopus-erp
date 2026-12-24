"""Autorización multi-sede y por objeto del Consejo de Evaluación Digital.

Reutiliza la política central fail-closed de ``academico.permissions`` y añade
comprobaciones explícitas por consejo, materia y rol de participante.
"""

from rest_framework import permissions

from academico.permissions import (
    ROLES_ACADEMICOS_GESTION,
    ROLES_ACADEMICOS_LECTURA,
    filtrar_sedes_academicas,
    rol_usuario,
    sede_permitida,
    tiene_rol,
)


ROLES_CONSEJO_GESTION = ROLES_ACADEMICOS_GESTION | {'secretaria'}
ROLES_CONSEJO_LECTURA = ROLES_ACADEMICOS_LECTURA


class IsConsejoRead(permissions.BasePermission):
    def has_permission(self, request, view):
        return tiene_rol(request.user, ROLES_CONSEJO_LECTURA)


class IsConsejoGestion(permissions.BasePermission):
    def has_permission(self, request, view):
        return tiene_rol(request.user, ROLES_CONSEJO_GESTION)


def es_gestor_consejo(user):
    return tiene_rol(user, ROLES_CONSEJO_GESTION)


def consejos_queryset_para(user, queryset):
    """Filtra consejos por sede (fail-closed) y participación explícita para docentes (AUD-07)."""
    qs = filtrar_sedes_academicas(user, queryset, 'sede')
    if rol_usuario(user) == 'docente' and not user.is_superuser:
        from django.db.models import Q

        # Una vez preparado/iniciado el consejo, la fuente de verdad es CouncilParticipant.
        # Solo en borrador se permite visibilidad por materia vinculada al mismo grado/período.
        materias_ids_grado = list(
            user.materias.filter(activa=True, grado_id__isnull=False)
            .values_list('grado_id', flat=True)
            .distinct()
        )
        condicion = Q(participants__usuario=user)
        if materias_ids_grado:
            condicion |= Q(estado='borrador', grado_id__in=materias_ids_grado)
        qs = qs.filter(condicion).distinct()
    return qs


def puede_acceder_consejo(user, council):
    if not sede_permitida(user, council.sede_id):
        return False
    if es_gestor_consejo(user):
        return True
    if rol_usuario(user) == 'docente':
        if council.participants.filter(usuario=user).exists():
            return True
        if council.estado == 'borrador':
            return user.materias.filter(
                activa=True,
                sede_id=council.sede_id,
                grado_id=council.grado_id,
            ).exists()
    return False


def puede_editar_materia_en_consejo(user, council, materia):
    """Verifica autorización por objeto: sede + consejo + participación/materia congelada (AUD-07)."""
    if not puede_acceder_consejo(user, council):
        return False
    if materia.sede_id != council.sede_id:
        return False
    if es_gestor_consejo(user):
        return True
    if rol_usuario(user) == 'docente':
        if council.participants.filter(usuario=user, materias_autorizadas=materia).exists():
            return True
        if council.estado == 'borrador' and materia.docente_id == user.id and materia.activa:
            return materia.grado_id == council.grado_id
    return False
