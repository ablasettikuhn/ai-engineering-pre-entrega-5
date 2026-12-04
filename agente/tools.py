"""Herramientas del agente (el "contrato" con el LLM).

El LLM decide qué herramienta usar leyendo SOLO el nombre, el docstring y los
tipos de cada función. Por eso los docstrings dicen cuándo usarla, qué
devuelve y qué hacer si falla.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from langchain_core.tools import tool

from agente import db
from agente.config import cargar_settings

_DB = cargar_settings().club_db
_ERROR_SOCIO = (
    "No existe el socio número {n}. Identificá primero al socio con buscar_socio "
    "o pedile al usuario que confirme su número de socio."
)


def _enmascarar_email(email: str) -> str:
    usuario, _, dominio = email.partition("@")
    return f"{usuario[0]}***@{dominio}"


def _socio_publico(socio: dict[str, Any]) -> dict[str, Any]:
    return {
        "numero_socio": socio["numero_socio"],
        "nombre": f"{socio['nombre']} {socio['apellido']}",
        "email": _enmascarar_email(socio["email"]),
        "socio_desde": socio["fecha_alta"],
    }


@tool
async def buscar_socio(
    numero_socio: int | None = None,
    email: str | None = None,
    nombre: str | None = None,
) -> dict[str, Any]:
    """Identifica a un socio del club y devuelve su numero_socio.

    Usala SIEMPRE antes de consultar membresía, pagos o inscripciones, salvo que
    el socio ya haya sido identificado antes en esta misma conversación (en ese
    caso reutilizá su numero_socio sin volver a buscarlo).

    Pasá el dato más preciso que te haya dado el usuario, en este orden de
    preferencia: numero_socio, email, nombre (nombre y apellido).

    Args:
        numero_socio: número de socio (por ejemplo 1001).
        email: email registrado del socio.
        nombre: nombre y apellido tal como lo escribió el usuario.

    Returns:
        - Si lo encuentra: {"encontrado": true, "socio": {...numero_socio, nombre...}}.
        - Si hay varios socios con ese nombre: {"ambiguo": true, ...}. NO elijas
          uno: pedile al usuario su número de socio o su email y volvé a buscar.
        - Si no lo encuentra: {"error": ...}. Pedile al usuario que revise el
          dato o que te dé su número de socio.
    """
    if numero_socio is None and not email and not nombre:
        return {"error": "Falta un dato para buscar: número de socio, email o nombre."}

    if numero_socio is not None:
        socio = await db.socio_por_numero(_DB, numero_socio)
        encontrados = [socio] if socio else []
    elif email:
        encontrados = await db.socios_por_email(_DB, email)
    else:
        encontrados = await db.socios_por_nombre(_DB, nombre or "")

    if len(encontrados) == 1:
        return {"encontrado": True, "socio": _socio_publico(encontrados[0])}
    if len(encontrados) > 1:
        # Por privacidad no se listan los otros socios: se pide un dato único.
        return {
            "ambiguo": True,
            "cantidad_coincidencias": len(encontrados),
            "mensaje": "Hay más de un socio con ese nombre. Pedí el número de socio o el email.",
        }
    return {
        "error": "No se encontró ningún socio con ese dato.",
        "sugerencia": "Pedí al usuario que revise la ortografía o que indique su número de socio o email.",
    }


@tool
async def consultar_membresia(numero_socio: int) -> dict[str, Any]:
    """Devuelve el estado de la membresía de un socio: plan, cuota mensual, qué
    incluye el plan, estado (activa, vencida, suspendida o baja), fecha de
    vencimiento, días que faltan para vencer y deuda (cuotas adeudadas y saldo).

    Usala para preguntas como "¿estoy al día?", "¿cuándo vence mi cuota?",
    "¿cuánto debo?" o "¿qué incluye mi plan?".

    Args:
        numero_socio: número de socio obtenido con buscar_socio.
    """
    datos = await db.membresia(_DB, numero_socio)
    if datos is None:
        return {"error": _ERROR_SOCIO.format(n=numero_socio)}
    vencimiento = date.fromisoformat(datos["vencimiento"])
    return {
        "numero_socio": numero_socio,
        **datos,
        "dias_para_vencer": (vencimiento - date.today()).days,
        "saldo_adeudado": datos["cuotas_adeudadas"] * datos["cuota_mensual"],
        "al_dia": datos["estado"] == "activa" and datos["cuotas_adeudadas"] == 0,
    }


@tool
async def consultar_pagos(
    numero_socio: int, desde: str | None = None, limite: int = 6
) -> dict[str, Any]:
    """Devuelve los pagos registrados de un socio, del más reciente al más
    antiguo, con fecha, monto, concepto y medio de pago, y el total sumado.

    Usala para "¿cuándo fue mi último pago?", "¿cuánto pagué este año?",
    "¿qué pagos tengo desde marzo?".

    Args:
        numero_socio: número de socio obtenido con buscar_socio.
        desde: opcional, fecha mínima en formato AAAA-MM-DD (por ejemplo
            "2026-01-01"). Si el usuario dice "este año", usá el 1 de enero
            del año actual.
        limite: cantidad máxima de pagos a devolver (1 a 24). Para "el último
            pago" usá 1.

    Returns:
        {"pagos": [...], "cantidad": n, "total": suma}. Si devuelve "error"
        por formato de fecha, corregí el formato y reintentá.
    """
    if await db.socio_por_numero(_DB, numero_socio) is None:
        return {"error": _ERROR_SOCIO.format(n=numero_socio)}
    try:
        fecha_desde = date.fromisoformat(desde) if desde else None
    except ValueError:
        return {"error": f"Fecha inválida: '{desde}'. Usá el formato AAAA-MM-DD, por ejemplo 2026-03-01."}
    if not 1 <= limite <= 24:
        return {"error": f"limite={limite} fuera de rango: usá un valor entre 1 y 24."}

    registros = await db.pagos(_DB, numero_socio, fecha_desde, limite)
    return {
        "numero_socio": numero_socio,
        "pagos": registros,
        "cantidad": len(registros),
        "total": sum(p["monto"] for p in registros),
    }


@tool
async def consultar_inscripciones(numero_socio: int) -> dict[str, Any]:
    """Devuelve las actividades del club en las que está anotado un socio, con
    días, horario, profesor/a y estado de la inscripción (confirmada, lista de
    espera o suspendida por deuda).

    Usala para "¿a qué actividades estoy anotado?", "¿a qué hora es mi clase?",
    "¿sigo en lista de espera?".

    Args:
        numero_socio: número de socio obtenido con buscar_socio.
    """
    if await db.socio_por_numero(_DB, numero_socio) is None:
        return {"error": _ERROR_SOCIO.format(n=numero_socio)}
    registros = await db.inscripciones(_DB, numero_socio)
    return {"numero_socio": numero_socio, "inscripciones": registros, "cantidad": len(registros)}


@tool
async def buscar_actividades(nombre: str | None = None, dia: str | None = None) -> dict[str, Any]:
    """Busca en el catálogo de actividades del club y devuelve días, horario,
    profesor/a, cupos disponibles y qué planes la incluyen.

    No requiere identificar al socio. Usala para "¿hay lugar en yoga?", "¿qué
    clases hay los martes?", "¿mi plan incluye aquagym?" (en este último caso
    combinala con consultar_membresia para saber el plan del socio).

    Args:
        nombre: opcional, nombre o parte del nombre de la actividad
            (por ejemplo "natación", "funcional").
        dia: opcional, día de la semana en español (por ejemplo "miércoles").

    Returns:
        {"actividades": [...]} con cupos_disponibles por actividad y
        planes_que_la_incluyen (ids de plan, comparables con el plan_id que
        devuelve consultar_membresia). Si no hay
        coincidencias devuelve "error" y la lista de actividades existentes:
        reintentá con uno de esos nombres.
    """
    todas = await db.actividades(_DB)
    filtradas = [
        a for a in todas
        if (not nombre or db.normalizar(nombre) in db.normalizar(a["nombre"]))
        and (not dia or db.normalizar(dia) in db.normalizar(a["dias"]))
    ]
    if not filtradas:
        return {
            "error": "No hay actividades que coincidan con la búsqueda.",
            "actividades_existentes": [a["nombre"] for a in todas],
        }
    return {
        "actividades": [
            {
                "actividad": a["nombre"],
                "dias": a["dias"],
                "horario": a["horario"],
                "profesor": a["profesor"],
                "cupos_disponibles": a["cupo"] - a["inscriptos"],
                "planes_que_la_incluyen": a["planes_incluidos"].split(","),
            }
            for a in filtradas
        ]
    }


HERRAMIENTAS = [
    buscar_socio,
    consultar_membresia,
    consultar_pagos,
    consultar_inscripciones,
    buscar_actividades,
]
