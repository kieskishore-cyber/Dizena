"""Comparable-site research — never invents sources."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings
from app.utils.ssrf import validate_public_http_url

logger = logging.getLogger("dizena.research")


class ResearchNotConfigured(Exception):
    def __init__(self, message: str = "Research provider is not configured"):
        super().__init__(message)
        self.message = message


def research_status() -> Dict[str, Any]:
    settings = get_settings()
    provider = (settings.research_provider or "").strip().lower()
    configured = bool(provider and (settings.research_api_key or "").strip())
    return {
        "configured": configured,
        "provider": provider or None,
        # never expose the key
        "has_api_key": bool((settings.research_api_key or "").strip()),
    }


async def search_comparable_sites(
    query: str, *, limit: int = 5
) -> Dict[str, Any]:
    """Return real search hits when a provider is configured.

    Structure separates observations / interpretations / recommendations.
    When not configured, raises ResearchNotConfigured — callers must not invent URLs.
    """
    settings = get_settings()
    status = research_status()
    if not status["configured"]:
        raise ResearchNotConfigured(
            "Research provider is not configured. Set RESEARCH_PROVIDER and "
            "RESEARCH_API_KEY on the server. DIZENA will not invent research sources."
        )

    provider = status["provider"]
    query = (query or "").strip()
    if not query:
        raise ValueError("Research query is empty")
    limit = max(1, min(int(limit), 10))

    if provider in ("serper", "serper.dev"):
        hits = await _serper_search(query, limit, settings)
    elif provider in ("brave", "brave_search"):
        hits = await _brave_search(query, limit, settings)
    else:
        raise ResearchNotConfigured(
            f"Unsupported RESEARCH_PROVIDER: {provider!r}. Supported: serper, brave."
        )

    # Validate every returned URL is public http(s)
    clean_hits = []
    for h in hits:
        try:
            url = validate_public_http_url(h.get("url") or "")
        except ValueError:
            continue
        clean_hits.append(
            {
                "title": (h.get("title") or "")[:300],
                "url": url,
                "snippet": (h.get("snippet") or "")[:500],
            }
        )

    return {
        "query": query,
        "provider": provider,
        "observations": [
            {
                "type": "search_hit",
                "title": h["title"],
                "url": h["url"],
                "snippet": h["snippet"],
            }
            for h in clean_hits
        ],
        "interpretations": [],  # filled by AI layer later if desired
        "recommendations": [],
        "sources": [h["url"] for h in clean_hits],
        "note": "Only provider-returned URLs are listed. No screenshots were generated.",
    }


async def _serper_search(query: str, limit: int, settings) -> List[Dict[str, str]]:
    base = (settings.research_base_url or "https://google.serper.dev").rstrip("/")
    url = f"{base}/search"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            headers={
                "X-API-KEY": settings.research_api_key,
                "Content-Type": "application/json",
            },
            json={"q": query, "num": limit},
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"Research provider error HTTP {resp.status_code}")
    data = resp.json()
    organic = data.get("organic") or []
    out = []
    for item in organic[:limit]:
        out.append(
            {
                "title": item.get("title") or "",
                "url": item.get("link") or "",
                "snippet": item.get("snippet") or "",
            }
        )
    return out


async def _brave_search(query: str, limit: int, settings) -> List[Dict[str, str]]:
    base = (settings.research_base_url or "https://api.search.brave.com").rstrip("/")
    url = f"{base}/res/v1/web/search"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(
            url,
            headers={
                "X-Subscription-Token": settings.research_api_key,
                "Accept": "application/json",
            },
            params={"q": query, "count": limit},
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"Research provider error HTTP {resp.status_code}")
    data = resp.json()
    web = (data.get("web") or {}).get("results") or []
    out = []
    for item in web[:limit]:
        out.append(
            {
                "title": item.get("title") or "",
                "url": item.get("url") or "",
                "snippet": item.get("description") or "",
            }
        )
    return out
