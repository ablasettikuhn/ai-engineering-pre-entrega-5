"""Definición del estado y del grafo ReAct (LangGraph)."""

from __future__ import annotations

import operator
from datetime import date
from typing import Annotated, Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage, trim_messages
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from agente.config import Settings
from agente.datos_semilla import NOMBRE_CLUB
from agente.tools import HERRAMIENTAS

PROMPT_SISTEMA = """Sos el asistente virtual de socios del {club}. Respondés \
consultas de socios sobre su membresía, sus pagos, sus inscripciones y las \
actividades del club. Fecha de hoy: {hoy}.

Reglas:
- Antes de consultar datos personales, identificá al socio con buscar_socio. \
Si ya lo identificaste antes en esta conversación, reutilizá su numero_socio \
sin volver a pedirlo ni a buscarlo.
- Nunca inventes datos: estados, montos, fechas, horarios y cupos salen SIEMPRE \
de las herramientas.
- Si buscar_socio devuelve "ambiguo" o "error", no adivines: pedí el número de \
socio o el email.
- Si otra herramienta devuelve "error", leé el mensaje, corregí los argumentos y \
reintentá una vez. Si vuelve a fallar, explicá qué pasó y pedí una aclaración.
- Cuando necesites varias consultas que no dependen entre sí, pedilas juntas \
en la misma respuesta.
- Solo compartís datos del socio identificado en esta conversación. No des \
información de otros socios.
- No podés inscribir, dar de baja ni cobrar: para eso indicá que se hace en \
secretaría.
- Respondé en español, breve y cordial. Montos con separador de miles \
($52.000) y fechas en formato dd/mm/aaaa."""


class EstadoAgente(MessagesState):
    """Estado del grafo.

    Hereda de MessagesState la clave `messages`, cuyo reducer (add_messages)
    AGREGA los mensajes nuevos en vez de reemplazar la lista. Sumamos un
    contador con reducer operator.add: cada nodo devuelve un incremento y
    LangGraph lo acumula (y el checkpointer lo guarda por thread_id).
    """

    llamadas_herramientas: Annotated[int, operator.add]


def crear_llm(settings: Settings) -> BaseChatModel:
    """Crea el chat model según LLM_PROVIDER (google_genai, anthropic u openai)."""
    return init_chat_model(
        settings.llm_model,
        model_provider=settings.llm_provider,
        temperature=settings.temperatura,
    )


def construir_grafo(
    llm: BaseChatModel,
    checkpointer: BaseCheckpointSaver[Any],
    max_mensajes_contexto: int = 20,
) -> CompiledStateGraph:
    """Arma el ciclo ReAct: agente -> (tools_condition) -> tools -> agente ..."""
    llm_con_herramientas = llm.bind_tools(HERRAMIENTAS)

    async def nodo_agente(estado: EstadoAgente) -> dict[str, Any]:
        # Evita el "estado sucio": al LLM solo le mandamos los últimos N
        # mensajes, empezando siempre en un mensaje humano para no cortar un
        # par tool_call / resultado por la mitad. El historial completo queda
        # guardado en el checkpointer.
        recientes = trim_messages(
            estado["messages"],
            strategy="last",
            token_counter=len,
            max_tokens=max_mensajes_contexto,
            start_on="human",
            include_system=False,
        )
        sistema = SystemMessage(
            PROMPT_SISTEMA.format(club=NOMBRE_CLUB, hoy=date.today().strftime("%d/%m/%Y"))
        )
        respuesta: AIMessage = await llm_con_herramientas.ainvoke([sistema, *recientes])
        return {
            "messages": [respuesta],
            "llamadas_herramientas": len(respuesta.tool_calls),
        }

    grafo = StateGraph(EstadoAgente)
    grafo.add_node("agente", nodo_agente)
    # handle_tool_errors=True: si una herramienta lanza una excepción, el error
    # vuelve al LLM como ToolMessage y el agente puede reintentar.
    grafo.add_node("tools", ToolNode(HERRAMIENTAS, handle_tool_errors=True))
    grafo.add_edge(START, "agente")
    # tools_condition: si el último AIMessage tiene tool_calls -> "tools"; si no -> END.
    grafo.add_conditional_edges("agente", tools_condition)
    grafo.add_edge("tools", "agente")
    return grafo.compile(checkpointer=checkpointer)
