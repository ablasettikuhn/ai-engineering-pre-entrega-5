"""Ensambla base de datos + checkpointer + LLM + grafo en un solo lugar."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph.state import CompiledStateGraph

from agente.config import Settings
from agente.db import inicializar_db
from agente.graph import construir_grafo, crear_llm


@asynccontextmanager
async def abrir_agente(
    settings: Settings, llm: BaseChatModel | None = None
) -> AsyncIterator[CompiledStateGraph]:
    """Abre el agente con persistencia en SQLite.

    AsyncSqliteSaver es la versión asíncrona de SqliteSaver (mismo paquete
    langgraph-checkpoint-sqlite y mismo formato de base). Cada thread_id es una
    conversación independiente que sobrevive aunque cierres el programa.
    """
    await inicializar_db(settings.club_db)
    settings.checkpoint_db.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(settings.checkpoint_db)) as checkpointer:
        yield construir_grafo(
            llm or crear_llm(settings),
            checkpointer,
            max_mensajes_contexto=settings.max_mensajes_contexto,
        )
