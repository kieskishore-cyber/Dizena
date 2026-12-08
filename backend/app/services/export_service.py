"""HTML and ZIP export from the latest Design Studio document.

Mirrors the frontend buildSite() contract so exported pages match Studio output.
Never includes API keys, session tokens, prompts, or private user data.
"""
from __future__ import annotations

import base64
import html
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.design import DesignDocument

# Frame widths matching frontend FW
FW = {"desktop": 1200, "tablet": 768, "mobile": 390}
FH = {"desktop": 1200, "tablet": 1200, "mobile": 1800}

IMX = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def _css_for_element(k: Dict[str, Any], viewport: str) -> str:
    g = (k.get("g") or {}).get(viewport) or {}
    s = k.get("st") or {}
    if g.get("hid"):
        return "display:none"
    parts = [
        f"left:{g.get('x', 0)}px",
        f"top:{g.get('y', 0)}px",
        f"width:{g.get('w', 100)}px",
        f"height:{g.get('h', 24)}px",
    ]
    if s.get("grad"):
        parts.append(
            f"background:linear-gradient({s.get('ang', 160)}deg,{s.get('bg')},{s.get('bg2')})"
        )
    elif s.get("bg"):
        parts.append(f"background:{s['bg']}")
    if s.get("bw"):
        parts.append(f"border:{s['bw']}px solid {s.get('bc') or '#000'}")
    if s.get("radius") is not None:
        parts.append(f"border-radius:{s['radius']}px")
    if s.get("o") is not None:
        parts.append(f"opacity:{s['o']}")
    if k.get("type") in ("text", "button"):
        if s.get("f"):
            parts.append(f"font-family:{s['f']},system-ui,sans-serif")
        if s.get("w"):
            parts.append(f"font-weight:{s['w']}")
        if s.get("c"):
            parts.append(f"color:{s['c']}")
        if s.get("a"):
            parts.append(f"text-align:{s['a']}")
        if s.get("ls") is not None:
            parts.append(f"letter-spacing:{s['ls']}em" if isinstance(s["ls"], (int, float)) else f"letter-spacing:{s['ls']}")
        if s.get("lh"):
            parts.append(f"line-height:{s['lh']}")
        if s.get("tt"):
            parts.append(f"text-transform:{s['tt']}")
        sz = (k.get("sz") or {}).get(viewport)
        if sz:
            parts.append(f"font-size:{sz}px")
    if k.get("type") == "button":
        parts.append("display:flex")
        parts.append("align-items:center")
        parts.append("justify-content:center")
        parts.append("cursor:pointer")
    return ";".join(parts)


def build_site(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Return { files: [{path, text|b64}], warnings: [] } for multi-file export."""
    d = DesignDocument.model_validate(doc).model_dump()
    warnings: List[str] = []
    imgs: List[Dict[str, str]] = []

    kids: List[Dict[str, Any]] = []
    for g in d.get("groups") or []:
        if g.get("hidden"):
            continue
        for k in g.get("kids") or []:
            if k.get("hidden"):
                continue
            kids.append(k)

    def rules(viewport: str) -> str:
        heights = []
        for k in kids:
            gg = (k.get("g") or {}).get(viewport) or {}
            if not gg.get("hid"):
                heights.append(float(gg.get("y", 0)) + float(gg.get("h", 0)) + 40)
        h = max([FH[viewport]] + heights) if heights else FH[viewport]
        o = f".fr{{width:{FW[viewport]}px;height:{int(h)}px}}"
        for i, k in enumerate(kids):
            o += f".x{i}{{{_css_for_element(k, viewport)}}}"
        return o

    body_parts: List[str] = []
    for i, k in enumerate(kids):
        typ = k.get("type")
        if typ == "button":
            href = k.get("href") or "#"
            if not re.match(r"^(https?:|mailto:|tel:|#)", href, re.I):
                warnings.append(
                    f'The link on “{k.get("text") or ""}” is not supported and was replaced with #.'
                )
                href = "#"
            ext = bool(re.match(r"^https?:", href, re.I))
            body_parts.append(
                f'<a class="x{i}" href="{_esc(href)}"'
                + (' target="_blank" rel="noopener noreferrer"' if ext else "")
                + f'>{_esc(k.get("text") or "")}</a>'
            )
        elif typ == "image":
            src = k.get("src") or ""
            m = re.match(r"^data:(image/(?:jpeg|png|webp|gif));base64,", src)
            if not m:
                if src.startswith("/api/projects/") or src.startswith("assets/"):
                    # Server asset path — reference as-is relative if under assets
                    body_parts.append(
                        f'<div class="x{i}" style="overflow:hidden">'
                        f'<img src="{_esc(src)}" alt="{_esc(k.get("name") or "")}" '
                        f'style="width:100%;height:100%;display:block;object-fit:{(k.get("st") or {}).get("fit") or "cover"}">'
                        f"</div>"
                    )
                else:
                    if src:
                        warnings.append(
                            f'Image “{k.get("name") or ""}” was left out because it is not an embedded image file.'
                        )
                    body_parts.append(f'<div class="x{i}"></div>')
            else:
                ext = IMX.get(m.group(1), "png")
                path = f"assets/images/image-{len(imgs) + 1}.{ext}"
                imgs.append({"path": path, "b64": src[m.end() :]})
                body_parts.append(
                    f'<div class="x{i}" style="overflow:hidden">'
                    f'<img src="{path}" alt="{_esc(k.get("name") or "")}" '
                    f'style="width:100%;height:100%;display:block;object-fit:{(k.get("st") or {}).get("fit") or "cover"}">'
                    f"</div>"
                )
        elif typ == "text":
            body_parts.append(f'<div class="x{i}">{_esc(k.get("text") or "")}</div>')
        else:
            body_parts.append(f'<div class="x{i}"></div>')

    body = "".join(body_parts)
    css = (
        f"*{{box-sizing:border-box}}html{{-webkit-text-size-adjust:100%}}"
        f"body{{margin:0;background:{d['bg']};overflow-x:hidden}}"
        f".fr{{position:relative;margin:0 auto;overflow:hidden;background:{d['bg']}}}"
        f".fr>*{{position:absolute;white-space:pre-wrap;text-decoration:none}}"
        f"{rules('desktop')}"
        f"@media(max-width:1023px){{{rules('tablet')}}}"
        f"@media(max-width:600px){{{rules('mobile')}}}"
    )
    acc = (d.get("pal") or ["#000", "#fff", "#5147FF"])[2] if len(d.get("pal") or []) > 2 else "#5147FF"
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        f'<rect width="32" height="32" rx="8" fill="{d["bg"]}"/>'
        f'<circle cx="16" cy="16" r="7" fill="{acc}"/></svg>'
    )
    icon_b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")

    js = (
        "document.querySelectorAll('a[href^=\"#\"]').forEach(function(a){"
        "a.addEventListener('click',function(e){var id=a.getAttribute('href').slice(1);"
        "var t=id&&document.getElementById(id);if(t){e.preventDefault();t.scrollIntoView({behavior:'smooth'})}})});"
        "function fit(){var fr=document.querySelector('.fr');if(!fr)return;"
        "var w=fr.offsetWidth||1200;var s=Math.min(1,document.documentElement.clientWidth/w);"
        "fr.style.transformOrigin='top center';fr.style.transform='scale('+s+')';}"
        "fit();addEventListener('resize',fit);"
    )

    index = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{_esc(d.get('name') or 'DIZENA site')}</title>"
        "<meta name=\"generator\" content=\"DIZENA\">"
        '<link rel="icon" href="assets/icons/favicon.svg">'
        '<link rel="stylesheet" href="css/style.css">'
        "</head><body>"
        f'<div class="fr">{body}</div>'
        '<script src="js/script.js"></script>'
        "</body></html>"
    )

    single = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{_esc(d.get('name') or 'DIZENA site')}</title>"
        "<meta name=\"generator\" content=\"DIZENA\">"
        f'<link rel="icon" href="data:image/svg+xml;base64,{icon_b64}">'
        f"<style>{css}</style></head><body>"
        f'<div class="fr">{body}</div>'
        f"<script>{js}</script></body></html>"
    )

    files: List[Dict[str, Any]] = [
        {"path": "index.html", "text": index},
        {"path": "css/style.css", "text": css},
        {"path": "js/script.js", "text": js},
        {"path": "assets/icons/favicon.svg", "text": svg},
        {"path": "assets/images/.gitkeep", "text": ""},
        {"path": "assets/fonts/.gitkeep", "text": ""},
    ]
    for im in imgs:
        files.append({"path": im["path"], "b64": im["b64"]})

    return {
        "name": d.get("name") or "DIZENA_Project",
        "files": files,
        "single_html": single,
        "warnings": warnings,
    }


def project_info(project: Any, version: Any, warnings: List[str]) -> Dict[str, Any]:
    """Export metadata — no prompts, keys, or personal data."""
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "generator": "DIZENA",
        "project_name": getattr(project, "name", None) or "Untitled",
        "mode": getattr(project, "mode", None),
        "version_number": getattr(version, "version_number", None),
        "version_label": getattr(version, "label", None),
        "warnings": warnings,
        "note": "This file holds no prompts, API keys, session tokens or personal data.",
    }


def readme(project_name: str, version_label: str, warnings: List[str]) -> str:
    lim = warnings or ["None reported at export time."]
    return f"""# {project_name}

Website exported from DIZENA (version: {version_label}).

## Run it
1. Extract the ZIP.
2. Open `index.html` in any modern browser. No server, build step or internet connection is required.

Optional local server: run `python3 -m http.server` in this folder and open http://localhost:8000.

## Contents
- index.html — the page
- css/style.css — layout, colours, typography and responsive rules
- js/script.js — fits the page to narrow windows and handles in-page links
- assets/images, assets/icons, assets/fonts — packaged assets
- project-info.json — export details (no prompts, keys or personal data)

## Limits
{chr(10).join('- ' + w for w in lim)}
"""


def build_zip_bytes(
    project: Any,
    version: Any,
    design_document: Dict[str, Any],
) -> Tuple[bytes, Dict[str, Any]]:
    site = build_site(design_document)
    info = project_info(project, version, site["warnings"])
    rd = readme(site["name"], getattr(version, "label", "export") or "export", site["warnings"])

    folder = re.sub(r"[^A-Za-z0-9._-]+", "_", site["name"]).strip("_") or "DIZENA_Project"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in site["files"]:
            path = f"{folder}/{f['path']}"
            if f.get("b64"):
                zf.writestr(path, base64.b64decode(f["b64"]))
            else:
                zf.writestr(path, (f.get("text") or "").encode("utf-8"))
        zf.writestr(f"{folder}/README.md", rd.encode("utf-8"))
        zf.writestr(
            f"{folder}/project-info.json",
            json.dumps(info, indent=2).encode("utf-8"),
        )
    return buf.getvalue(), {"folder": folder, "warnings": site["warnings"], "info": info}


def build_html_bytes(design_document: Dict[str, Any]) -> Tuple[bytes, List[str]]:
    site = build_site(design_document)
    return site["single_html"].encode("utf-8"), site["warnings"]
