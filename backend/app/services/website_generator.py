"""Studio-compatible design document builder.

Geometry roles mirror frontend GEOM. Content (headlines, sections, palette,
rationale) is supplied by concept generation — not a fixed word-swap template
for the creative direction; layout scaffolding uses the Studio role grid so
the existing renderer can open the document without changes.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.design import DesignDocument

# Frontend GEOM tables (desktop, tablet, mobile) as [x,y,w,h] or None
GEOM: Dict[str, List[Optional[List[float]]]] = {
    "logo": [[48, 26, 220, 30], [32, 22, 220, 30], [20, 18, 200, 30]],
    "hbg": [[0, 80, 1200, 560], [0, 72, 768, 640], [0, 64, 390, 720]],
    "hh": [[48, 160, 620, 200], [32, 130, 704, 150], [20, 110, 350, 130]],
    "hs": [[48, 380, 520, 80], [32, 300, 560, 80], [20, 250, 350, 90]],
    "hb": [[48, 480, 200, 56], [32, 400, 200, 52], [20, 355, 200, 52]],
    "himg": [[720, 140, 432, 400], [32, 460, 704, 220], [20, 430, 350, 300]],
    "fbar": [[0, 1060, 1200, 100], [0, 1080, 768, 90], [0, 1600, 390, 90]],
    "ft": [[48, 1100, 500, 24], [32, 1115, 500, 24], [20, 1635, 350, 24]],
}
for i in range(4):
    GEOM[f"n{i}"] = [
        [600 + i * 130, 28, 110, 24],
        [300 + i * 104, 24, 96, 24],
        None,
    ]
for i in range(3):
    cd = [
        [48 + i * 376, 700, 352, 300],
        [32 + i * 248, 760, 224, 280],
        [20, 820 + i * 260, 350, 240],
    ]
    GEOM[f"c{i}"] = cd
    # Each feature card has its own editorial image, not just a text block.
    GEOM[f"ci{i}"] = [
        [68 + i * 376, 718, 312, 128],
        [44 + i * 248, 770, 200, 104],
        [32, 838 + i * 260, 326, 92],
    ]
    GEOM[f"ct{i}"] = [
        [72 + i * 376, 862, 304, 32],
        [44 + i * 248, 884, 200, 30],
        [32, 940 + i * 260, 326, 28],
    ]
    GEOM[f"cb{i}"] = [
        [72 + i * 376, 902, 304, 76],
        [44 + i * 248, 920, 200, 68],
        [32, 974 + i * 260, 326, 72],
    ]

LAYOUT_META = {
    "editorial": {"ff": "Georgia,serif", "w": 700, "ls": -0.03, "tr": "none"},
    "console": {"ff": "Syne,sans-serif", "w": 800, "ls": -0.02, "tr": "none"},
    "market": {"ff": "Manrope,sans-serif", "w": 700, "ls": -0.02, "tr": "none"},
    "split": {"ff": "Manrope,sans-serif", "w": 700, "ls": -0.02, "tr": "none"},
    "luxe": {"ff": "Georgia,serif", "w": 400, "ls": 0.16, "tr": "uppercase"},
    "pop": {"ff": "Syne,sans-serif", "w": 800, "ls": -0.03, "tr": "none"},
    "clean": {"ff": "Manrope,sans-serif", "w": 700, "ls": -0.02, "tr": "none"},
}


def _uid() -> str:
    return uuid.uuid4().hex[:12]


def _mg(v: Optional[List[float]]) -> Dict[str, Any]:
    if not v:
        return {"x": 0, "y": 0, "w": 100, "h": 24, "hid": 1}
    return {"x": v[0], "y": v[1], "w": v[2], "h": v[3]}


def _geom(role: str) -> Dict[str, Any]:
    slots = GEOM.get(role) or [None, None, None]
    while len(slots) < 3:
        slots.append(None)
    return {
        "desktop": _mg(slots[0]),
        "tablet": _mg(slots[1]),
        "mobile": _mg(slots[2]),
    }


def _mix(a: str, b: str, t: float) -> str:
    """Simple hex mix for backgrounds."""

    def parse(h: str) -> Tuple[int, int, int]:
        h = h.lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    try:
        ar, ag, ab = parse(a)
        br, bg, bb = parse(b)
        r = int(ar + (br - ar) * t)
        g = int(ag + (bg - ag) * t)
        b_ = int(ab + (bb - ab) * t)
        return f"#{r:02X}{g:02X}{b_:02X}"
    except Exception:
        return a


def _ink(bg: str) -> str:
    try:
        h = bg.lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
        return "#08090D" if lum > 0.55 else "#F0EEE8"
    except Exception:
        return "#F0EEE8"


def _col(role: str, pal: List[str]) -> Dict[str, Any]:
    p0, p1 = pal[0], pal[1] if len(pal) > 1 else "#F0EEE8"
    p2 = pal[2] if len(pal) > 2 else p1
    p3 = pal[3] if len(pal) > 3 else p2
    key = re.sub(r"\d", "", role)
    table = {
        "hbg": {"bg": _mix(p0, p2, 0.12), "bg2": p0, "grad": 1, "ang": 160},
        "hb": {"bg": p2, "c": _ink(p2)},
        "himg": {"bg": _mix(p0, p2, 0.25)},
        "c": {"bg": _mix(p0, p3, 0.18), "bc": p2, "bw": 1},
        "fbar": {"bg": _mix(p0, p1, 0.07)},
    }
    return table.get(key, {"c": p1})


def _heading_font(layout_key: str) -> str:
    ff = (LAYOUT_META.get(layout_key) or {}).get("ff") or "Syne,sans-serif"
    if "Georgia" in ff:
        return "Georgia"
    if "Manrope" in ff:
        return "Manrope"
    return "Syne"


def build_design_document(
    concept: Dict[str, Any],
    *,
    prompt: str = "",
    subheading: Optional[str] = None,
) -> DesignDocument:
    """Build a full Studio document from a concept dict."""
    pal = list(concept.get("palette") or concept.get("pal") or ["#08090D", "#F0EEE8", "#5147FF", "#B76BFF"])
    while len(pal) < 4:
        pal.append(pal[-1])
    layout_key = concept.get("layout_key") or concept.get("l") or "clean"
    meta = LAYOUT_META.get(layout_key) or LAYOUT_META["clean"]
    hf = _heading_font(layout_key)
    head = (concept.get("head") or "Your project").strip()
    secs = list(concept.get("secs") or ["Overview", "Details", "Next steps"])
    while len(secs) < 3:
        secs.append(["Overview", "Details", "Next steps"][len(secs)])
    cta = (concept.get("cta") or "Get started").strip()
    pill = 999 if layout_key in ("pop", "market", "clean") else 0

    def cap(w: str) -> str:
        return w[:1].upper() + w[1:] if w else w

    brand_word = next(
        (
            w
            for w in head.split()
            if len(w) > 2 and not re.match(r"^(the|for|and|with|that|build|make|create)$", w, re.I)
        ),
        "Studio",
    )
    brand = cap(brand_word)
    sub = subheading
    if not sub:
        first = (prompt or "").split(",")[0].split(".")[0].split("\n")[0]
        rest = (prompt or "").replace(first, "", 1).lstrip(" ,.\n")[:140]
        sub = rest or "Add a supporting line here."

    base_text = {
        "f": "Manrope",
        "w": 400,
        "c": pal[1],
        "a": "left",
        "ls": 0,
        "lh": 1.3,
        "tt": "none",
    }

    def el(role: str, typ: str, name: str, **o) -> Dict[str, Any]:
        st = {}
        if typ in ("text", "button"):
            st.update(base_text)
        st.update(_col(role, pal))
        st.update(o.pop("st", {}) or {})
        node = {
            "id": _uid(),
            "r": role,
            "type": typ,
            "name": name,
            "text": o.pop("text", ""),
            "href": o.pop("href", ""),
            "src": o.pop("src", ""),
            "sz": o.pop("sz", None),
            "st": st,
            "g": _geom(role),
        }
        node.update(o)
        return node

    def tx(role: str, name: str, text: str, sizes: List[float], st: Optional[Dict] = None):
        return el(
            role,
            "text",
            name,
            text=text,
            sz={"desktop": sizes[0], "tablet": sizes[1], "mobile": sizes[2]},
            st=st or {},
        )

    extra = concept.get("extra") or {}
    section_copy = list(extra.get("section_copy") or [])
    cards: List[Dict[str, Any]] = []
    for i in range(3):
        section_name = secs[i]
        description = (
            str(section_copy[i]).strip()
            if i < len(section_copy) and str(section_copy[i]).strip()
            else f"A focused {section_name.lower()} experience, shaped around the goals in your brief."
        )
        cards.append(
            el(
                f"c{i}", "shape", f"Card {i+1} background",
                st={"radius": 18, "bw": 1, "bc": _mix(pal[1], pal[2], 0.35)},
            )
        )
        cards.append(
            el(
                f"ci{i}", "image", f"Card {i+1} image",
                st={"fit": "cover", "radius": 12},
            )
        )
        cards.append(
            tx(
                f"ct{i}",
                f"Card {i+1} title",
                cap(section_name),
                [24, 20, 20],
                {"f": hf, "w": 700},
            )
        )
        cards.append(
            tx(
                f"cb{i}",
                f"Card {i+1} text",
                description[:360],
                [15, 14, 14],
                {"lh": 1.45},
            )
        )

    nav_kids = [
        tx(f"n{i}", f"Nav {cap(s)}", cap(s), [14, 14, 14], {})
        for i, s in enumerate(secs[:4])
    ]

    doc = {
        "v": 1,
        "name": f"{brand} studio",
        "bg": pal[0],
        "pal": pal[:4],
        "groups": [
            {
                "id": _uid(),
                "name": "Hero",
                "kids": [
                    el("hbg", "shape", "Hero background", st={"radius": 0}),
                    tx(
                        "hh",
                        "Hero heading",
                        head,
                        [64, 48, 34],
                        {
                            "f": hf,
                            "w": meta.get("w") or 800,
                            "ls": float(meta.get("ls") or -0.03),
                            "tt": meta.get("tr") or "none",
                            "lh": 0.95,
                        },
                    ),
                    tx("hs", "Hero subheading", sub, [18, 17, 16], {"o": 0.75, "lh": 1.5}),
                ],
            },
            {
                "id": _uid(),
                "name": "Images",
                "kids": [el("himg", "image", "Hero image", st={"fit": "cover"})],
            },
            {"id": _uid(), "name": "Content", "kids": cards},
            {
                "id": _uid(),
                "name": "Buttons",
                "kids": [
                    el(
                        "hb",
                        "button",
                        "Primary button",
                        text=cta,
                        href="#",
                        sz={"desktop": 16, "tablet": 16, "mobile": 16},
                        st={"w": 800, "a": "center", "radius": pill},
                    )
                ],
            },
            {
                "id": _uid(),
                "name": "Footer",
                "kids": [
                    el("fbar", "shape", "Footer bar"),
                    tx("ft", "Footer text", f"© {brand}", [13, 13, 13], {"o": 0.7}),
                ],
            },
            {
                "id": _uid(),
                "name": "Header",
                "kids": [tx("logo", "Logo", brand, [20, 20, 18], {"f": hf, "w": 800})],
            },
            {"id": _uid(), "name": "Navigation", "kids": nav_kids},
        ],
    }
    return DesignDocument.model_validate(doc)
