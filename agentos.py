
from pathlib import Path
import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge.knowledge import Knowledge
from agno.models.google import Gemini
from agno.knowledge.embedder.google import GeminiEmbedder
from agno.os import AgentOS

from agno.tools.duckduckgo import DuckDuckGoTools
from agno.tools.website import WebsiteTools
from agno.tools.calculator import CalculatorTools

from agno.vectordb.chroma import ChromaDb

# Directorio principal
BASE_DIR = Path(__file__).resolve().parent

# Verificar API Key
if not os.getenv("GOOGLE_API_KEY"):
    raise RuntimeError(
        "No se encontro GOOGLE_API_KEY"
    )

# 1. Historial de conversaciones
db = SqliteDb(
    db_file=str(BASE_DIR / "sesiones.db")
)

# 2. Base de conocimientos
knowledge = Knowledge(
    name="Conocimientos Financieros",
    vector_db=ChromaDb(
        collection="finanzas_metodologia_v1",
        path=str(BASE_DIR / "base_vectorial_finanzas_v1"),
        persistent_client=True,
        embedder=GeminiEmbedder(
            id="gemini-embedding-001"
        ),
    ),
)

# 3. Insertar documentos financieros
KNOWLEDGE_DIR = BASE_DIR / "knowledge"

if not KNOWLEDGE_DIR.exists():
    raise FileNotFoundError(
        "No existe la carpeta knowledge"
    )

# Indexing can consume embedding quota; never run it implicitly at startup.
if os.getenv('FINANZAS_INDEX_KNOWLEDGE') == '1':
    knowledge.insert(path=str(KNOWLEDGE_DIR), skip_if_exists=True)

# 4. Agente financiero
agente = Agent(
    id="finanzas-ai",
    name="Finanzas AI",

model=Gemini(
    id="gemini-3.5-flash-lite",
    retries=3,
    delay_between_retries=2,
    exponential_backoff=True,
),
    tools=[
        DuckDuckGoTools(),
        WebsiteTools(),
        CalculatorTools(),
    ],

    knowledge=knowledge,
    search_knowledge=True,

    db=db,
    add_history_to_context=True,
    num_history_runs=5,
    add_datetime_to_context=True,
    markdown=True,

    instructions=[
        "Eres Finanzas AI, un analista financiero.",
        "Responde siempre en español.",
        "Explica las finanzas de forma clara.",
        "Analiza estados financieros.",
        "Calcula indicadores financieros.",
        "Usa DuckDuckGo para datos actuales.",
        "Lee fuentes mediante WebsiteTools.",
        "Consulta tu base de conocimientos.",
        "Usa CalculatorTools para cálculos.",
        "Prioriza fuentes oficiales.",
        "Verifica fechas, cifras y monedas.",
        "Incluye enlaces de fuentes consultadas.",
        "No inventes resultados ni referencias.",
        "Distingue hechos de estimaciones.",
        "No garantices rendimientos financieros.",
    ],
)

# 5. Servidor AgentOS
agent_os = AgentOS(
    agents=[agente],
    db=db,
)

app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(
        app="agentos:app",
        reload=False,
    )
