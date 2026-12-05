import copy

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from portal.authentication import PortalJWTAuthentication
from secretaria.models import Alumno

from .models import (
    ConfiguracionCalificacion,
    NotaItemEvaluacion,
    PlanEvaluacion,
    VersionLoteBoletin,
)
from .calificaciones import calcular_calificacion
from .services import calcular_rendimiento_alumno


class RendimientoAlumnoPortalView(APIView):
    """GET — rendimiento de un hijo del representante autenticado.
    Solo devuelve datos si el alumno pertenece a ese representante."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, alumno_id):
        rep = request.user.representante_portal.representante
        try:
            alumno = Alumno.objects.get(pk=alumno_id, representante=rep)
        except Alumno.DoesNotExist:
            return Response(
                {'error': 'Este alumno no está disponible para tu cuenta.'},
                status=status.HTTP_404_NOT_FOUND
            )
        return Response(calcular_rendimiento_alumno(alumno))


class PlanesEvaluacionAlumnoPortalView(APIView):
    """GET — planes y calificaciones del propio representado, solo lectura."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, alumno_id):
        rep = request.user.representante_portal.representante
        try:
            alumno = Alumno.objects.get(pk=alumno_id, representante=rep)
        except Alumno.DoesNotExist:
            return Response(
                {'error': 'Este alumno no está disponible para tu cuenta.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # El plan es visible para el representante únicamente cuando fue
        # activado como fuente canónica. Un plan coexistente, vacío o dejado
        # como sombra de rollback no debe filtrar su estructura ni sus notas.
        pares_plan_activos = set(
            ConfiguracionCalificacion.objects.filter(
                materia__grado_seccion=alumno.grado_seccion,
                materia__sede_id=alumno.sede_id,
                materia__activa=True,
                motor='plan',
            ).values_list('materia_id', 'lapso_id')
        )
        planes = [plan for plan in
            PlanEvaluacion.objects.filter(
                materia__grado_seccion=alumno.grado_seccion,
                materia__sede_id=alumno.sede_id,
                materia__activa=True,
            ).select_related('materia', 'lapso').prefetch_related('bloques__items')
            if (plan.materia_id, plan.lapso_id) in pares_plan_activos
        ]
        item_ids = [item.id for plan in planes for bloque in plan.bloques.all() for item in bloque.items.all()]
        notas = {
            nota.item_id: nota
            for nota in NotaItemEvaluacion.objects.filter(item_id__in=item_ids, alumno=alumno)
        }

        data = []
        for plan in planes:
            resultado = calcular_calificacion(alumno, plan.materia, plan.lapso)
            data.append({
                'plan_id': plan.id,
                'materia_id': plan.materia_id,
                'materia': plan.materia.nombre,
                'tipo_evaluacion': plan.materia.tipo_evaluacion,
                'lapso_id': plan.lapso_id,
                'lapso': plan.lapso.nombre,
                'resultado': resultado,
                'bloques': [{
                    'id': bloque.id,
                    'nombre': bloque.nombre,
                    'modo': bloque.modo,
                    'total_puntos': bloque.total_puntos,
                    'items': [{
                        'id': item.id,
                        'nombre': item.nombre,
                        'fecha': item.fecha,
                        'valor_maximo': item.valor_maximo,
                        'valor_numerico': notas[item.id].valor_numerico if item.id in notas else None,
                        'valor_letra': notas[item.id].valor_letra if item.id in notas else None,
                    } for item in bloque.items.all()],
                } for bloque in plan.bloques.all()],
            })

        calificaciones = []
        configuraciones = ConfiguracionCalificacion.objects.filter(
            materia__grado_seccion=alumno.grado_seccion,
            materia__sede_id=alumno.sede_id,
            materia__activa=True,
        ).select_related('materia', 'lapso')
        for config in configuraciones:
            calificaciones.append(calcular_calificacion(alumno, config.materia, config.lapso))

        return Response({
            'alumno': {'id': alumno.id, 'nombre': alumno.nombre, 'apellido': alumno.apellido},
            'planes': data,
            'calificaciones': calificaciones,
        })


class BoletinesPortalListView(APIView):
    """GET — lista versiones vigentes publicadas de boletines exclusivamente
    para los hijos activos del representante derivado del JWT del portal."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        rep_portal = getattr(request.user, 'representante_portal', None)
        if rep_portal is None or not rep_portal.esta_activo:
            return Response(
                {'error': 'No tiene acceso al portal de representantes.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        rep = rep_portal.representante

        alumnos_por_id = {
            alumno.id: alumno
            for alumno in Alumno.objects.filter(representante=rep, activo=True)
        }
        if not alumnos_por_id:
            return Response({'tiene_boletines': False, 'boletines': []})

        versiones = (
            VersionLoteBoletin.objects.filter(
                publicada=True,
                suspendida_en__isnull=True,
                lote__estado='publicado',
                lote__estudiantes__alumno_id__in=alumnos_por_id.keys(),
            )
            .select_related('lote', 'lote__periodo', 'lote__grado', 'lote__lapso')
            .distinct()
            .order_by('-publicada_en', '-numero_version')
        )

        boletines = []
        for version in versiones:
            snapshot = version.snapshot or {}
            lote_snapshot = snapshot.get('lote') or {}
            lapso_numero = lote_snapshot.get('lapso_numero')
            publicada_en = version.publicada_en.isoformat() if version.publicada_en else None

            for est in snapshot.get('estudiantes') or []:
                alumno_id = est.get('alumno_id')
                alumno = alumnos_por_id.get(alumno_id)
                if alumno is None:
                    continue
                nombre_fallback = f"{alumno.nombre} {alumno.apellido}".strip()
                boletines.append({
                    'version_id': version.id,
                    'numero_version': version.numero_version,
                    'lote_id': version.lote_id,
                    'alumno_id': alumno_id,
                    'alumno_nombre': est.get('nombre_completo') or nombre_fallback,
                    'grado_nombre': est.get('grado_nombre') or version.lote.grado.nombre,
                    'periodo_nombre': version.lote.periodo.nombre,
                    'lapso_id': version.lote.lapso_id,
                    'lapso_nombre': version.lote.lapso.nombre,
                    'lapso_numero': lapso_numero,
                    'promedio_estudiante': est.get('promedio_estudiante'),
                    'publicada_en': publicada_en,
                    'estado': 'publicado',
                })

        return Response({
            'tiene_boletines': len(boletines) > 0,
            'boletines': boletines,
        })


class BoletinPortalDetailView(APIView):
    """GET — devuelve el recorte de snapshot publicado exclusivamente para un
    hijo activo del representante autenticado. Nunca expone datos de otros
    estudiantes ni revela existencia de versiones no publicadas o suspendidas."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, version_id, alumno_id):
        rep_portal = getattr(request.user, 'representante_portal', None)
        if rep_portal is None or not rep_portal.esta_activo:
            return Response(
                {'error': 'No tiene acceso al portal de representantes.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        rep = rep_portal.representante

        alumno = Alumno.objects.filter(
            pk=alumno_id,
            representante=rep,
            activo=True,
        ).first()
        if alumno is None:
            return Response(
                {'error': 'Boletín no disponible.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        version = (
            VersionLoteBoletin.objects.select_related('lote')
            .filter(
                pk=version_id,
                publicada=True,
                suspendida_en__isnull=True,
                lote__estado='publicado',
            )
            .first()
        )
        if version is None:
            return Response(
                {'error': 'Boletín no disponible.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        snapshot = version.snapshot or {}
        estudiante_snapshot = next(
            (
                est for est in (snapshot.get('estudiantes') or [])
                if est.get('alumno_id') == alumno.id
            ),
            None,
        )
        if estudiante_snapshot is None:
            return Response(
                {'error': 'Boletín no disponible.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        lote_meta = dict(snapshot.get('lote') or {})
        lote_meta['estado'] = 'publicado'
        lote_meta['version_id'] = version.id
        lote_meta['numero_version'] = version.numero_version
        lote_meta['publicada_en'] = (
            version.publicada_en.isoformat() if version.publicada_en else None
        )

        configuracion = snapshot.get('configuracion') or {}
        indicadores = configuracion.get('indicadores') or {}

        est = copy.deepcopy(estudiante_snapshot)
        resumen_seccion = dict(snapshot.get('resumen_seccion') or {})

        if indicadores.get('mostrar_posicion_seccion') is False:
            est['posicion'] = None
        if indicadores.get('mostrar_promedio_seccion') is False:
            resumen_seccion['promedio_seccion'] = None
        if indicadores.get('mostrar_observaciones') is False:
            est['observacion'] = ''

        asistencia = est.get('asistencia')
        if isinstance(asistencia, dict):
            if indicadores.get('mostrar_inasistencias') is False:
                asistencia['inasistencias'] = None
            if indicadores.get('mostrar_retardos') is False:
                asistencia['retardos'] = None

        return Response({
            'lote': lote_meta,
            'colegio': snapshot.get('colegio') or {},
            'configuracion': configuracion,
            'lapsos': snapshot.get('lapsos') or [],
            'resumen_seccion': resumen_seccion,
            'estudiantes': [est],
        })
