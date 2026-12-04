"""Ejecuta un turno del agente en streaming y registra la traza ReAct."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph

log = logging.getLogger("agente.traza")


def _texto(mensaje: AIMessage | ToolMessage) -> str:
    # .text une los bloques de texto (Gemini y Claude pueden devolver listas de bloques).
    return mensaje.text.strip()


def _formatear_args(args: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v!r}" for k, v in args.items())


@dataclass
class Turno:
    thread_id: str
    usuario: str
    pasos: list[dict[str, Any]] = field(default_factory=list)
    respuesta: str = ""
    llamadas_en_turno: int = 0
    llamadas_acumuladas_thread: int = 0
    error: str | None = None

    def a_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


async def ejecutar_turno(
    grafo: CompiledStateGraph,
    mensaje: str,
    thread_id: str,
    recursion_limit: int,
) -> Turno:
    """Envía un mensaje al agente y devuelve la traza de lo que hizo."""
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit}
    turno = Turno(thread_id=thread_id, usuario=mensaje)
    log.info("[thread=%s] Usuario: %s", thread_id, mensaje)

    try:
        async for evento in grafo.astream(
            {"messages": [("user", mensaje)]}, config, stream_mode="updates"
        ):
            for nodo, actualizacion in evento.items():
                for msg in actualizacion.get("messages", []):
                    _registrar(turno, nodo, msg)
    except GraphRecursionError:
        turno.error = f"Se alcanzó el recursion_limit ({recursion_limit}) y se cortó el ciclo."
        log.warning("[thread=%s] %s", thread_id, turno.error)

    estado = await grafo.aget_state(config)
    turno.llamadas_acumuladas_thread = estado.values.get("llamadas_herramientas", 0)
    return turno


def _registrar(turno: Turno, nodo: str, msg: Any) -> None:
    if isinstance(msg, AIMessage) and msg.tool_calls:
        razonamiento = _texto(msg)
        for llamada in msg.tool_calls:
            turno.llamadas_en_turno += 1
            paso = {
                "nodo": nodo,
                "tipo": "accion",
                "herramienta": llamada["name"],
                "args": llamada["args"],
            }
            if razonamiento:
                paso["razonamiento"] = razonamiento
            turno.pasos.append(paso)
            log.info("  → El agente decide usar: %s(%s)", llamada["name"], _formatear_args(llamada["args"]))
    elif isinstance(msg, ToolMessage):
        try:
            contenido: Any = json.loads(msg.text)
        except json.JSONDecodeError:
            contenido = msg.text
        turno.pasos.append(
            {"nodo": nodo, "tipo": "observacion", "herramienta": msg.name, "resultado": contenido}
        )
        log.info("  → La herramienta %s devuelve: %s", msg.name, json.dumps(contenido, ensure_ascii=False))
    elif isinstance(msg, AIMessage):
        turno.respuesta = _texto(msg)
        turno.pasos.append({"nodo": nodo, "tipo": "respuesta_final", "texto": turno.respuesta})
        log.info("  → El agente razona: no necesita más herramientas → responde.")
        log.info("Respuesta: %s", turno.respuesta)
