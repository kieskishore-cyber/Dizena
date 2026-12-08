"""Reference upload, URL inspection, and persistence."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.reference import Reference
from app.utils.html_inspect import inspect_html
from app.utils.image_validate import detect_image_mime, is_probably_html
from app.utils.ssrf import resolve_and_check_host, validate_public_http_url
from app.utils.storage import get_storage

logger = logging.getLogger("dizena.references")


def _utcnow():
    return datetime.now(timezone.utc)


async def list_references(db: AsyncSession, project_id: str) -> List[Reference]:
    result = await db.execute(
        select(Reference)
        .where(Reference.project_id == project_id)
        .order_by(Reference.created_at.desc())
    )
    return list(result.scalars().all())


async def get_reference(
    db: AsyncSession, project_id: str, reference_id: str
) -> Optional[Reference]:
    result = await db.execute(
        select(Reference).where(
            Reference.id == reference_id, Reference.project_id == project_id
        )
    )
    return result.scalar_one_or_none()


async def delete_reference(db: AsyncSession, ref: Reference) -> None:
    if ref.storage_path:
        try:
            get_storage().delete(ref.storage_path)
        except Exception:
            logger.warning("Could not delete asset %s", ref.storage_path)
    await db.delete(ref)
    await db.flush()


async def add_url_reference(
    db: AsyncSession, project_id: str, url: str
) -> Reference:
    settings = get_settings()
    safe_url = validate_public_http_url(url)
    host = urlparse(safe_url).hostname or ""
    resolve_and_check_host(host)

    html_text, final_url = await _fetch_url_html(safe_url, settings)
    inspection = inspect_html(html_text, source_name=final_url)
    inspection["kind"] = "url"
    inspection["final_url"] = final_url
    inspection["requested_url"] = safe_url

    title = inspection.get("title") or final_url
    ref = Reference(
        project_id=project_id,
        ref_type="url",
        name=str(title)[:500],
        original_url=final_url,
        detail=_detail_from_inspection(inspection),
        inspection=inspection,
    )
    db.add(ref)
    await db.flush()
    return ref


async def _fetch_url_html(url: str, settings) -> tuple[str, str]:
    """Fetch HTML with redirect validation and size limits."""
    timeout = settings.url_fetch_timeout_seconds
    max_redirects = settings.url_fetch_max_redirects
    max_bytes = settings.max_html_bytes

    current = url
    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": "DIZENA-ReferenceInspector/1.0"},
    ) as client:
        for _ in range(max_redirects + 1):
            # Re-validate every hop
            current = validate_public_http_url(current)
            host = urlparse(current).hostname or ""
            resolve_and_check_host(host)

            resp = await client.get(current)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location")
                if not loc:
                    raise ValueError("Redirect without Location header")
                # Resolve relative redirects
                current = str(httpx.URL(current).join(loc))
                continue
            if resp.status_code >= 400:
                raise ValueError(f"Upstream returned HTTP {resp.status_code}")

            content_type = (resp.headers.get("content-type") or "").lower()
            data = resp.content
            if len(data) > max_bytes:
                raise ValueError(f"Response exceeds size limit ({max_bytes} bytes)")
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                # Still try if body looks like HTML
                if not is_probably_html(data):
                    raise ValueError(
                        f"URL did not return HTML (content-type: {content_type or 'unknown'})"
                    )
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("utf-8", errors="replace")
            return text, str(resp.url) if hasattr(resp, "url") else current

    raise ValueError("Too many redirects")


async def add_upload_reference(
    db: AsyncSession,
    project_id: str,
    *,
    filename: str,
    content_type: Optional[str],
    data: bytes,
) -> Reference:
    settings = get_settings()
    if not data:
        raise ValueError("Empty upload")
    if len(data) > settings.max_upload_bytes:
        raise ValueError(f"File exceeds size limit ({settings.max_upload_bytes} bytes)")

    name = (filename or "upload").strip() or "upload"
    ctype = (content_type or "").split(";")[0].strip().lower()

    # Branch: HTML vs image
    if (
        ctype in ("text/html", "application/xhtml+xml")
        or name.lower().endswith((".html", ".htm"))
        or is_probably_html(data)
    ):
        if len(data) > settings.max_html_bytes:
            raise ValueError(f"HTML exceeds size limit ({settings.max_html_bytes} bytes)")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        inspection = inspect_html(text, source_name=name)
        storage_path = get_storage().save(
            project_id, data, filename=name if name.endswith((".html", ".htm")) else f"{name}.html"
        )
        ref = Reference(
            project_id=project_id,
            ref_type="html",
            name=name[:500],
            filename=name[:500],
            mime_type="text/html",
            file_size=len(data),
            storage_path=storage_path,
            detail=_detail_from_inspection(inspection),
            inspection=inspection,
        )
        db.add(ref)
        await db.flush()
        return ref

    # Image path
    mime_detected, _ = detect_image_mime(data, name)
    storage_path = get_storage().save(project_id, data, filename=name)
    inspection = {
        "kind": "image",
        "source": name,
        "mime_type": mime_detected,
        "file_size": len(data),
        "width": None,
        "height": None,
        "vision": {
            "status": "pending",
            "note": (
                "Image stored for optional vision analysis. "
                "Call analysis only when a vision-capable model is configured."
            ),
            "observations": [],
            "interpretations": [],
            "recommendations": [],
        },
        "executed": False,
    }
    # Best-effort dimensions without heavy deps
    try:
        w, h = _png_jpeg_size(data, mime_detected)
        inspection["width"] = w
        inspection["height"] = h
    except Exception:
        pass

    ref = Reference(
        project_id=project_id,
        ref_type="image",
        name=name[:500],
        filename=name[:500],
        mime_type=mime_detected,
        file_size=len(data),
        storage_path=storage_path,
        detail=f"Image · {mime_detected} · {len(data)} bytes",
        inspection=inspection,
    )
    db.add(ref)
    await db.flush()
    return ref


def _detail_from_inspection(insp: Dict[str, Any]) -> str:
    parts = []
    if insp.get("title"):
        parts.append(str(insp["title"])[:80])
    hc = len(insp.get("headings") or [])
    if hc:
        parts.append(f"{hc} headings")
    cols = insp.get("colours") or []
    if cols:
        parts.append(f"{len(cols)} colours")
    return " · ".join(parts) if parts else "Inspected reference"


def _png_jpeg_size(data: bytes, mime: str):
    import struct

    if mime == "image/png" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if mime == "image/jpeg":
        # Minimal SOF scan
        i = 2
        while i < len(data) - 8:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return int(w), int(h)
            length = struct.unpack(">H", data[i + 2 : i + 4])[0]
            i += 2 + length
    return None, None


async def analyse_image_with_vision(
    ref: Reference, *, prompt_hint: str = ""
) -> Dict[str, Any]:
    """Optional vision pass. Does not invent findings when provider lacks vision."""
    from app.ai.factory import get_ai_provider, provider_status
    from app.ai.errors import AIConfigError
    from app.ai.base import AIMessage, AIRequest

    if ref.ref_type != "image" or not ref.storage_path:
        raise ValueError("Reference is not a stored image")

    if not provider_status()["configured"]:
        raise AIConfigError(
            "No AI provider configured for vision analysis. "
            "Set AI_PROVIDER / AI_MODEL / AI_API_KEY on the server."
        )

    # Many text-only models cannot accept images — we only send a metadata prompt
    # unless the deployment documents vision support. Honest limitation:
    data = get_storage().read(ref.storage_path)
    provider = get_ai_provider()
    # Text-only safe call: describe constraints from filename/size, not fake pixels
    insp = dict(ref.inspection or {})
    resp = await provider.complete(
        AIRequest(
            messages=[
                AIMessage(
                    role="system",
                    content=(
                        "You assist DIZENA reference inspection. "
                        "You are given image metadata only (not pixels). "
                        "State clearly that pixel-level vision was not performed. "
                        "Return JSON with observations, interpretations, recommendations arrays."
                    ),
                ),
                AIMessage(
                    role="user",
                    content=(
                        f"Filename: {ref.filename}\nMIME: {ref.mime_type}\n"
                        f"Size: {ref.file_size} bytes\n"
                        f"Dimensions: {insp.get('width')}x{insp.get('height')}\n"
                        f"Hint: {prompt_hint}\n"
                        "Do not invent visual details you cannot see."
                    ),
                ),
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
    )
    import json, re

    try:
        payload = json.loads(resp.content)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", resp.content)
        payload = json.loads(m.group(0)) if m else {}

    vision = {
        "status": "metadata_only",
        "note": "Pixel-level vision was not performed; findings are metadata-only.",
        "observations": payload.get("observations") or [],
        "interpretations": payload.get("interpretations") or [],
        "recommendations": payload.get("recommendations") or [],
        "model": resp.model,
        "provider": resp.provider,
    }
    insp["vision"] = vision
    ref.inspection = insp
    return vision
