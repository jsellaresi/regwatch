import logging

import requests
from langchain_core.tools import tool
from regwatch.platform.config import (
    EURLEX_BASE_URL, TAVILY_API_KEY,
)

logger = logging.getLogger(__name__)


@tool
def get_regulation_amendments(regulation_id: str, since_date: str) -> str:
    """
    Consulta EUR-Lex para obtener enmiendas recientes de una regulación.

    Args:
        regulation_id: Identificador EUR-Lex (ej. "32016R0679" para GDPR)
        since_date: Fecha desde la que buscar enmiendas (formato YYYY-MM-DD)
    """
    url = f"{EURLEX_BASE_URL}/document/{regulation_id}/amendments"
    try:
        response = requests.get(url, params={"since": since_date}, timeout=10)
    except requests.RequestException as exc:
        logger.error("EUR-Lex: amendments request failed for %s: %s", regulation_id, exc)
        return (
            f"[ERROR] No se pudo consultar enmiendas para {regulation_id}: {exc}. "
            "La consulta falló, no dio un resultado negativo — no asumas que no hay enmiendas."
        )
    logger.info("EUR-Lex: GET amendments for %s since %s → status %d", regulation_id, since_date, response.status_code)
    if response.status_code != 200:
        # EUR-Lex answers automated clients with 202 + an AWS WAF challenge (any path); report a failure, never "no amendments".
        logger.error("EUR-Lex: amendments lookup failed for %s: status %d", regulation_id, response.status_code)
        return (
            f"[ERROR] No se pudo consultar enmiendas para {regulation_id}: "
            f"la API de EUR-Lex devolvió status {response.status_code}. "
            "La consulta falló, no dio un resultado negativo — no asumas que no hay enmiendas."
        )
    data = response.json()
    amendments = data.get("amendments", [])
    if not amendments:
        return f"Sin enmiendas recientes para {regulation_id} desde {since_date}"
    return "\n".join([f"- {a['date']}: {a['summary']}" for a in amendments[:5]])


@tool
def web_search_regulation(query: str) -> str:
    """
    Búsqueda web de fallback para información regulatoria no en el corpus local.

    Args:
        query: Consulta en lenguaje natural sobre regulación
    """
    if not TAVILY_API_KEY:
        return "Búsqueda web no disponible: falta configurar TAVILY_API_KEY."
    try:
        response = requests.post(
            "https://api.tavily.com/search",
            json={"api_key": TAVILY_API_KEY, "query": query, "max_results": 3},
            timeout=10,
        )
    except requests.RequestException as exc:
        logger.error("Tavily: search request failed: %s", exc)
        return f"[ERROR] Búsqueda web falló para '{query}': {exc}"
    if response.status_code != 200:
        logger.error("Tavily: search failed for '%s': status %d", query, response.status_code)
        return f"[ERROR] Búsqueda web falló para '{query}': status {response.status_code}"
    results = response.json().get("results", [])
    if not results:
        return f"Sin resultados de búsqueda web para: {query}"
    return "\n".join(
        f"- {r.get('title', 'Sin título')}: {r.get('content', '')[:200]} ({r.get('url', '')})"
        for r in results[:3]
    )


ENRICH_TOOLS = [get_regulation_amendments, web_search_regulation]
