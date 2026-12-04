"""Prueba de ejecución guionada: genera la traza ReAct en trazas/ (.json y .log).

Uso:
    python demo.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import datetime

from agente.app import abrir_agente
from agente.config import cargar_settings
from agente.runner import Turno, ejecutar_turno

# (sesión, mensaje). Cada sesión es un thread_id distinto.
GUION: list[tuple[str, str]] = [
    # Sesión A: multi-paso (buscar_socio -> membresía + inscripciones) y memoria.
    ("socia-laura", "Hola, soy Laura Méndez. ¿Tengo la cuota al día y en qué actividades estoy anotada?"),
    ("socia-laura", "¿Y cuándo fue mi último pago y de cuánto?"),
    ("socia-laura", "¿Hay lugar en funcional los miércoles? ¿Mi plan lo incluye?"),
    # Sesión B: thread nuevo, nombre ambiguo -> el agente pide aclaración.
    ("socio-martin", "Hola, soy Martín García. ¿Debo alguna cuota?"),
    ("socio-martin", "Mi número de socio es 1003."),
    # Sesión C: thread nuevo, pregunta sin contexto -> no conoce a Laura.
    ("sin-contexto", "¿Y cuándo fue mi último pago?"),
]


def configurar_logging(ruta_log: str) -> None:
    formato = logging.Formatter("%(asctime)s | %(message)s", datefmt="%H:%M:%S")
    raiz = logging.getLogger("agente")
    raiz.setLevel(logging.INFO)
    raiz.handlers.clear()
    for handler in (logging.FileHandler(ruta_log, mode="w", encoding="utf-8"),
                    logging.StreamHandler(sys.stdout)):
        handler.setFormatter(formato)
        raiz.addHandler(handler)


async def main() -> None:
    settings = cargar_settings()
    settings.carpeta_trazas.mkdir(exist_ok=True)
    configurar_logging(str(settings.carpeta_trazas / "traza_demo.log"))

    # Prefijo con fecha y hora: cada corrida del demo usa threads nuevos.
    prefijo = datetime.now().strftime("demo-%Y%m%d-%H%M%S")
    turnos: list[Turno] = []

    async with abrir_agente(settings) as grafo:
        for sesion, mensaje in GUION:
            turnos.append(
                await ejecutar_turno(grafo, mensaje, f"{prefijo}-{sesion}", settings.recursion_limit)
            )

    traza = {
        "generado": datetime.now().isoformat(timespec="seconds"),
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "recursion_limit": settings.recursion_limit,
        "turnos": [t.a_dict() for t in turnos],
    }
    ruta_json = settings.carpeta_trazas / "traza_demo.json"
    ruta_json.write_text(json.dumps(traza, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTraza guardada en {ruta_json} y {ruta_json.with_suffix('.log')}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # tildes y flechas en la consola de Windows
    asyncio.run(main())
