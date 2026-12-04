"""Chat interactivo con memoria persistente por thread_id.

Uso:
    python chat.py --thread-id diego --traza
Cerrá el programa (escribí "salir") y volvé a abrirlo con el mismo thread_id:
el agente recuerda la conversación porque está guardada en data/checkpoints.sqlite.
En un sistema real, el thread_id sería la sesión del socio que inició sesión.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from agente.app import abrir_agente
from agente.config import cargar_settings
from agente.runner import ejecutar_turno


async def main(thread_id: str, mostrar_traza: bool) -> None:
    settings = cargar_settings()
    if mostrar_traza:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)

    async with abrir_agente(settings) as grafo:
        estado = await grafo.aget_state({"configurable": {"thread_id": thread_id}})
        previos = len(estado.values.get("messages", []))
        print(f"thread_id={thread_id} | mensajes guardados: {previos} | escribí 'salir' para terminar\n")

        while True:
            mensaje = (await asyncio.to_thread(input, "Vos: ")).strip()
            if mensaje.lower() in {"salir", "exit", "quit"}:
                break
            if not mensaje:
                continue
            turno = await ejecutar_turno(grafo, mensaje, thread_id, settings.recursion_limit)
            print(f"Agente: {turno.error or turno.respuesta}")
            print(f"        (herramientas en este turno: {turno.llamadas_en_turno})\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chat con el asistente de socios")
    parser.add_argument("--thread-id", default="sesion-local", help="identificador de la sesión")
    parser.add_argument("--traza", action="store_true", help="muestra cada paso ReAct")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(args.thread_id, args.traza))
