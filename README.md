# Pre-entrega 5 — Asistente de socios: agente ReAct con memoria persistente

Agente de razonamiento cíclico (LangGraph) que responde consultas de los socios de un club
deportivo: **estado de la membresía, deuda, pagos realizados, actividades en las que están
inscriptos y cupos disponibles**. Consulta una base SQLite que simula el sistema de gestión del club.

### ¿Por qué un agente y no un LLM directo?

Un LLM por sí solo no sabe si Laura pagó la cuota de noviembre: esos datos son privados,
cambian todos los días y viven en la base del club. El agente:

1. **decide** qué consultas hacer según la pregunta (sin rutas if/else),
2. **encadena** pasos: primero identifica al socio y con ese número consulta membresía, pagos o inscripciones,
3. **reacciona** a lo que devuelven las herramientas: si el nombre es ambiguo pide el número de socio y, si una fecha viene mal formateada, la corrige y reintenta,
4. **recuerda** la conversación por `thread_id`, así el socio no tiene que identificarse en cada pregunta.

> Los datos son **ficticios** (club, socios, profesores y montos), porque los datos de socios reales
> son privados. Las fechas se generan relativas al día en que se ejecuta, así el escenario siempre es coherente.

## Arquitectura

```mermaid
flowchart LR
    START((START)) --> agente
    agente -- "tools_condition: hay tool_calls" --> tools
    agente -- "tools_condition: sin tool_calls" --> END((END))
    tools --> agente
    agente -. "checkpoint por thread_id" .-> CP[(checkpoints.sqlite)]
    tools -. "SQL async" .-> DB[(club.sqlite)]
```

| Pieza | Archivo | Detalle |
|---|---|---|
| Estado | `agente/graph.py` | `EstadoAgente(MessagesState)`: `messages` (reducer `add_messages`) + `llamadas_herramientas` (reducer `operator.add`) |
| Nodo modelo | `agente/graph.py` | LLM con `llm.bind_tools(HERRAMIENTAS)` y prompt de sistema con las reglas del asistente |
| Nodo herramientas | `agente/graph.py` | `ToolNode(HERRAMIENTAS, handle_tool_errors=True)` |
| Arista condicional | `agente/graph.py` | `tools_condition` |
| Herramientas | `agente/tools.py` | 5 funciones `@tool` asíncronas con docstrings detallados |
| Base de datos | `agente/db.py`, `agente/datos_semilla.py` | SQLite con 6 tablas (socios, planes, membresías, pagos, actividades, inscripciones) vía `aiosqlite` |
| Persistencia | `agente/app.py` | `AsyncSqliteSaver` (versión asíncrona de `SqliteSaver`) en `data/checkpoints.sqlite` |
| Traza ReAct | `agente/runner.py`, `demo.py` | `trazas/traza_demo.json` y `trazas/traza_demo.log` |

### Herramientas

| Herramienta | Para qué |
|---|---|
| `buscar_socio(numero_socio, email, nombre)` | Identifica al socio. Si el nombre es ambiguo devuelve `ambiguo` sin exponer a los otros socios. |
| `consultar_membresia(numero_socio)` | Plan, cuota, estado (activa/vencida/suspendida/baja), vencimiento, días para vencer, deuda. |
| `consultar_pagos(numero_socio, desde, limite)` | Historial de pagos con total. Valida el formato de fecha y devuelve un error explicativo. |
| `consultar_inscripciones(numero_socio)` | Actividades, horarios, profesor/a y estado (confirmada, lista de espera, suspendida). |
| `buscar_actividades(nombre, dia)` | Catálogo con cupos disponibles y planes que incluyen cada actividad. |

## Cómo cumple los criterios

| Criterio | Dónde se ve |
|---|---|
| **Autonomía** | No hay rutas manuales: `tools_condition` decide según las `tool_calls` que genera el LLM. |
| **Ciclo de retorno** | `buscar_socio` devuelve `ambiguo`/`error` → el agente pide número de socio o email (turnos 4–5 de la traza). `consultar_pagos` y `buscar_actividades` devuelven errores con la corrección sugerida → el agente reintenta (`tests/`). Las excepciones vuelven al LLM gracias a `handle_tool_errors=True`. |
| **Resiliencia de estado** | Con el mismo `thread_id` el agente reutiliza el número de socio (turnos 2–3). Con un `thread_id` nuevo no sabe quién es el usuario y pregunta (turno 6). `chat.py` demuestra que la memoria sobrevive al reinicio. |
| **Multi-paso (≥2 llamadas)** | Turno 1: `buscar_socio` → `consultar_membresia` + `consultar_inscripciones`. Las consultas necesitan el `numero_socio` que devuelve la búsqueda. |
| **recursion_limit** | `RECURSION_LIMIT=10` en `.env`, pasado en el `config` de cada invocación; si se supera se captura `GraphRecursionError`. |
| **Estado sucio** | Al LLM solo se le envían los últimos `MAX_MENSAJES_CONTEXTO` mensajes (`trim_messages`, empezando en un mensaje humano para no separar una llamada de su resultado). El historial completo queda en el checkpointer. |
| **Código limpio** | Python 3.12+, type hints, `async`/`await` en grafo, herramientas, base y checkpointer. |
| **Sin API keys** | Las claves van solo en `.env` (ignorado por git). Ver `.env.example`. |

## Cómo levantar el entorno (Windows, Command Prompt)

Requisitos: Python 3.12 o superior y una API key de Gemini (capa gratuita), Anthropic u OpenAI.

```bat
git clone https://github.com/ablasettikuhn/ai-engineering-pre-entrega-5.git
cd ai-engineering-pre-entrega-5

python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt

copy .env.example .env
notepad .env
```

En `.env` completá `GOOGLE_API_KEY`. Para usar Claude: `LLM_PROVIDER=anthropic`, el modelo en
`LLM_MODEL`, `ANTHROPIC_API_KEY=...` y `pip install langchain-anthropic==1.8.0`.
Para OpenAI: `LLM_PROVIDER=openai`, `OPENAI_API_KEY=...` y `pip install langchain-openai`.

En macOS/Linux: `source venv/bin/activate` y `cp .env.example .env`.

## Cómo usarlo

**1. Pruebas sin API key** (modelo simulado: verifican el ciclo multi-paso, la persistencia, el pedido de aclaración, el reintento y el límite de recursión):

```bat
python -m pytest -q
```

**2. Prueba de ejecución con el LLM real** (genera la traza):

```bat
python demo.py
```

| Turno | Sesión (`thread_id`) | Mensaje | Qué demuestra |
|---|---|---|---|
| 1 | socia-laura | "Soy Laura Méndez. ¿Tengo la cuota al día y en qué actividades estoy anotada?" | Multi-paso: identificar → membresía + inscripciones |
| 2 | socia-laura | "¿Y cuándo fue mi último pago y de cuánto?" | Memoria: reutiliza el número de socio |
| 3 | socia-laura | "¿Hay lugar en funcional los miércoles? ¿Mi plan lo incluye?" | Combina catálogo con el plan que ya conoce |
| 4 | socio-martin | "Soy Martín García. ¿Debo alguna cuota?" | Dos socios con ese nombre → pide aclaración |
| 5 | socio-martin | "Mi número de socio es 1003." | Retoma la pregunta pendiente y responde la deuda |
| 6 | sin-contexto | "¿Y cuándo fue mi último pago?" | Thread nuevo: no sabe quién es → pregunta |

**3. Chat interactivo con memoria entre reinicios:**

```bat
python chat.py --thread-id diego --traza
```

Escribí *"Soy Diego Fernández, ¿en qué actividades estoy?"*, salí con `salir`,
volvé a correr el mismo comando y preguntá *"¿sigo en lista de espera de básquet?"*:
el agente sabe quién sos porque el estado está guardado en `data/checkpoints.sqlite`.

Socios de ejemplo: 1001 Laura Méndez (al día), 1002 y 1003 Martín García (homónimos; 1003 con deuda),
1004 Sofía Ruiz (suspendida), 1005 Diego Fernández (lista de espera), 1006 Ana Torres (vence en 4 días),
1007 Carlos Pereyra (plan Senior), 1008 Valentina López (baja).

## Ejemplo de traza (formato del log)

```
[thread=demo-...-socia-laura] Usuario: Hola, soy Laura Méndez. ¿Tengo la cuota al día y en qué actividades estoy anotada?
  → El agente decide usar: buscar_socio(nombre='Laura Méndez')
  → La herramienta buscar_socio devuelve: {"encontrado": true, "socio": {"numero_socio": 1001, ...}}
  → El agente decide usar: consultar_membresia(numero_socio=1001)
  → El agente decide usar: consultar_inscripciones(numero_socio=1001)
  → La herramienta consultar_membresia devuelve: {"estado": "activa", "al_dia": true, ...}
  → La herramienta consultar_inscripciones devuelve: {"inscripciones": [{"actividad": "Natación adultos", ...}]}
  → El agente razona: no necesita más herramientas → responde.
Respuesta: ...
```

La traza completa de una ejecución real está en [`trazas/`](trazas/).

## Estructura

```
├── agente/
│   ├── app.py            # ensambla DB + checkpointer + LLM + grafo
│   ├── config.py         # settings desde .env
│   ├── datos_semilla.py  # datos ficticios del club (fechas relativas a hoy)
│   ├── db.py             # esquema SQLite y consultas async
│   ├── graph.py          # EstadoAgente, nodo agente, ToolNode, tools_condition
│   ├── runner.py         # ejecuta un turno en streaming y arma la traza
│   └── tools.py          # herramientas @tool
├── data/                 # club.sqlite y checkpoints.sqlite (se generan solas)
├── tests/test_agente_offline.py
├── trazas/               # traza_demo.json y traza_demo.log
├── chat.py
├── demo.py
├── requirements.txt
└── .env.example
```

## Decisiones de diseño y límites

- **Privacidad:** el agente solo responde sobre el socio identificado en la conversación. Si un nombre
  coincide con varios socios, no los lista y pide un dato único. Los emails se devuelven enmascarados.
- **Solo lectura:** el agente no inscribe, no da de baja ni cobra; deriva esas gestiones a secretaría.
  Agregar herramientas de escritura sería el paso siguiente, con confirmación humana (*human-in-the-loop*),
  que es justamente lo que habilita el checkpointer.
- **Identificación:** en esta demo el socio se identifica por nombre, número o email. En producción, el
  `thread_id` estaría atado a la sesión del socio autenticado.
