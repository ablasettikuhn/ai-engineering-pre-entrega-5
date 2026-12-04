"""Configuración central del agente, leída desde variables de entorno (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ_PROYECTO: Path = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ_PROYECTO / ".env")


def _env_int(nombre: str, por_defecto: int) -> int:
    valor = os.getenv(nombre)
    return int(valor) if valor else por_defecto


@dataclass(frozen=True, slots=True)
class Settings:
    """Parámetros del agente. Ninguna API key vive en el código: solo en .env."""

    llm_provider: str
    llm_model: str
    temperatura: float
    recursion_limit: int
    max_mensajes_contexto: int
    checkpoint_db: Path
    club_db: Path
    carpeta_trazas: Path


def cargar_settings() -> Settings:
    return Settings(
        llm_provider=os.getenv("LLM_PROVIDER", "google_genai"),
        llm_model=os.getenv("LLM_MODEL", "gemini-3.5-flash-lite"),
        temperatura=float(os.getenv("LLM_TEMPERATURE", "0")),
        # Techo de super-pasos del grafo (agente -> tools -> agente ...).
        recursion_limit=_env_int("RECURSION_LIMIT", 10),
        # Cuántos mensajes recientes se mandan al LLM. El historial completo
        # sigue guardado en el checkpointer; esto solo evita el "estado sucio".
        max_mensajes_contexto=_env_int("MAX_MENSAJES_CONTEXTO", 20),
        checkpoint_db=RAIZ_PROYECTO / os.getenv("CHECKPOINT_DB", "data/checkpoints.sqlite"),
        club_db=RAIZ_PROYECTO / os.getenv("CLUB_DB", "data/club.sqlite"),
        carpeta_trazas=RAIZ_PROYECTO / "trazas",
    )
