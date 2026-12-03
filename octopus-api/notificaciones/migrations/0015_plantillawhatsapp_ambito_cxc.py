from django.db import migrations, models


def crear_plantillas_cxc(apps, schema_editor):
    Plantilla = apps.get_model('notificaciones', 'PlantillaWhatsApp')
    plantillas = [
        (
            'Recordatorio amable de consumo', 'recordatorio', True,
            'Hola {{titular.nombre}}, le saludamos de *{{colegio.nombre}}*.\n\n'
            'Tiene un saldo pendiente de *{{deuda.total}}* por consumos de cantina y/o librería.\n'
            '{{deuda.detalle}}\n\nSi ya realizó el pago, por favor ignore este mensaje. ¡Gracias!',
        ),
        (
            'Segundo aviso de consumo', 'segundo_aviso', False,
            '*Segundo aviso de pago pendiente*\n\nEstimado/a {{titular.nombre}}, su cuenta presenta '
            '*{{dias_atraso}} días de antigüedad*.\n\n{{deuda.detalle}}\n\nTotal pendiente: '
            '*{{deuda.total}}*\n\nAgradecemos regularizar a la brevedad.',
        ),
        (
            'Detalle por área', 'personalizada', False,
            'Hola {{titular.nombre}}. Este es el detalle de su cuenta en {{colegio.nombre}}:\n\n'
            'Cantina: *{{deuda.cantina}}*\nLibrería: *{{deuda.libreria}}*\n'
            'Total: *{{deuda.total}}*\n\nAlumnos asociados: {{alumnos.nombres}}.',
        ),
    ]
    for nombre, tipo, predeterminada, cuerpo in plantillas:
        Plantilla.objects.get_or_create(
            nombre=nombre, ambito='cantina_libreria',
            defaults={
                'tipo': tipo, 'predeterminada': predeterminada, 'activa': True,
                'area_cxc': 'todas', 'cuerpo': cuerpo,
            },
        )


def eliminar_plantillas_cxc(apps, schema_editor):
    apps.get_model('notificaciones', 'PlantillaWhatsApp').objects.filter(
        ambito='cantina_libreria',
        nombre__in=['Recordatorio amable de consumo', 'Segundo aviso de consumo', 'Detalle por área'],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [('notificaciones', '0014_semilla_plantillas_aviso')]
    operations = [
        migrations.AddField(
            model_name='plantillawhatsapp', name='ambito',
            field=models.CharField(
                choices=[('cobranza_escolar', 'Cobranza escolar'), ('cantina_libreria', 'Cantina y librería')],
                db_index=True, default='cobranza_escolar', max_length=24,
            ),
        ),
        migrations.AddField(
            model_name='plantillawhatsapp', name='area_cxc',
            field=models.CharField(
                choices=[('todas', 'Cantina y librería'), ('cantina', 'Solo cantina'), ('libreria', 'Solo librería')],
                default='todas', max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name='notificacionlog', name='tipo',
            field=models.CharField(
                choices=[
                    ('mora_dia_0', 'Aviso factura (Dia 0)'), ('mora_dia_5', 'Recordatorio (Dia 5)'),
                    ('mora_dia_10', 'Segundo aviso (Dia 10)'), ('mora_dia_15', 'Alerta director (Dia 15)'),
                    ('comprobante', 'Comprobante subido'), ('comprobante_inscripcion', 'Comprobante de inscripción'),
                    ('bienvenida', 'Bienvenida portal'), ('reset_password', 'Recuperación de contraseña'),
                    ('pago_exitoso', 'Pago confirmado'), ('comprobante_aprobado', 'Comprobante del portal aprobado'),
                    ('comprobante_rechazado', 'Comprobante del portal rechazado'), ('prueba', 'Mensaje de prueba'),
                    ('cobro_whatsapp', 'Cobro por WhatsApp'), ('cobro_cxc_whatsapp', 'Cobro CxC por WhatsApp'),
                    ('otro', 'Otro'),
                ], default='otro', max_length=30,
            ),
        ),
        migrations.RunPython(crear_plantillas_cxc, eliminar_plantillas_cxc),
    ]
