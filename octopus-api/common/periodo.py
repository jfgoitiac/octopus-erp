"""
Helper neutral para determinar el período escolar activo, sin depender de
ningún app en particular. Vive fuera de `secretaria` y `academico` para que
ambos (y cualquier otro consumidor futuro) puedan importarlo sin crear un
ciclo de imports entre esos dos apps.

Movido desde `academico/services.py::_periodo_escolar_activo` — misma
lógica y mismo fallback, solo con los imports de modelos movidos a nivel de
función (en vez de nivel de módulo) para evitar cualquier ciclo.
"""

from django.db import models, transaction


def periodo_escolar_activo():
    """Determina el período escolar a mostrar: la configuración del sistema
    si existe, o el período más reciente con actividad de calificaciones, o el default
    del modelo Lapso como último recurso."""
    from secretaria.services.configuracion_institucional import obtener_configuracion_sistema
    from academico.models import Lapso

    config = obtener_configuracion_sistema(permitir_fallback_global=True)
    if config and config.periodo_escolar_activo:
        return config.periodo_escolar_activo

    # La fuente canónica puede ser legacy o plan. Consultar Lapso evita que una
    # instalación que ya solo use PlanEvaluacion quede anclada al fallback.
    ultimo_lapso = (
        Lapso.objects.filter(
            models.Q(notas__isnull=False)
            | models.Q(configuraciones_calificacion__isnull=False)
            | models.Q(planes_evaluacion__isnull=False)
        )
        .order_by('-periodo_escolar')
        .first()
    )
    if ultimo_lapso:
        return ultimo_lapso.periodo_escolar

    return '2025-2026'


def asegurar_sede_principal(config=None):
    """Retorna la sede principal activa, creándola a partir de ConfiguracionSistema
    si la instalación aún no tiene ninguna sede registrada."""
    from multisede.models import Sede
    from secretaria.services.configuracion_institucional import obtener_configuracion_sistema

    sede = Sede.objects.filter(activa=True).order_by('id').first()
    if sede:
        return sede

    cfg = config or obtener_configuracion_sistema(permitir_fallback_global=True)
    nombre_sede = (getattr(cfg, 'nombre_colegio', '') or '').strip() or 'Sede Principal'
    sede_principal, _ = Sede.objects.get_or_create(
        nombre=nombre_sede,
        defaults={
            'rif': (getattr(cfg, 'rif', '') or '').strip()[:20],
            'direccion': getattr(cfg, 'direccion_colegio', '') or '',
            'telefono': (getattr(cfg, 'telefono_colegio', '') or '').strip()[:20],
            'correo': getattr(cfg, 'correo_colegio', '') or '',
            'municipio': (getattr(cfg, 'municipio', '') or '').strip()[:100],
            'estado': (getattr(cfg, 'estado_colegio', '') or '').strip()[:100],
            'activa': True,
            'configuracion': cfg,
        },
    )
    if not sede_principal.activa:
        sede_principal.activa = True
        sede_principal.save(update_fields=['activa'])
    return sede_principal


def _asegurar_grado_seccion(periodo, nombre):
    """Crea o recupera un GradoSeccion para `periodo` evitando choques de código."""
    from academico.models import GradoSeccion

    limpio = (nombre or '').strip()
    if not limpio:
        return None
    existente = GradoSeccion.objects.filter(periodo=periodo, nombre__iexact=limpio).first()
    if existente:
        return existente

    codigo_base = limpio.upper()[:50]
    codigo = codigo_base
    sufijo = 1
    while GradoSeccion.objects.filter(periodo=periodo, codigo=codigo).exists():
        sufijo += 1
        etiqueta = f'_{sufijo}'
        codigo = f'{codigo_base[:50 - len(etiqueta)]}{etiqueta}'

    grado, _ = GradoSeccion.objects.get_or_create(
        periodo=periodo,
        nombre=limpio,
        defaults={'codigo': codigo, 'activo': True},
    )
    return grado


def poblar_contexto_periodo(periodo):
    """Puebla grados (`GradoSeccion`) desde `ConfiguracionGrado` y `Materia`,
    y vincula registros legacy sin `periodo_id`/`grado_id` (`Lapso`, `Materia`)
    para que Notas, Asistencia, Boletines y Consejos funcionen de inmediato."""
    from academico.models import Lapso, Materia
    from secretaria.models import ConfiguracionGrado

    if not periodo:
        return

    nombres_grado = []
    vistos = set()
    for nombre in ConfiguracionGrado.objects.order_by('grado_seccion').values_list('grado_seccion', flat=True):
        limpio = (nombre or '').strip()
        if limpio and limpio.lower() not in vistos:
            vistos.add(limpio.lower())
            nombres_grado.append(limpio)

    for nombre in Materia.objects.filter(activa=True).values_list('grado_seccion', flat=True).distinct():
        limpio = (nombre or '').strip()
        if limpio and limpio.lower() not in vistos:
            vistos.add(limpio.lower())
            nombres_grado.append(limpio)

    grados_por_nombre = {}
    for nombre in nombres_grado:
        grado = _asegurar_grado_seccion(periodo, nombre)
        if grado:
            grados_por_nombre[nombre.lower()] = grado

    # Vincular lapsos legacy del mismo periodo_escolar que aún tengan periodo=NULL
    Lapso.objects.filter(
        periodo__isnull=True,
        periodo_escolar=periodo.nombre,
    ).update(periodo=periodo)

    # Si el período está activo, vincular materias legacy sin período/grado
    if periodo.estado == 'activo':
        materias_huerfanas = Materia.objects.filter(
            models.Q(periodo__isnull=True) | models.Q(periodo=periodo, grado__isnull=True)
        )
        for materia in materias_huerfanas:
            grado_obj = grados_por_nombre.get((materia.grado_seccion or '').strip().lower())
            if not grado_obj and materia.grado_seccion:
                grado_obj = _asegurar_grado_seccion(periodo, materia.grado_seccion)
                if grado_obj:
                    grados_por_nombre[(materia.grado_seccion or '').strip().lower()] = grado_obj
            cambios = []
            if materia.sede_id is None:
                materia.sede_id = periodo.sede_id
                cambios.append('sede')
            if materia.periodo_id is None:
                materia.periodo_id = periodo.id
                cambios.append('periodo')
            if grado_obj and materia.grado_id is None:
                materia.grado_id = grado_obj.id
                cambios.append('grado')
            if cambios:
                materia.save(update_fields=cambios)


def sincronizar_periodo_desde_configuracion(config, sede_id=None, usuario=None):
    """Asegura que el Año Escolar definido en `ConfiguracionSistema` exista como
    `PeriodoEscolar` en las sedes correspondientes.

    Reglas de seguridad:
    - Si la sede no tiene ningún período activo, crea el nuevo como `activo`.
    - Si ya existe otro período activo en la sede, crea el nuevo como `planificado`
      para no forzar el cierre de un período con lapsos/notas abiertas.
    - Si ya existe un período con el mismo nombre en la sede, actualiza sus fechas
      siempre que no se solapen con otro período de la misma sede.
    - Si las fechas se solapan con otro período, no falla con 500: reporta el
      conflicto en el resumen devuelto para informar al usuario.
    """
    from academico.models import PeriodoEscolar
    from multisede.models import Sede
    from usuarios.models import LogAuditoria

    nombre = (getattr(config, 'periodo_escolar_activo', '') or '').strip()
    fecha_inicio = getattr(config, 'fecha_inicio_ano_escolar', None)
    fecha_fin = getattr(config, 'fecha_fin_ano_escolar', None)
    if not nombre or not fecha_inicio or not fecha_fin or fecha_fin < fecha_inicio:
        return None

    if sede_id:
        sedes = list(Sede.objects.filter(pk=sede_id, activa=True))
    else:
        sedes = list(Sede.objects.filter(configuracion_id=config.pk, activa=True).order_by('id'))
        if not sedes:
            sedes = list(Sede.objects.filter(activa=True).order_by('id'))
        if not sedes:
            sedes = [asegurar_sede_principal(config)]

    if not sedes:
        return None

    detalles = []
    conflictos = []
    periodo_activo_actual = None

    for sede in sedes:
        with transaction.atomic():
            periodos_sede = PeriodoEscolar.objects.select_for_update().filter(sede=sede)
            existente = periodos_sede.filter(nombre=nombre).first()

            if existente:
                if existente.fecha_inicio == fecha_inicio and existente.fecha_fin == fecha_fin:
                    detalles.append({
                        'sede_id': sede.id,
                        'sede_nombre': sede.nombre,
                        'periodo_id': existente.id,
                        'estado': existente.estado,
                        'accion': 'sin_cambios',
                    })
                    continue

                solapado = periodos_sede.filter(
                    fecha_inicio__lte=fecha_fin,
                    fecha_fin__gte=fecha_inicio,
                ).exclude(pk=existente.pk).first()
                if solapado:
                    conflictos.append({
                        'sede_id': sede.id,
                        'sede_nombre': sede.nombre,
                        'conflicto_con': solapado.nombre,
                    })
                    detalles.append({
                        'sede_id': sede.id,
                        'sede_nombre': sede.nombre,
                        'periodo_id': existente.id,
                        'estado': existente.estado,
                        'accion': 'conflicto_fechas',
                        'conflicto_con': solapado.nombre,
                    })
                    continue

                existente.fecha_inicio = fecha_inicio
                existente.fecha_fin = fecha_fin
                existente.save()
                detalles.append({
                    'sede_id': sede.id,
                    'sede_nombre': sede.nombre,
                    'periodo_id': existente.id,
                    'estado': existente.estado,
                    'accion': 'actualizado',
                })
                continue

            solapado = periodos_sede.filter(
                fecha_inicio__lte=fecha_fin,
                fecha_fin__gte=fecha_inicio,
            ).first()
            if solapado:
                conflictos.append({
                    'sede_id': sede.id,
                    'sede_nombre': sede.nombre,
                    'conflicto_con': solapado.nombre,
                })
                detalles.append({
                    'sede_id': sede.id,
                    'sede_nombre': sede.nombre,
                    'periodo_id': None,
                    'estado': None,
                    'accion': 'conflicto_fechas',
                    'conflicto_con': solapado.nombre,
                })
                continue

            activo_actual = periodos_sede.filter(estado='activo').first()
            estado_nuevo = 'planificado' if activo_actual else 'activo'
            if activo_actual and not periodo_activo_actual:
                periodo_activo_actual = activo_actual.nombre

            creado = PeriodoEscolar.objects.create(
                sede=sede,
                nombre=nombre,
                fecha_inicio=fecha_inicio,
                fecha_fin=fecha_fin,
                estado=estado_nuevo,
            )
            poblar_contexto_periodo(creado)
            accion_sede = 'creado_planificado' if activo_actual else 'creado_activo'
            detalles.append({
                'sede_id': sede.id,
                'sede_nombre': sede.nombre,
                'periodo_id': creado.id,
                'estado': creado.estado,
                'accion': accion_sede,
            })
            if usuario is not None:
                LogAuditoria.objects.create(
                    usuario=usuario,
                    accion='Creación automática de período escolar desde Configuración',
                    modulo='academico',
                    detalles={
                        'periodo_id': creado.id,
                        'sede_id': sede.id,
                        'nombre': creado.nombre,
                        'estado': creado.estado,
                    },
                )

    acciones = {item['accion'] for item in detalles}
    if 'creado_activo' in acciones:
        accion_global = 'creado_activo'
    elif 'creado_planificado' in acciones:
        accion_global = 'creado_planificado'
    elif 'actualizado' in acciones:
        accion_global = 'actualizado'
    elif 'conflicto_fechas' in acciones:
        accion_global = 'conflicto_fechas'
    else:
        accion_global = 'sin_cambios'

    return {
        'accion': accion_global,
        'nombre': nombre,
        'periodo_activo_actual': periodo_activo_actual,
        'sedes': detalles,
        'conflictos': conflictos,
    }
