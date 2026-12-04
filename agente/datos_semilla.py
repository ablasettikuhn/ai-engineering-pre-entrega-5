"""Datos de ejemplo del club (FICTICIOS).

Los datos de socios reales son privados, así que el club, los socios, los
profesores y los montos son inventados. Las fechas se calculan relativas a
`hoy`, así el escenario es siempre coherente (una cuota "por vencer" vence en
4 días, una "vencida" venció hace 45 días), corras el demo el día que lo corras.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

NOMBRE_CLUB = "Club Deportivo Las Acacias (ficticio)"

# plan_id, nombre, cuota mensual ($), qué incluye
PLANES: list[tuple[str, str, int, str]] = [
    ("COMPLETO", "Completo", 52_000, "Gimnasio, pileta y todas las clases"),
    ("GIMNASIO", "Gimnasio", 34_000, "Sala de musculación, funcional y spinning"),
    ("PILETA", "Pileta", 30_000, "Pileta libre, natación y aquagym"),
    ("FAMILIAR", "Familiar", 89_000, "Plan Completo para hasta 4 integrantes"),
    ("ESTUDIANTE", "Estudiante", 26_000, "Gimnasio y pileta, con credencial estudiantil"),
    ("SENIOR", "Senior (+65)", 24_000, "Pileta, aquagym y yoga"),
]

# actividad_id, nombre, días, horario, profesor/a, cupo, inscriptos actuales, planes que la incluyen
ACTIVIDADES: list[tuple[str, str, str, str, str, int, int, str]] = [
    ("NAT-AD", "Natación adultos", "martes y jueves", "19:00", "Paula Sosa", 20, 17,
     "COMPLETO,PILETA,FAMILIAR,ESTUDIANTE"),
    ("YOGA", "Yoga", "sábado", "10:00", "Julián Vera", 15, 15, "COMPLETO,FAMILIAR,SENIOR"),
    ("FUNC", "Funcional", "lunes y miércoles", "18:00", "Nicolás Ibarra", 25, 22,
     "COMPLETO,GIMNASIO,FAMILIAR,ESTUDIANTE"),
    ("BASQ", "Básquet recreativo", "viernes", "20:00", "Martina Quiroga", 12, 12,
     "COMPLETO,FAMILIAR"),
    ("AQUA", "Aquagym", "lunes, miércoles y viernes", "09:00", "Paula Sosa", 18, 9,
     "COMPLETO,PILETA,FAMILIAR,SENIOR"),
    ("SPIN", "Spinning", "martes y jueves", "07:30", "Lucas Benítez", 20, 20,
     "COMPLETO,GIMNASIO,FAMILIAR,ESTUDIANTE"),
]


@dataclass(frozen=True, slots=True)
class SocioSemilla:
    numero: int
    nombre: str
    apellido: str
    email: str
    anios_antiguedad: int
    plan_id: str
    estado: str  # activa | vencida | suspendida | baja
    dias_hasta_vencimiento: int  # negativo = ya venció
    cuotas_adeudadas: int
    inscripciones: tuple[tuple[str, str], ...]  # (actividad_id, estado)


SOCIOS: list[SocioSemilla] = [
    SocioSemilla(1001, "Laura", "Méndez", "laura.mendez@example.com", 3, "COMPLETO", "activa", 20, 0,
                 (("NAT-AD", "confirmada"), ("YOGA", "confirmada"))),
    SocioSemilla(1002, "Martín", "García", "martin.garcia@example.com", 1, "GIMNASIO", "activa", 12, 0,
                 (("FUNC", "confirmada"),)),
    SocioSemilla(1003, "Martín", "García", "mgarcia.familia@example.com", 6, "FAMILIAR", "vencida", -45, 2,
                 (("NAT-AD", "confirmada"),)),
    SocioSemilla(1004, "Sofía", "Ruiz", "sofia.ruiz@example.com", 2, "PILETA", "suspendida", -95, 3,
                 (("NAT-AD", "suspendida por deuda"),)),
    SocioSemilla(1005, "Diego", "Fernández", "diego.fernandez@example.com", 4, "COMPLETO", "activa", 25, 0,
                 (("FUNC", "confirmada"), ("BASQ", "lista de espera"))),
    SocioSemilla(1006, "Ana", "Torres", "ana.torres@example.com", 1, "ESTUDIANTE", "activa", 4, 0,
                 (("SPIN", "confirmada"),)),
    SocioSemilla(1007, "Carlos", "Pereyra", "carlos.pereyra@example.com", 8, "SENIOR", "activa", 18, 0,
                 (("AQUA", "confirmada"), ("YOGA", "lista de espera"))),
    SocioSemilla(1008, "Valentina", "López", "valentina.lopez@example.com", 2, "GIMNASIO", "baja", -200, 0,
                 ()),
]

_MEDIOS_DE_PAGO = ("débito automático", "transferencia", "tarjeta de crédito", "efectivo en secretaría")


def _restar_meses(fecha: date, meses: int) -> date:
    """Resta meses manteniendo el día (o el último día válido del mes)."""
    anio, mes = divmod(fecha.year * 12 + fecha.month - 1 - meses, 12)
    dia = min(fecha.day, 28)
    return date(anio, mes + 1, dia)


def generar(hoy: date) -> dict[str, list[tuple[object, ...]]]:
    """Devuelve las filas de cada tabla, con fechas calculadas desde `hoy`."""
    cuotas = {plan_id: cuota for plan_id, _, cuota, _ in PLANES}
    socios: list[tuple[object, ...]] = []
    membresias: list[tuple[object, ...]] = []
    pagos: list[tuple[object, ...]] = []
    inscripciones: list[tuple[object, ...]] = []

    for s in SOCIOS:
        alta = _restar_meses(hoy, 12 * s.anios_antiguedad)
        vencimiento = hoy + timedelta(days=s.dias_hasta_vencimiento)
        socios.append((s.numero, s.nombre, s.apellido, s.email, alta.isoformat()))
        membresias.append((s.numero, s.plan_id, s.estado, vencimiento.isoformat(), s.cuotas_adeudadas))

        # La última cuota pagada cubre el mes que termina en `vencimiento`.
        ultimo_pago = vencimiento - timedelta(days=30)
        for k in range(6):
            fecha_pago = _restar_meses(ultimo_pago, k)
            if fecha_pago < alta:
                break
            pagos.append((
                s.numero,
                fecha_pago.isoformat(),
                cuotas[s.plan_id],
                f"Cuota mensual plan {s.plan_id.title()}",
                _MEDIOS_DE_PAGO[(s.numero + k) % len(_MEDIOS_DE_PAGO)],
            ))

        for actividad_id, estado in s.inscripciones:
            inscripciones.append((s.numero, actividad_id, estado))

    # Un pago extra que no es cuota, para que el historial sea más realista.
    pagos.append((1005, (hoy - timedelta(days=15)).isoformat(), 15_000,
                  "Inscripción torneo interno de básquet", "transferencia"))

    return {
        "planes": [tuple(p) for p in PLANES],
        "actividades": [tuple(a) for a in ACTIVIDADES],
        "socios": socios,
        "membresias": membresias,
        "pagos": pagos,
        "inscripciones": inscripciones,
    }
