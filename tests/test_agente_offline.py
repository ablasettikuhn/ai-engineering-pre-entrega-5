"""Pruebas SIN API key: un modelo "guionado" emite las tool_calls.

Verifican la arquitectura (ciclo ReAct multi-paso, persistencia por thread_id,
pedido de aclaración, reintento tras error y recursion_limit) y las consultas
a la base. Correr con:  python -m pytest -q
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agente.app import abrir_agente
from agente.config import Settings, cargar_settings
from agente.db import inicializar_db
from agente.runner import Turno, ejecutar_turno
from agente.tools import buscar_actividades, buscar_socio, consultar_membresia, consultar_pagos


class ModeloGuionado(BaseChatModel):
    """Devuelve respuestas predefinidas y guarda lo que recibió en cada llamada."""

    respuestas: list[AIMessage]
    recibido: list[list[BaseMessage]] = []
    repetir_ultima: bool = False

    @property
    def _llm_type(self) -> str:
        return "guionado"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ModeloGuionado":
        return self

    def _generate(self, messages: list[BaseMessage], stop: Any = None,
                  run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.recibido.append(list(messages))
        if self.repetir_ultima and len(self.respuestas) == 1:
            # Copia con ids nuevos: un modelo real nunca repite ids de mensaje.
            n = len(self.recibido)
            base = self.respuestas[0]
            respuesta = AIMessage(content="", id=f"ai-{n}", tool_calls=[
                {**tc, "id": f"{tc['id']}-{n}"} for tc in base.tool_calls
            ])
        else:
            respuesta = self.respuestas.pop(0)
        return ChatResult(generations=[ChatGeneration(message=respuesta)])


def llamadas(*pares: tuple[str, dict[str, Any]]) -> AIMessage:
    """AIMessage con una o más tool_calls (en paralelo)."""
    return AIMessage(content="", tool_calls=[
        {"name": nombre, "args": args, "id": f"{nombre}-{i}"} for i, (nombre, args) in enumerate(pares)
    ])


def _settings(tmp_path: Path) -> Settings:
    return dataclasses.replace(cargar_settings(), checkpoint_db=tmp_path / "checkpoints.sqlite")


def _observaciones(turno: Turno) -> list[dict[str, Any]]:
    return [p["resultado"] for p in turno.pasos if p["tipo"] == "observacion"]


def test_multipaso_y_memoria_persistente(tmp_path: Path) -> None:
    settings = _settings(tmp_path)

    async def escenario() -> None:
        modelo_1 = ModeloGuionado(respuestas=[
            llamadas(("buscar_socio", {"nombre": "Laura Mendez"})),
            llamadas(("consultar_membresia", {"numero_socio": 1001}),
                     ("consultar_inscripciones", {"numero_socio": 1001})),
            AIMessage(content="Laura, estás al día. Estás en Natación adultos y Yoga."),
        ], recibido=[])
        async with abrir_agente(settings, llm=modelo_1) as grafo:
            turno = await ejecutar_turno(grafo, "Soy Laura Méndez, ¿estoy al día?", "laura", 10)

        assert turno.llamadas_en_turno == 3  # >= 2: razonamiento multi-paso
        socio, membresia, inscripciones = _observaciones(turno)
        assert socio["socio"]["numero_socio"] == 1001
        assert membresia["al_dia"] is True and membresia["plan_id"] == "COMPLETO"
        assert {i["actividad"] for i in inscripciones["inscripciones"]} == {"Natación adultos", "Yoga"}

        # Nueva conexión al MISMO archivo SQLite (como reiniciar el programa).
        modelo_2 = ModeloGuionado(respuestas=[
            llamadas(("consultar_pagos", {"numero_socio": 1001, "limite": 1})),
            AIMessage(content="Tu último pago fue de $52.000."),
        ], recibido=[])
        async with abrir_agente(settings, llm=modelo_2) as grafo:
            turno_2 = await ejecutar_turno(grafo, "¿Y mi último pago?", "laura", 10)
            otro_thread = await grafo.aget_state({"configurable": {"thread_id": "otro"}})

        primer_humano = next(m for m in modelo_2.recibido[0] if isinstance(m, HumanMessage))
        assert primer_humano.text == "Soy Laura Méndez, ¿estoy al día?"  # recordó la sesión
        assert _observaciones(turno_2)[0]["pagos"][0]["monto"] == 52_000
        assert turno_2.llamadas_acumuladas_thread == 4  # reducer operator.add persistido
        assert otro_thread.values == {}  # otro thread_id no ve nada

    asyncio.run(escenario())


def test_nombre_ambiguo_pide_aclaracion(tmp_path: Path) -> None:
    async def escenario() -> None:
        modelo = ModeloGuionado(respuestas=[
            llamadas(("buscar_socio", {"nombre": "Martín García"})),
            AIMessage(content="Hay más de un socio con ese nombre, ¿me decís tu número de socio?"),
        ], recibido=[])
        async with abrir_agente(_settings(tmp_path), llm=modelo) as grafo:
            turno = await ejecutar_turno(grafo, "Soy Martín García, ¿debo algo?", "martin", 10)

        resultado = _observaciones(turno)[0]
        assert resultado["ambiguo"] is True and resultado["cantidad_coincidencias"] == 2
        assert "socio" not in resultado  # no expone datos de otros socios

    asyncio.run(escenario())


def test_reintento_tras_error_de_formato(tmp_path: Path) -> None:
    async def escenario() -> None:
        modelo = ModeloGuionado(respuestas=[
            llamadas(("consultar_pagos", {"numero_socio": 1005, "desde": "01/01/2026"})),
            llamadas(("consultar_pagos", {"numero_socio": 1005, "desde": "2000-01-01"})),
            AIMessage(content="Estos son tus pagos."),
        ], recibido=[])
        async with abrir_agente(_settings(tmp_path), llm=modelo) as grafo:
            turno = await ejecutar_turno(grafo, "Pagos desde enero", "diego", 10)

        primero, segundo = _observaciones(turno)
        assert "AAAA-MM-DD" in primero["error"]
        assert segundo["cantidad"] >= 2

    asyncio.run(escenario())


def test_recursion_limit_corta_bucles(tmp_path: Path) -> None:
    async def escenario() -> None:
        modelo = ModeloGuionado(
            respuestas=[llamadas(("buscar_actividades", {"nombre": "yoga"}))],
            recibido=[], repetir_ultima=True,
        )
        async with abrir_agente(_settings(tmp_path), llm=modelo) as grafo:
            turno = await ejecutar_turno(grafo, "bucle", "loop", 6)
        assert turno.error is not None and "recursion_limit" in turno.error

    asyncio.run(escenario())


def test_consultas_a_la_base() -> None:
    async def escenario() -> None:
        await inicializar_db(cargar_settings().club_db)

        martin = await buscar_socio.ainvoke({"numero_socio": 1003})
        assert martin["socio"]["email"] == "m***@example.com"  # email enmascarado

        deuda = await consultar_membresia.ainvoke({"numero_socio": 1003})
        assert deuda["estado"] == "vencida" and deuda["saldo_adeudado"] == 178_000

        assert "error" in await consultar_membresia.ainvoke({"numero_socio": 9999})
        assert "error" in await buscar_socio.ainvoke({"nombre": "Persona Inexistente"})

        funcional = await buscar_actividades.ainvoke({"nombre": "funcional", "dia": "miércoles"})
        assert funcional["actividades"][0]["cupos_disponibles"] == 3

        sin_resultado = await buscar_actividades.ainvoke({"nombre": "pádel"})
        assert "Yoga" in sin_resultado["actividades_existentes"]

        limite_malo = await consultar_pagos.ainvoke({"numero_socio": 1001, "limite": 100})
        assert "error" in limite_malo

    asyncio.run(escenario())
