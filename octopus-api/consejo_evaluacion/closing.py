"""Servicios de cierre atómico, generación idempotente de actas PDF y boletines (Fase F7)."""

from decimal import Decimal
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from rest_framework import status

from academico.models import Asistencia
from secretaria.models import ConfiguracionSistema
from usuarios.models import crear_log

from .models import (
    AdjustmentProposal,
    CouncilMinutes,
    CouncilStudent,
    EvaluationCouncil,
    GradeAdjustment,
)
from .services import registrar_auditoria
from .state_machine import ConsejoError, validar_transicion_consejo


ESTADOS_REVISADOS = frozenset({'revisado_sin_cambios', 'revisado_con_ajustes'})


def previsualizar_cierre_consejo(council):
    """Evalúa requisitos de cierre sin mutar la BD."""
    estudiantes = list(
        CouncilStudent.objects.filter(council=council)
        .select_related('alumno')
        .order_by('orden', 'alumno__apellido', 'alumno__nombre')
    )
    sin_revisar = [
        {
            'council_student_id': cs.id,
            'alumno_nombre': f'{cs.alumno.apellido}, {cs.alumno.nombre}',
            'estado': cs.estado,
        }
        for cs in estudiantes
        if cs.estado not in ESTADOS_REVISADOS
    ]
    propuestas_pendientes = AdjustmentProposal.objects.filter(
        council_student__council=council, estado='propuesta',
    ).count()
    ajustes_aprobados = GradeAdjustment.objects.filter(council_student__council=council).count()

    aprobados_orig = sum(1 for cs in estudiantes if cs.materias_reprobadas_original == 0 and cs.promedio_original is not None)
    aprobados_aj = sum(1 for cs in estudiantes if cs.materias_reprobadas_ajustado == 0 and cs.promedio_ajustado is not None)

    bloqueos = []
    if council.estado != 'en_sesion':
        bloqueos.append('consejo_no_en_sesion')
    if not estudiantes:
        bloqueos.append('sin_estudiantes')
    if sin_revisar:
        bloqueos.append('estudiantes_sin_revisar')
    if propuestas_pendientes > 0:
        bloqueos.append('propuestas_pendientes_aprobacion')

    return {
        'council_id': council.id,
        'estado': council.estado,
        'version': council.version,
        'puede_cerrar': len(bloqueos) == 0,
        'bloqueos': bloqueos,
        'resumen': {
            'total_estudiantes': len(estudiantes),
            'estudiantes_revisados': len(estudiantes) - len(sin_revisar),
            'estudiantes_sin_revisar': len(sin_revisar),
            'propuestas_pendientes': propuestas_pendientes,
            'ajustes_aprobados': ajustes_aprobados,
            'aprobados_original': aprobados_orig,
            'aprobados_ajustado': aprobados_aj,
        },
        'estudiantes_sin_revisar': sin_revisar,
    }


@transaction.atomic
def cerrar_consejo_atomico(council, *, usuario, ip_address=None):
    """Cierre oficial atómico: valida, publica ajustes, cierra sesión y crea acta pendiente."""
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    if council.estado == 'cerrado':
        raise ConsejoError(
            'El consejo ya se encuentra cerrado.',
            codigo='CONSEJO_YA_CERRADO',
            http_status=status.HTTP_409_CONFLICT,
        )
    validar_transicion_consejo(council.estado, 'cerrado')

    preview = previsualizar_cierre_consejo(council)
    if not preview['puede_cerrar']:
        raise ConsejoError(
            'No se puede cerrar el consejo: existen estudiantes sin revisar o propuestas pendientes.',
            codigo='CIERRE_INCOMPLETO',
            http_status=status.HTTP_409_CONFLICT,
            detalles=preview,
        )

    ahora = timezone.now()
    # Publicar ajustes aprobados (preservando GradeSnapshot y academico.Nota originales)
    GradeAdjustment.objects.filter(
        council_student__council=council, publicado=False,
    ).update(publicado=True, publicado_en=ahora)

    # Finalizar sesiones abiertas
    council.sessions.filter(estado__in=('abierta', 'suspendida')).update(
        estado='finalizada', finalizada_en=ahora, modo_proyeccion=False,
    )

    council.estado = 'cerrado'
    council.cerrado_por = usuario
    council.cerrado_en = ahora
    council.version += 1
    council.save(update_fields=['estado', 'cerrado_por', 'cerrado_en', 'version', 'actualizado_en'])

    # Crear registro de acta con estado separado de publicación (generación PDF reintentable)
    version_acta = (CouncilMinutes.objects.filter(council=council).aggregate(m=Max('version'))['m'] or 0) + 1
    codigo_acta = f'ACTA-CE-{council.id}-V{version_acta}'

    ajustes_detalle = [
        {
            'alumno': f'{aj.council_student.alumno.apellido}, {aj.council_student.alumno.nombre}',
            'materia': aj.snapshot.materia.nombre,
            'nota_original': str(aj.nota_original),
            'nota_ajustada': str(aj.nota_ajustada),
            'diferencia': str(aj.diferencia),
            'fundamento_academico': aj.fundamento_academico,
            'aprobado_por': aj.aprobado_por.nombre_completo,
        }
        for aj in GradeAdjustment.objects.filter(council_student__council=council)
        .select_related('council_student__alumno', 'snapshot__materia', 'aprobado_por')
        .order_by('council_student__orden', 'snapshot__materia__nombre')
    ]

    participantes_detalle = [
        {
            'usuario': p.usuario.nombre_completo,
            'rol_consejo': p.rol_consejo,
            'presente': p.presente,
        }
        for p in council.participants.select_related('usuario').all()
    ]

    acta = CouncilMinutes.objects.create(
        council=council,
        version=version_acta,
        codigo_acta=codigo_acta,
        estado_generacion='pendiente',
        contenido_estructurado={
            'sede': council.sede.nombre,
            'periodo': council.periodo.nombre,
            'grado': council.grado.nombre,
            'lapso': council.lapso.nombre,
            'cerrado_por': usuario.nombre_completo,
            'cerrado_en': ahora.isoformat(),
            'participantes': participantes_detalle,
            'ajustes': ajustes_detalle,
            'notas_faltantes_override': council.notas_faltantes_override,
            'justificacion_override': council.justificacion_override,
        },
        resumen_estadistico=preview['resumen'],
        generado_por=usuario,
    )

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='consejo_cerrado',
        entidad='EvaluationCouncil',
        entidad_id=council.id,
        datos_anteriores={'estado': 'en_sesion'},
        datos_nuevos={'estado': 'cerrado', 'codigo_acta': codigo_acta, 'resumen': preview['resumen']},
        ip_address=ip_address,
    )
    crear_log(
        usuario=usuario,
        accion=f'Cierre de Consejo de Evaluación {council.grado.nombre} ({council.lapso.nombre})',
        modulo='consejo_evaluacion',
        detalles={'council_id': council.id, 'codigo_acta': codigo_acta, 'resumen': preview['resumen']},
        ip=ip_address,
    )
    return council, acta


@transaction.atomic
def reabrir_consejo_excepcional(council, *, motivo, usuario, ip_address=None):
    from academico.models import CierreLapso

    council = EvaluationCouncil.objects.select_for_update().select_related('lapso', 'grado').get(pk=council.pk)
    cfg = council.configuracion_efectiva
    validar_transicion_consejo(
        council.estado,
        'en_sesion',
        permitir_reapertura=bool(cfg.get('permitir_reapertura', False)),
        motivo_reapertura=motivo,
    )

    # SIGN-01: Impedir divergencia con un CierreLapso activo. Si el lapso ya tiene
    # un snapshot cerrado vigente, debe reabrirse el lapso antes que el consejo.
    if not council.lapso.activo and CierreLapso.objects.filter(
        lapso=council.lapso, reabierto_en__isnull=True,
    ).exists():
        raise ConsejoError(
            'No se puede reabrir el consejo mientras el lapso tenga un cierre oficial activo. Reabre primero el lapso.',
            codigo='LAPSO_CERRADO_BLOQUEA_REAPERTURA',
            http_status=status.HTTP_409_CONFLICT,
        )

    ahora = timezone.now()
    # SIGN-01: Revocar publicación de ajustes del consejo reabierto de forma atómica
    # para mantener una única fuente de verdad coherente entre boletines y estado del consejo.
    GradeAdjustment.objects.filter(
        council_student__council=council, publicado=True,
    ).update(publicado=False, publicado_en=None)

    council.estado = 'en_sesion'
    council.reabierto_por = usuario
    council.reabierto_en = ahora
    council.motivo_reapertura = str(motivo).strip()
    council.version += 1
    council.save(update_fields=[
        'estado', 'reabierto_por', 'reabierto_en', 'motivo_reapertura', 'version', 'actualizado_en',
    ])

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='consejo_reabierto',
        entidad='EvaluationCouncil',
        entidad_id=council.id,
        datos_anteriores={'estado': 'cerrado'},
        datos_nuevos={'estado': 'en_sesion', 'motivo_reapertura': council.motivo_reapertura},
        ip_address=ip_address,
    )
    crear_log(
        usuario=usuario,
        accion=f'Reapertura excepcional de Consejo {council.grado.nombre}',
        modulo='consejo_evaluacion',
        detalles={'council_id': council.id, 'motivo': council.motivo_reapertura},
        ip=ip_address,
    )
    return council


@transaction.atomic
def generar_pdf_acta(acta, *, usuario, forzar=False):
    """Genera el PDF del acta con ReportLab de forma bloqueada, reintentable e idempotente (AUD-11)."""
    acta = CouncilMinutes.objects.select_for_update().get(pk=acta.pk)
    if acta.estado_generacion == 'generada' and acta.archivo_pdf and not forzar:
        return acta

    acta.estado_generacion = 'generando'
    acta.error_generacion = ''
    acta.save(update_fields=['estado_generacion', 'error_generacion'])

    try:
        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        y = height - 22 * mm

        datos = acta.contenido_estructurado or {}
        resumen = acta.resumen_estadistico or {}

        c.setFont('Helvetica-Bold', 14)
        c.drawString(20 * mm, y, f'ACTA DE CONSEJO DE EVALUACIÓN — {acta.codigo_acta}')
        y -= 8 * mm

        c.setFont('Helvetica', 10)
        c.drawString(20 * mm, y, f"Sede: {datos.get('sede', '')} | Período: {datos.get('periodo', '')}")
        y -= 5 * mm
        c.drawString(20 * mm, y, f"Sección: {datos.get('grado', '')} | Lapso: {datos.get('lapso', '')}")
        y -= 5 * mm
        c.drawString(20 * mm, y, f"Cerrado por: {datos.get('cerrado_por', '')} | Fecha: {datos.get('cerrado_en', '')}")
        y -= 8 * mm

        c.setFont('Helvetica-Bold', 11)
        c.drawString(20 * mm, y, 'Resumen estadístico')
        y -= 6 * mm
        c.setFont('Helvetica', 9.5)
        c.drawString(
            20 * mm, y,
            f"Estudiantes: {resumen.get('total_estudiantes', 0)} | "
            f"Aprobados (orig -> ajust): {resumen.get('aprobados_original', 0)} -> {resumen.get('aprobados_ajustado', 0)} | "
            f"Ajustes aprobados: {resumen.get('ajustes_aprobados', 0)}",
        )
        y -= 9 * mm

        c.setFont('Helvetica-Bold', 11)
        c.drawString(20 * mm, y, 'Detalle de ajustes aprobados')
        y -= 6 * mm
        c.setFont('Helvetica', 9)
        ajustes = datos.get('ajustes') or []
        if not ajustes:
            c.drawString(20 * mm, y, 'Sin modificaciones de calificaciones durante esta sesión.')
            y -= 5 * mm
        else:
            for aj in ajustes:
                if y < 25 * mm:
                    c.showPage()
                    y = height - 22 * mm
                    c.setFont('Helvetica', 9)
                linea = (
                    f"- {aj['alumno']} | {aj['materia']}: {aj['nota_original']} -> {aj['nota_ajustada']} "
                    f"({aj['diferencia']}) | Aprobó: {aj['aprobado_por']}"
                )
                c.drawString(20 * mm, y, linea[:105])
                y -= 4.5 * mm
                if aj.get('fundamento_academico'):
                    c.drawString(24 * mm, y, f"Fundamento: {aj['fundamento_academico']}"[:100])
                    y -= 4.5 * mm

        c.showPage()
        c.save()

        pdf_bytes = buffer.getvalue()
        acta.archivo_pdf.save(f'{acta.codigo_acta}.pdf', ContentFile(pdf_bytes), save=False)
        acta.estado_generacion = 'generada'
        acta.generado_por = usuario
        acta.generado_en = timezone.now()
        acta.save(update_fields=['archivo_pdf', 'estado_generacion', 'generado_por', 'generado_en'])
        return acta
    except Exception as exc:
        acta.estado_generacion = 'error'
        acta.error_generacion = str(exc)
        acta.save(update_fields=['estado_generacion', 'error_generacion'])
        raise


def construir_boletines_consolidados(council):
    """Genera los boletines de la sección compatibles con ``generarBoletinPDF``."""
    cfg = council.configuracion_efectiva
    umbral = Decimal(str(cfg['umbral_aprobatorio']))
    from secretaria.services.configuracion_institucional import obtener_configuracion_sistema
    config_sys = obtener_configuracion_sistema(sede=getattr(council, 'sede', None), permitir_fallback_global=True)
    colegio = {}
    if config_sys:
        colegio = {
            'nombre_colegio': config_sys.nombre_colegio,
            'rif': config_sys.rif,
            'direccion_colegio': config_sys.direccion_colegio,
            'telefono': config_sys.telefono_colegio,
            'correo': config_sys.correo_colegio,
            'periodo_escolar': config_sys.periodo_escolar_activo,
        }

    estudiantes = (
        CouncilStudent.objects.filter(council=council)
        .select_related('alumno')
        .prefetch_related('snapshots__materia', 'snapshots__adjustment')
        .order_by('orden', 'alumno__apellido', 'alumno__nombre')
    )

    boletines = []
    for cs in estudiantes:
        materias_data = []
        for snap in cs.snapshots.all():
            aj = getattr(snap, 'adjustment', None)
            nota_final = aj.nota_ajustada if aj else snap.nota_original
            aprobado = (
                Decimal(str(nota_final)) >= umbral
                if nota_final is not None
                else None
            )
            materias_data.append({
                'materia_id': snap.materia_id,
                'materia_nombre': snap.materia.nombre,
                'nota_original': str(snap.nota_original) if snap.nota_original is not None else None,
                'definitiva': str(nota_final) if nota_final is not None else None,
                'definitiva_letra': snap.nota_literal_original,
                'diferencia_consejo': str(aj.diferencia) if aj else '0.00',
                'aprobado': aprobado,
                'cuenta_para_promedio': snap.cuenta_para_promedio,
            })

        asist_qs = Asistencia.objects.filter(
            alumno=cs.alumno,
            fecha__gte=council.lapso.fecha_inicio,
            fecha__lte=council.lapso.fecha_fin,
        )
        total_dias = asist_qs.count()
        presentes = asist_qs.filter(presente=True).count()

        boletines.append({
            'alumno': {
                'id': cs.alumno.id,
                'nombre': cs.alumno.nombre,
                'apellido': cs.alumno.apellido,
                'grado_seccion': council.grado.nombre,
                'cedula_escolar': cs.alumno.cedula_escolar,
            },
            'lapso': {
                'id': council.lapso.id,
                'nombre': council.lapso.nombre,
                'periodo_escolar': council.periodo.nombre,
                'activo': council.estado != 'cerrado',
            },
            'materias': materias_data,
            'promedio_general': str(cs.promedio_ajustado) if cs.promedio_ajustado is not None else None,
            'asistencia': {
                'total_dias': total_dias,
                'dias_presentes': presentes,
                'ausencias': total_dias - presentes,
            },
            'colegio': colegio,
        })
    return boletines
