from django.db import migrations


PLANTILLAS_0015 = {
    'Recordatorio amable de consumo': (
        'Hola {{titular.nombre}}, le saludamos de *{{colegio.nombre}}*.\n\n'
        'Tiene un saldo pendiente de *{{deuda.total}}* por consumos de cantina y/o librería.\n'
        '{{deuda.detalle}}\n\nSi ya realizó el pago, por favor ignore este mensaje. ¡Gracias!'
    ),
    'Segundo aviso de consumo': (
        '*Segundo aviso de pago pendiente*\n\nEstimado/a {{titular.nombre}}, su cuenta presenta '
        '*{{dias_atraso}} días de antigüedad*.\n\n{{deuda.detalle}}\n\nTotal pendiente: '
        '*{{deuda.total}}*\n\nAgradecemos regularizar a la brevedad.'
    ),
    'Detalle por área': (
        'Hola {{titular.nombre}}. Este es el detalle de su cuenta en {{colegio.nombre}}:\n\n'
        'Cantina: *{{deuda.cantina}}*\nLibrería: *{{deuda.libreria}}*\n'
        'Total: *{{deuda.total}}*\n\nAlumnos asociados: {{alumnos.nombres}}.'
    ),
}

PLANTILLAS_0016 = {
    'Recordatorio amable de consumo': (
        'Hola {{titular.nombre}}.\n\n'
        'Tienes los siguientes consumos pendientes:\n\n'
        '{{deuda.productos}}\n\n'
        '*Total pendiente: {{deuda.total_bs}}*'
    ),
    'Segundo aviso de consumo': (
        '*Segundo aviso de pago pendiente*\n\n'
        'Estimado/a {{titular.nombre}}, su cuenta presenta *{{dias_atraso}} días de antigüedad*.\n\n'
        '{{deuda.productos}}\n\n'
        '*Total pendiente: {{deuda.total_bs}}*\n\n'
        'Agradecemos regularizar a la brevedad.'
    ),
    'Detalle por área': (
        'Hola {{titular.nombre}}. Este es el detalle de su cuenta en {{colegio.nombre}}:\n\n'
        '{{deuda.productos}}\n\n'
        'Cantina: *{{deuda.cantina_bs}}*\n'
        'Librería: *{{deuda.libreria_bs}}*\n'
        '*Total pendiente: {{deuda.total_bs}}*\n\n'
        'Alumnos asociados: {{alumnos.nombres}}.'
    ),
}


def actualizar_plantillas_cxc_bolivares(apps, schema_editor):
    """Actualiza solo las plantillas sembradas sin tocar versiones personalizadas."""
    Plantilla = apps.get_model('notificaciones', 'PlantillaWhatsApp')
    for nombre, cuerpo_anterior in PLANTILLAS_0015.items():
        Plantilla.objects.filter(
            ambito='cantina_libreria',
            nombre=nombre,
            cuerpo=cuerpo_anterior,
        ).update(cuerpo=PLANTILLAS_0016[nombre])


def revertir_plantillas_cxc_bolivares(apps, schema_editor):
    Plantilla = apps.get_model('notificaciones', 'PlantillaWhatsApp')
    for nombre, cuerpo_nuevo in PLANTILLAS_0016.items():
        Plantilla.objects.filter(
            ambito='cantina_libreria',
            nombre=nombre,
            cuerpo=cuerpo_nuevo,
        ).update(cuerpo=PLANTILLAS_0015[nombre])


class Migration(migrations.Migration):
    dependencies = [('notificaciones', '0015_plantillawhatsapp_ambito_cxc')]
    operations = [
        migrations.RunPython(
            actualizar_plantillas_cxc_bolivares,
            revertir_plantillas_cxc_bolivares,
        ),
    ]
