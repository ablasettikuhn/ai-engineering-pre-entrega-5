"""Base de datos del club (SQLite, acceso asíncrono con aiosqlite).

Simula el sistema de gestión de socios: las herramientas del agente hacen
consultas SQL reales sobre estas tablas.
"""

from __future__ import annotations

import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

import aiosqlite

from agente import datos_semilla

_ESQUEMA = """
DROP TABLE IF EXISTS inscripciones;
DROP TABLE IF EXISTS pagos;
DROP TABLE IF EXISTS membresias;
DROP TABLE IF EXISTS socios;
DROP TABLE IF EXISTS actividades;
DROP TABLE IF EXISTS planes;

CREATE TABLE planes (
    plan_id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    cuota_mensual INTEGER NOT NULL,
    incluye TEXT NOT NULL
);
CREATE TABLE actividades (
    actividad_id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    dias TEXT NOT NULL,
    horario TEXT NOT NULL,
    profesor TEXT NOT NULL,
    cupo INTEGER NOT NULL,
    inscriptos INTEGER NOT NULL,
    planes_incluidos TEXT NOT NULL
);
CREATE TABLE socios (
    numero_socio INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    apellido TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    fecha_alta TEXT NOT NULL
);
CREATE TABLE membresias (
    numero_socio INTEGER PRIMARY KEY REFERENCES socios(numero_socio),
    plan_id TEXT NOT NULL REFERENCES planes(plan_id),
    estado TEXT NOT NULL,
    vencimiento TEXT NOT NULL,
    cuotas_adeudadas INTEGER NOT NULL
);
CREATE TABLE pagos (
    pago_id INTEGER PRIMARY KEY AUTOINCREMENT,
    numero_socio INTEGER NOT NULL REFERENCES socios(numero_socio),
    fecha TEXT NOT NULL,
    monto INTEGER NOT NULL,
    concepto TEXT NOT NULL,
    medio TEXT NOT NULL
);
CREATE TABLE inscripciones (
    numero_socio INTEGER NOT NULL REFERENCES socios(numero_socio),
    actividad_id TEXT NOT NULL REFERENCES actividades(actividad_id),
    estado TEXT NOT NULL,
    PRIMARY KEY (numero_socio, actividad_id)
);
"""


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes: 'Méndez' y 'mendez' coinciden."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.lower().split())


async def inicializar_db(db_path: Path, hoy: date | None = None) -> None:
    """Recrea las tablas con los datos de ejemplo (idempotente)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    filas = datos_semilla.generar(hoy or date.today())
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(_ESQUEMA)
        await db.executemany("INSERT INTO planes VALUES (?, ?, ?, ?)", filas["planes"])
        await db.executemany("INSERT INTO actividades VALUES (?, ?, ?, ?, ?, ?, ?, ?)", filas["actividades"])
        await db.executemany("INSERT INTO socios VALUES (?, ?, ?, ?, ?)", filas["socios"])
        await db.executemany("INSERT INTO membresias VALUES (?, ?, ?, ?, ?)", filas["membresias"])
        await db.executemany(
            "INSERT INTO pagos (numero_socio, fecha, monto, concepto, medio) VALUES (?, ?, ?, ?, ?)",
            filas["pagos"],
        )
        await db.executemany("INSERT INTO inscripciones VALUES (?, ?, ?)", filas["inscripciones"])
        await db.commit()


async def _consultar(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(sql, params)
        return [dict(fila) for fila in await cursor.fetchall()]


async def socio_por_numero(db_path: Path, numero_socio: int) -> dict[str, Any] | None:
    filas = await _consultar(db_path, "SELECT * FROM socios WHERE numero_socio = ?", (numero_socio,))
    return filas[0] if filas else None


async def socios_por_email(db_path: Path, email: str) -> list[dict[str, Any]]:
    return await _consultar(
        db_path, "SELECT * FROM socios WHERE lower(email) = ?", (email.strip().lower(),)
    )


async def socios_por_nombre(db_path: Path, nombre: str) -> list[dict[str, Any]]:
    """Coincide si todas las palabras buscadas están en 'nombre apellido'."""
    palabras = normalizar(nombre).split()
    todos = await _consultar(db_path, "SELECT * FROM socios")
    return [
        s for s in todos
        if palabras and all(p in normalizar(f"{s['nombre']} {s['apellido']}").split() for p in palabras)
    ]


async def membresia(db_path: Path, numero_socio: int) -> dict[str, Any] | None:
    filas = await _consultar(
        db_path,
        """
        SELECT m.estado, m.vencimiento, m.cuotas_adeudadas,
               m.plan_id, p.nombre AS plan, p.cuota_mensual, p.incluye
        FROM membresias m JOIN planes p ON p.plan_id = m.plan_id
        WHERE m.numero_socio = ?
        """,
        (numero_socio,),
    )
    return filas[0] if filas else None


async def pagos(db_path: Path, numero_socio: int, desde: date | None, limite: int) -> list[dict[str, Any]]:
    return await _consultar(
        db_path,
        """
        SELECT fecha, monto, concepto, medio FROM pagos
        WHERE numero_socio = ? AND fecha >= ?
        ORDER BY fecha DESC LIMIT ?
        """,
        (numero_socio, (desde or date.min).isoformat(), limite),
    )


async def inscripciones(db_path: Path, numero_socio: int) -> list[dict[str, Any]]:
    return await _consultar(
        db_path,
        """
        SELECT a.nombre AS actividad, a.dias, a.horario, a.profesor, i.estado
        FROM inscripciones i JOIN actividades a ON a.actividad_id = i.actividad_id
        WHERE i.numero_socio = ? ORDER BY a.nombre
        """,
        (numero_socio,),
    )


async def actividades(db_path: Path) -> list[dict[str, Any]]:
    return await _consultar(db_path, "SELECT * FROM actividades ORDER BY nombre")
