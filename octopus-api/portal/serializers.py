from datetime import date
from decimal import Decimal
from django.contrib.auth import authenticate
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from secretaria.models import Representante
from cobranza.models import Mensualidad, Pago
from cantina.models import (
    DetalleVentaCantina, RecargaTarjeta as RecargaTarjetaCantina, VentaCantina,
)
from .models import ComprobantePago, RepresentanteUser


# ──────────────────────────────────────────────────────────────────────────────
# AUTENTICACIÓN DEL PORTAL
# ──────────────────────────────────────────────────────────────────────────────

class PortalTokenSerializer(serializers.Serializer):
    """
    Serializer de login para representantes.
    Acepta cédula o correo electrónico + contraseña.
    Retorna tokens JWT junto con datos básicos del representante.

    SEGURIDAD: todos los fallos de autenticación retornan el mismo mensaje
    genérico para evitar username enumeration.
    """
    # max_length limita ataques de payload oversized / DoS en este campo
    cedula_o_email = serializers.CharField(write_only=True, max_length=254)
    contrasena = serializers.CharField(write_only=True, max_length=128)

    # Mensaje genérico único — no distingue entre "no existe", "sin acceso" ni "clave incorrecta"
    _ERROR_GENERICO = 'Credenciales incorrectas o acceso no habilitado.'

    def validate(self, attrs):
        cedula_o_email = attrs.get('cedula_o_email', '').strip()
        contrasena = attrs.get('contrasena', '')

        # Buscar representante por cédula o correo
        representante = (
            Representante.objects.filter(cedula=cedula_o_email).first()
            or Representante.objects.filter(correo__iexact=cedula_o_email).first()
        )

        # SEGURIDAD: mismo error para "no existe", "sin portal_user" y "desactivado"
        if not representante:
            raise serializers.ValidationError(self._ERROR_GENERICO)

        # Verificar que tiene usuario de portal asociado
        try:
            rep_user = representante.portal_user
        except RepresentanteUser.DoesNotExist:
            raise serializers.ValidationError(self._ERROR_GENERICO)

        if not rep_user.esta_activo:
            raise serializers.ValidationError(self._ERROR_GENERICO)

        # Autenticar con Django auth
        user = authenticate(username=rep_user.user.username, password=contrasena)
        # SEGURIDAD: mismo mensaje genérico para contraseña incorrecta o cuenta inactiva
        if not user or not user.is_active:
            raise serializers.ValidationError(self._ERROR_GENERICO)

        # Generar tokens JWT con custom claims del representante
        # Esto permite que el frontend recupere nombre/apellido/cédula al recargar
        # sin hacer una llamada adicional al backend.
        refresh = RefreshToken.for_user(user)
        refresh['representante_id'] = representante.id
        refresh['nombre'] = representante.nombre
        refresh['apellido'] = representante.apellido
        refresh['cedula'] = representante.cedula
        attrs['tokens'] = {
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }
        attrs['representante'] = representante
        attrs['debe_cambiar_password'] = rep_user.debe_cambiar_password
        return attrs


# ──────────────────────────────────────────────────────────────────────────────
# RECUPERACIÓN DE CONTRASEÑA (self-service, sin intervención de un admin)
# ──────────────────────────────────────────────────────────────────────────────

class PortalSolicitarResetSerializer(serializers.Serializer):
    """
    Paso 1: recibe cédula o correo, y si corresponde a un representante con
    portal activo genera un uid+token (Django PasswordResetTokenGenerator,
    stateless — no requiere tabla propia) para incluir en el link del email.

    SEGURIDAD: nunca revela si la cédula/correo existe o no — validate()
    siempre resuelve sin error; la vista decide si envía el email o no,
    pero la respuesta HTTP es idéntica en ambos casos (ver PortalSolicitarResetView).
    """
    cedula_o_email = serializers.CharField(write_only=True, max_length=254)

    def validate(self, attrs):
        cedula_o_email = attrs.get('cedula_o_email', '').strip()
        representante = (
            Representante.objects.filter(cedula=cedula_o_email).first()
            or Representante.objects.filter(correo__iexact=cedula_o_email).first()
        )
        rep_user = None
        if representante:
            try:
                rep_user = representante.portal_user
            except RepresentanteUser.DoesNotExist:
                rep_user = None
        attrs['representante'] = representante if (rep_user and rep_user.esta_activo) else None
        return attrs


class PortalConfirmarResetSerializer(serializers.Serializer):
    """
    Paso 2: valida uid+token del link y la nueva contraseña, y la aplica.
    El token de Django incorpora el hash de la contraseña actual, así que
    dejar de ser válido apenas se usa una vez (o si el usuario ya cambió su
    clave por otra vía) es automático, sin necesidad de marcarlo "usado".
    """
    uid = serializers.CharField(write_only=True)
    token = serializers.CharField(write_only=True)
    contrasena_nueva = serializers.CharField(write_only=True, max_length=128)
    confirmar = serializers.CharField(write_only=True, max_length=128)

    _ERROR_TOKEN = 'El enlace de recuperación es inválido o ya expiró. Solicita uno nuevo.'

    def validate(self, attrs):
        if attrs['contrasena_nueva'] != attrs['confirmar']:
            raise serializers.ValidationError('La nueva contraseña y la confirmación no coinciden.')
        if len(attrs['contrasena_nueva']) < 8:
            raise serializers.ValidationError('La contraseña debe tener al menos 8 caracteres.')

        try:
            rep_user_id = force_str(urlsafe_base64_decode(attrs['uid']))
            rep_user = RepresentanteUser.objects.select_related('user', 'representante').get(pk=rep_user_id)
        except (TypeError, ValueError, OverflowError, RepresentanteUser.DoesNotExist):
            raise serializers.ValidationError(self._ERROR_TOKEN)

        if not rep_user.esta_activo or not default_token_generator.check_token(rep_user.user, attrs['token']):
            raise serializers.ValidationError(self._ERROR_TOKEN)

        attrs['rep_user'] = rep_user
        return attrs


# ──────────────────────────────────────────────────────────────────────────────
# DATOS DEL DASHBOARD
# ──────────────────────────────────────────────────────────────────────────────

class AlumnoDashboardSerializer(serializers.Serializer):
    """Datos básicos del alumno para el dashboard del representante."""
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    apellido = serializers.CharField()
    grado_seccion = serializers.CharField()
    estatus_financiero = serializers.CharField()


class MensualidadSerializer(serializers.ModelSerializer):
    """
    Mensualidad con cálculo de días de mora.
    dias_mora > 0 indica que la mensualidad está vencida y sin pagar.

    monto_recargo/nombre_recargo, monto_descuento/nombre_descuento y
    monto_total son PROSPECTIVOS: se calculan con resolver_recargo()/
    resolver_descuento() evaluados HOY, solo si la mensualidad sigue sin
    pagar (una ya pagada no debe mostrar un recargo/descuento hipotético —
    el real, si aplicó, ya quedó guardado como LineaRecargoPago/
    LineaDescuentoPago inmutable en el momento del cobro, y no se confunde
    con este cálculo de cotización). Recargo y descuento nunca coexisten
    sobre la misma mensualidad (ver ReglaRecargoPago.clean()), así que
    monto_total resta el descuento o suma el recargo, nunca ambos.
    """
    mes_nombre = serializers.SerializerMethodField()
    dias_mora = serializers.SerializerMethodField()
    fecha_vencimiento = serializers.SerializerMethodField()
    monto_recargo = serializers.SerializerMethodField()
    nombre_recargo = serializers.SerializerMethodField()
    monto_descuento = serializers.SerializerMethodField()
    nombre_descuento = serializers.SerializerMethodField()
    monto_total = serializers.SerializerMethodField()
    saldo = serializers.SerializerMethodField()
    monto_recargo_pagado = serializers.SerializerMethodField()
    monto_total_pagado = serializers.SerializerMethodField()

    class Meta:
        model = Mensualidad
        fields = [
            'id', 'mes', 'mes_nombre', 'anio', 'monto_usd', 'monto_pagado', 'saldo',
            'monto_recargo_pagado', 'monto_total_pagado',
            'pagado', 'fecha_pago', 'dias_mora', 'fecha_vencimiento',
            'monto_original_usd', 'porcentaje_beca_aplicado',
            'monto_recargo', 'nombre_recargo',
            'monto_descuento', 'nombre_descuento', 'monto_total',
        ]

    def get_mes_nombre(self, obj):
        return obj.get_mes_display()

    def get_saldo(self, obj):
        # Igual criterio que cobranza/views.py (mensualidades_pendientes /
        # mensualidades_futuras): saldo = max(0, monto_usd - monto_pagado). Tras
        # un abono parcial la mensualidad sigue apareciendo en el portal, pero
        # el representante debe ver/pagar el saldo real, no el monto lleno.
        return max(
            Decimal('0.00'),
            (obj.monto_usd or Decimal('0.00')) - (obj.monto_pagado or Decimal('0.00')),
        )

    def get_monto_recargo_pagado(self, obj):
        from cobranza.deudas import recargo_cobrado_mensualidad
        return str(recargo_cobrado_mensualidad(obj))

    def get_monto_total_pagado(self, obj):
        from cobranza.deudas import recargo_cobrado_mensualidad
        pagado = (obj.monto_pagado or Decimal('0.00')) + recargo_cobrado_mensualidad(obj)
        return str(pagado.quantize(Decimal('0.01')))

    @staticmethod
    def _fecha_vencimiento(obj):
        """Vencimiento real de la cuota (el mismo de mora y cobranza), no el
        fin de mes: así los días de mora del portal coinciden con morosos."""
        from cobranza.mora import fecha_vencimiento_mensualidad
        return fecha_vencimiento_mensualidad(obj)

    def get_fecha_vencimiento(self, obj):
        return self._fecha_vencimiento(obj).isoformat()

    def get_dias_mora(self, obj):
        """Calcula días de mora para mensualidades no pagadas y ya vencidas."""
        if obj.pagado:
            return 0
        hoy = timezone.localdate()
        fecha_vencimiento = self._fecha_vencimiento(obj)
        if hoy > fecha_vencimiento:
            return (hoy - fecha_vencimiento).days
        return 0

    def _resultado_recargo(self, obj):
        """Cachea el resultado en el propio objeto (atributo transitorio, no
        persistido) para no repetir la resolución 3 veces por mensualidad
        (una por cada campo monto_recargo/nombre_recargo/monto_total).

        `context['cache_reglas']` (dict opcional, compartido entre instancias
        de la misma llamada many=True) evita además repetir la query de la
        regla activa por cada mensualidad de la lista -- sin esto, serializar
        N mensualidades disparaba N queries a ReglaRecargoPago (N+1, ver
        PortalDashboardNPlusOneTest). Mismo patrón que ya usa la versión bulk
        en cobranza/recargos.py::calcular_recargos_para_alumnos."""
        if hasattr(obj, '_recargo_resuelto_cache'):
            return obj._recargo_resuelto_cache
        if obj.pagado:
            resultado = None
        else:
            from cobranza.recargos import resolver_recargo
            cache_reglas = self.context.get('cache_reglas')
            resultado = resolver_recargo(obj, timezone.localdate(), _cache_reglas=cache_reglas)
        obj._recargo_resuelto_cache = resultado
        return resultado

    def get_monto_recargo(self, obj):
        resultado = self._resultado_recargo(obj)
        return str(resultado['monto_usd']) if resultado else '0.00'

    def get_nombre_recargo(self, obj):
        resultado = self._resultado_recargo(obj)
        return resultado['nombre'] if resultado else None

    def _tiene_descuento_aplicado(self, obj):
        prefetched = getattr(obj, '_prefetched_objects_cache', {}).get('lineas_descuento')
        if prefetched is not None:
            return bool(prefetched)
        return obj.lineas_descuento.exists()

    def _resultado_descuento(self, obj):
        """Mismo patrón de caché por objeto y `cache_reglas` compartido que
        _resultado_recargo (ver PortalDashboardNPlusOneTest) — usa una clave
        de caché distinta ('_regla_descuento', ver
        descuentos.py::_regla_descuento_activa) así que puede compartir el
        mismo dict `cache_reglas` sin pisar la del recargo.

        Igual que RegistrarPagoView, si la mensualidad ya recibió un descuento
        en un abono previo (LineaDescuentoPago), no se vuelve a aplicar.
        """
        if hasattr(obj, '_descuento_resuelto_cache'):
            return obj._descuento_resuelto_cache
        if obj.pagado or self._tiene_descuento_aplicado(obj):
            resultado = None
        else:
            from cobranza.descuentos import resolver_descuento
            cache_reglas = self.context.get('cache_reglas')
            resultado = resolver_descuento(obj, timezone.localdate(), _cache_reglas=cache_reglas)
        obj._descuento_resuelto_cache = resultado
        return resultado

    def get_monto_descuento(self, obj):
        resultado = self._resultado_descuento(obj)
        return str(resultado['monto_descontado_usd']) if resultado else '0.00'

    def get_nombre_descuento(self, obj):
        resultado = self._resultado_descuento(obj)
        return resultado['nombre'] if resultado else None

    def get_monto_total(self, obj):
        # Si ya está pagada se devuelve el nominal sin recargo/descuento hipotético.
        if obj.pagado:
            return str((obj.monto_usd or Decimal('0.00')).quantize(Decimal('0.01')))
        # Parte del saldo pendiente real (monto_usd - monto_pagado), no del
        # monto bruto: tras un abono parcial el portal debe reflejar lo que
        # realmente falta por pagar en caja. Recargo y descuento nunca coexisten
        # sobre la misma mensualidad (validado en ReglaRecargoPago.clean()).
        saldo = self.get_saldo(obj)
        resultado_recargo = self._resultado_recargo(obj)
        recargo = resultado_recargo['monto_usd'] if resultado_recargo else Decimal('0.00')
        resultado_descuento = self._resultado_descuento(obj)
        descuento = resultado_descuento['monto_descontado_usd'] if resultado_descuento else Decimal('0.00')
        total = max(Decimal('0.00'), saldo + recargo - descuento)
        return str(total.quantize(Decimal('0.01')))


class PagoHistorialSerializer(serializers.ModelSerializer):
    """Historial de pagos del representante consolidado por operación real
    (incluyendo recargos por mora y métodos mixtos, descontando vuelto)."""
    concepto = serializers.SerializerMethodField()
    monto_usd = serializers.SerializerMethodField()
    monto_recargo_usd = serializers.SerializerMethodField()
    monto_capital_usd = serializers.SerializerMethodField()
    tiene_recargo = serializers.SerializerMethodField()
    metodos_pago = serializers.SerializerMethodField()
    lineas_recargo = serializers.SerializerMethodField()

    class Meta:
        model = Pago
        fields = [
            'id', 'factura_id', 'fecha_pago', 'monto_usd',
            'monto_recargo_usd', 'monto_capital_usd', 'tiene_recargo',
            'metodo_pago', 'metodos_pago', 'lineas_recargo', 'estatus', 'concepto',
        ]

    def _resumen(self, obj):
        if hasattr(obj, '_resumen_operacion_cache'):
            return obj._resumen_operacion_cache
        resumenes = self.context.get('resumenes_operacion')
        clave = obj.operacion_uuid or obj.id
        if resumenes is not None and clave in resumenes:
            resumen = resumenes[clave]
        else:
            from cobranza.deudas import resumen_operacion_pago
            resumen = resumen_operacion_pago(obj)
        obj._resumen_operacion_cache = resumen
        return resumen

    def get_concepto(self, obj):
        return obj.get_concepto_display()

    def get_monto_usd(self, obj):
        return str(self._resumen(obj)['monto_neto_usd'])

    def get_monto_recargo_usd(self, obj):
        return str(self._resumen(obj)['monto_recargo_usd'])

    def get_monto_capital_usd(self, obj):
        return str(self._resumen(obj)['monto_capital_usd'])

    def get_tiene_recargo(self, obj):
        return self._resumen(obj)['monto_recargo_usd'] > Decimal('0.00')

    def get_metodos_pago(self, obj):
        return self._resumen(obj)['metodos_pago']

    def get_lineas_recargo(self, obj):
        return [
            {'nombre': r['nombre'], 'monto_usd': str(r['monto_usd'])}
            for r in self._resumen(obj)['lineas_recargo']
        ]


class PortalPerfilSerializer(serializers.Serializer):
    """
    Perfil del representante autenticado para el portal (mi-perfil).
    Combina datos editables del User (first_name/last_name/email) y de
    PerfilUsuario.foto (mismo modelo que usa el portal docente, ya existe
    para cualquier usuario vía la señal create_perfil_usuario) con datos
    propios de Representante (telefono editable, cedula solo lectura).
    """
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    email = serializers.EmailField()
    username = serializers.CharField(read_only=True)
    foto = serializers.SerializerMethodField()
    cedula = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()

    def get_foto(self, user):
        try:
            return user.perfil.foto.url if user.perfil.foto else None
        except Exception:
            return None

    def get_cedula(self, user):
        return user.representante_portal.representante.cedula

    def get_telefono(self, user):
        return user.representante_portal.representante.telefono


# ──────────────────────────────────────────────────────────────────────────────
# CANTINA — SALDO Y RECARGA DE TARJETA PREPAGO (Fase 3 del portal, cantina.md §5.6)
# ──────────────────────────────────────────────────────────────────────────────

class TarjetaCantinaPortalSerializer(serializers.Serializer):
    """
    Estado de la tarjeta de cantina de un alumno del representante autenticado.
    Serializa dicts (no instancias de modelo) armados en PortalSaldoTarjetaView,
    porque un alumno puede no tener tarjeta asignada todavía (tiene_tarjeta=False)
    y en ese caso no existe ninguna instancia de TarjetaPrepago que serializar.
    """
    alumno_id = serializers.IntegerField()
    alumno_nombre = serializers.CharField()
    grado_seccion = serializers.CharField(allow_null=True)
    tiene_tarjeta = serializers.BooleanField()
    tarjeta_id = serializers.IntegerField(allow_null=True)
    saldo = serializers.CharField(allow_null=True)
    estado = serializers.CharField(allow_null=True)
    estado_display = serializers.CharField(allow_null=True)
    limite_credito = serializers.CharField(allow_null=True)
    en_negativo = serializers.BooleanField()
    saldo_negativo_desde = serializers.DateField(allow_null=True)
    dias_en_negativo = serializers.IntegerField()


class PagoDeudaTarjetaPortalSerializer(serializers.Serializer):
    """Entrada mínima del pago interno: el titular siempre sale del JWT."""
    tarjeta_id = serializers.IntegerField(min_value=1)
    monto_usd = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))


class DetalleConsumoPortalSerializer(serializers.ModelSerializer):
    """Línea de una compra de cantina/librería: qué producto y cuántas unidades."""
    producto_nombre = serializers.CharField(source='producto.nombre', read_only=True)

    class Meta:
        model = DetalleVentaCantina
        fields = ['id', 'producto_nombre', 'cantidad', 'precio_unitario', 'subtotal']


class ConsumoCantinaPortalSerializer(serializers.ModelSerializer):
    """
    Compra de cantina/librería para el estado de cuenta del portal. Sin datos
    del cajero ni motivos internos (descuento/anulación): el representante solo
    ve qué se compró, cuánto costó y cómo se pagó.
    """
    alumno_nombre = serializers.SerializerMethodField()
    area_display = serializers.CharField(source='get_area_display', read_only=True)
    metodo_pago_display = serializers.CharField(source='get_metodo_pago_display', read_only=True)
    subtotal_usd = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    saldo_pendiente_usd = serializers.SerializerMethodField()
    items = DetalleConsumoPortalSerializer(source='detalles', many=True, read_only=True)

    class Meta:
        model = VentaCantina
        fields = [
            'id', 'creado_en', 'alumno_nombre', 'area', 'area_display',
            'metodo_pago', 'metodo_pago_display', 'estado', 'subtotal_usd',
            'descuento_usd', 'total_usd', 'saldo_tarjeta_despues',
            'saldo_pendiente_usd', 'items',
        ]

    def get_alumno_nombre(self, obj):
        return f'{obj.alumno.nombre} {obj.alumno.apellido}' if obj.alumno else None

    def get_saldo_pendiente_usd(self, obj):
        # Solo las ventas cargadas a la cuenta del representante tienen cargo.
        cargo = getattr(obj, 'cargo', None)
        return str(cargo.saldo_usd) if cargo and cargo.estado == 'pendiente' else None


class RecargaTarjetaPortalSerializer(serializers.ModelSerializer):
    """
    Recarga de tarjeta de cantina solicitada desde el portal. De solo lectura:
    PortalRecargarTarjetaView arma y valida los campos a mano (monto derivado
    con la tasa vigente, referencia normalizada, antifraude cruzado) antes de
    llamar a RecargaTarjeta.objects.create(...) — este serializer solo formatea
    la respuesta 201, no se usa para validar la creación.
    """
    metodo_pago_display = serializers.SerializerMethodField()
    estatus_display = serializers.SerializerMethodField()
    alumno_id = serializers.IntegerField(source='tarjeta.alumno_id', read_only=True)

    class Meta:
        model = RecargaTarjetaCantina
        fields = [
            'id', 'tarjeta', 'alumno_id', 'metodo_pago', 'metodo_pago_display',
            'monto_usd', 'tasa_aplicada', 'monto_ves', 'banco_receptor',
            'banco_procedencia', 'referencia', 'comprobante', 'estatus',
            'estatus_display', 'registrado_por_portal', 'creado_en', 'revisado_en',
        ]
        read_only_fields = fields

    def get_metodo_pago_display(self, obj):
        return dict(Pago.METODOS).get(obj.metodo_pago, obj.metodo_pago)

    def get_estatus_display(self, obj):
        return obj.get_estatus_display()


class ComprobantePagoSerializer(serializers.ModelSerializer):
    """Serializer completo de ComprobantePago para creación y consulta."""
    estatus_display = serializers.SerializerMethodField()
    # Datos legibles de la mensualidad para que el portal muestre "Octubre
    # 2026 · Pedro Gonzalez" junto al estado, sin una consulta extra por
    # comprobante (la vista hace select_related('mensualidad__alumno')).
    mes_nombre = serializers.CharField(source='mensualidad.get_mes_display', read_only=True)
    anio = serializers.IntegerField(source='mensualidad.anio', read_only=True)
    alumno_id = serializers.IntegerField(source='mensualidad.alumno_id', read_only=True)
    alumno_nombre = serializers.SerializerMethodField()
    mensualidad_ids = serializers.SerializerMethodField()
    mensualidades_detalle = serializers.SerializerMethodField()
    cantidad_mensualidades = serializers.SerializerMethodField()
    monto_pagado_usd = serializers.SerializerMethodField()

    class Meta:
        model = ComprobantePago
        fields = [
            'id', 'mensualidad', 'archivo', 'fecha_subida',
            'estatus', 'estatus_display', 'observaciones',
            'mes_nombre', 'anio', 'alumno_id', 'alumno_nombre',
            'mensualidad_ids', 'mensualidades_detalle', 'cantidad_mensualidades',
            'monto_pagado_usd',
        ]
        read_only_fields = ['fecha_subida', 'estatus', 'subido_por_ip']

    def get_monto_pagado_usd(self, obj):
        if obj.estatus != 'aprobado' or not obj.pago_id:
            return None
        from cobranza.deudas import monto_cobrado_mensualidades_en_operacion
        ids = [m.id for m in self._mensualidades(obj)]
        return str(monto_cobrado_mensualidades_en_operacion(obj.pago, ids))

    def get_estatus_display(self, obj):
        return obj.get_estatus_display()

    def get_alumno_nombre(self, obj):
        alumno = obj.mensualidad.alumno
        return f'{alumno.nombre} {alumno.apellido}'

    @staticmethod
    def _mensualidades(obj):
        return obj.mensualidades_incluidas()

    def get_mensualidad_ids(self, obj):
        return [mensualidad.id for mensualidad in self._mensualidades(obj)]

    def get_cantidad_mensualidades(self, obj):
        return len(self._mensualidades(obj))

    def get_mensualidades_detalle(self, obj):
        return [
            {
                'id': mensualidad.id,
                'mes': mensualidad.mes,
                'mes_nombre': mensualidad.get_mes_display(),
                'anio': mensualidad.anio,
                'alumno_id': mensualidad.alumno_id,
                'alumno_nombre': f'{mensualidad.alumno.nombre} {mensualidad.alumno.apellido}',
                'monto_usd': str(mensualidad.monto_usd),
            }
            for mensualidad in self._mensualidades(obj)
        ]
