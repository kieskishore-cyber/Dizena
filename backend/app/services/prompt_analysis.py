"""Prompt analysis: confirmed / unclear / missing with evidence quotes.

Output facet shape matches the DIZENA frontend:
  { k, l, st: Confirmed|Unclear|Missing, ev, q, o[] }
Evidence for Confirmed must be an exact substring of the user prompt.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.ai.base import AIMessage, AIRequest
from app.ai.errors import AIConfigError, AIError
from app.ai.factory import get_ai_provider, provider_status

logger = logging.getLogger("dizena.analysis")

# Canonical facets aligned with frontend FACETS[]
FACET_DEFS: List[Dict[str, Any]] = [
    {
        "k": "purpose",
        "l": "Purpose",
        "q": "What are you making?",
        "o": ["Website", "Mobile app", "Dashboard", "Online store", "Portfolio"],
        "description": "Project purpose / type of product",
    },
    {
        "k": "audience",
        "l": "Audience",
        "q": "Who is it for?",
        "o": ["Consumers", "Businesses", "Students", "Creatives", "Developers"],
        "description": "Target audience or users",
    },
    {
        "k": "goal",
        "l": "Goal",
        "q": "What should a visitor do?",
        "o": ["Buy", "Sign up", "Contact us", "Learn", "Explore work"],
        "description": "Main objective / desired visitor action",
    },
    {
        "k": "style",
        "l": "Visual style",
        "q": "Which direction fits best?",
        "o": ["Minimal", "Bold editorial", "Playful", "Futuristic", "Luxury"],
        "description": "Visual style preferences",
    },
    {
        "k": "colour",
        "l": "Colour",
        "q": "Which colours should lead?",
        "o": ["Black and white", "Blue and violet", "Warm coral", "Earth tones", "Surprise me"],
        "description": "Colour preferences or palette",
    },
    {
        "k": "typography",
        "l": "Typography",
        "q": "What typography feels right?",
        "o": ["Clean sans-serif", "Editorial serif", "Monospace technical", "Display + body mix", "No preference"],
        "description": "Typography preferences",
    },
    {
        "k": "scope",
        "l": "Pages and sections",
        "q": "What should it include?",
        "o": ["One landing page", "Landing + pricing", "Full multi-page site", "App screens", "Dashboard only"],
        "description": "Required pages, screens, or sections",
    },
    {
        "k": "features",
        "l": "Features",
        "q": "Which features are essential?",
        "o": ["Forms / contact", "Auth / login", "Gallery", "Payments", "Search", "Dashboard charts"],
        "description": "Required features and components",
    },
    {
        "k": "tech",
        "l": "Technology",
        "q": "What should it be built with?",
        "o": ["React + TypeScript", "Plain HTML/CSS/JS", "Figma design only", "No preference"],
        "description": "Technical requirements or stack",
    },
    {
        "k": "constraints",
        "l": "Constraints",
        "q": "Any hard constraints?",
        "o": ["Accessibility AA", "Mobile first", "No animations", "Brand kit required", "None stated"],
        "description": "Constraints and non-negotiables",
    },
]


ANALYSIS_SYSTEM = """You are the DIZENA prompt analyst.
Analyse the user's website/app design prompt.

Return STRICT JSON only:
{
  "facets": [
    {
      "k": "<facet key>",
      "st": "Confirmed" | "Unclear" | "Missing",
      "ev": "<exact quote from the user prompt if Confirmed, else empty or vague word>",
      "note": "<optional short note>"
    }
  ],
  "conflicts": ["short description of contradictory requirements"],
  "assumptions": ["assumptions you would have to make if proceeding"]
}

Rules:
1. Only use these facet keys: purpose, audience, goal, style, colour, typography, scope, features, tech, constraints.
2. Confirmed: the prompt explicitly states the requirement. "ev" MUST be an exact contiguous substring copied from the user prompt. Never invent or paraphrase evidence.
3. Unclear: the prompt mentions the topic vaguely (e.g. "modern", "nice", "people"). Put the vague word in "ev".
4. Missing: the prompt does not address this facet. "ev" must be "".
5. Never fabricate evidence. If you cannot find an exact quote, use Unclear or Missing.
6. conflicts: only list real contradictions present in the prompt text itself.
"""


def _normalize_status(st: str) -> str:
    s = (st or "").strip().lower()
    if s.startswith("confirm"):
        return "Confirmed"
    if s.startswith("unclear") or s.startswith("vague"):
        return "Unclear"
    return "Missing"


def _evidence_is_quote(prompt: str, evidence: str) -> bool:
    if not evidence:
        return False
    # Exact contiguous substring (case-sensitive first, then case-insensitive)
    if evidence in prompt:
        return True
    return evidence.lower() in prompt.lower()


def _find_quote_ci(prompt: str, evidence: str) -> str:
    """Return the actual prompt substring matching evidence (preserve original casing)."""
    if evidence in prompt:
        return evidence
    idx = prompt.lower().find(evidence.lower())
    if idx >= 0:
        return prompt[idx : idx + len(evidence)]
    return ""


def validate_and_merge_facets(
    prompt: str,
    ai_facets: List[Dict[str, Any]],
    *,
    include_refs: bool = False,
    ref_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Merge AI output with canonical defs; strip fabricated evidence."""
    by_k = {f.get("k"): f for f in ai_facets if isinstance(f, dict) and f.get("k")}
    result: List[Dict[str, Any]] = []

    for defn in FACET_DEFS:
        k = defn["k"]
        raw = by_k.get(k) or {}
        st = _normalize_status(str(raw.get("st") or "Missing"))
        ev = str(raw.get("ev") or "").strip()

        if st == "Confirmed":
            if not _evidence_is_quote(prompt, ev):
                # Fabricated or paraphrased — demote
                logger.info("Demoting facet %s: evidence not in prompt: %r", k, ev)
                st = "Unclear" if ev else "Missing"
                if not _evidence_is_quote(prompt, ev):
                    ev = ""
            else:
                ev = _find_quote_ci(prompt, ev)
        elif st == "Unclear":
            # Keep short vague token if present in prompt; else clear
            if ev and not _evidence_is_quote(prompt, ev):
                # allow single-token vague labels only if substring
                ev = ""
            elif ev:
                ev = _find_quote_ci(prompt, ev)
        else:
            st = "Missing"
            ev = ""

        result.append(
            {
                "k": k,
                "l": defn["l"],
                "st": st,
                "ev": ev,
                "q": defn["q"],
                "o": list(defn["o"]),
            }
        )

    if include_refs:
        names = ref_names or []
        if names:
            result.append(
                {
                    "k": "refs",
                    "l": "Design reference",
                    "st": "Confirmed",
                    "ev": ", ".join(names)[:500],
                    "q": "Which sample should guide the design?",
                    "o": names[:4],
                }
            )
            result.append(
                {
                    "k": "refsuse",
                    "l": "What to take from it",
                    "st": "Unclear",
                    "ev": "",
                    "q": "What should we take from your reference?",
                    "o": ["Layout", "Colour palette", "Typography", "Overall mood"],
                }
            )
        else:
            result.append(
                {
                    "k": "refs",
                    "l": "Design reference",
                    "st": "Missing",
                    "ev": "",
                    "q": "Which sample should guide the design?",
                    "o": ["Upload a sample", "Paste a URL", "Skip for now"],
                }
            )

    return result


def detect_conflicts(prompt: str, facets: List[Dict[str, Any]]) -> List[str]:
    """Rule-based conflict detection on the original prompt (always available)."""
    pairs = [
        (r"minimal|simple|clean", r"bold|maximal|busy|colou?rful|ornate", "minimal versus bold or colourful"),
        (r"\bdark\b", r"\blight\b|bright\b", "dark versus light"),
        (r"simple", r"complex|advanced|rich|feature[- ]rich", "simple versus complex"),
        (r"one\s+page|single\s+page|landing\s+only", r"multi[- ]page|many\s+pages|full\s+site", "single page versus multi-page scope"),
        (r"no\s+animation|static", r"motion|animation|parallax|3d", "static versus motion-heavy"),
    ]
    found: List[str] = []
    for a, b, label in pairs:
        if re.search(a, prompt, re.I) and re.search(b, prompt, re.I):
            found.append(label)
    return found


def questions_from_facets(facets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Clarification questions for Unclear/Missing facets (frontend S.qs shape)."""
    qs = []
    priority = {
        "purpose": 0,
        "audience": 1,
        "goal": 2,
        "scope": 3,
        "style": 4,
        "colour": 5,
        "features": 6,
        "typography": 7,
        "tech": 8,
        "constraints": 9,
        "refs": 10,
        "refsuse": 11,
    }
    for f in facets:
        if f.get("st") == "Confirmed":
            continue
        qs.append(
            {
                "k": f["k"],
                "l": f["l"],
                "q": f["q"],
                "o": f.get("o") or [],
                "st": f.get("st"),
                "optional": f["k"] in ("typography", "tech", "constraints", "refs", "refsuse"),
            }
        )
    qs.sort(key=lambda x: priority.get(x["k"], 99))
    return qs


async def analyse_prompt(
    prompt: str,
    *,
    mode: int = 0,
    ref_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Run AI analysis (or raise). Never returns fabricated Confirmed evidence."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("Prompt is empty")

    if not provider_status()["configured"]:
        raise AIConfigError(
            "No AI provider is configured. Set AI_PROVIDER, AI_MODEL, and AI_API_KEY "
            "(for openai) on the server before running analysis."
        )

    provider = get_ai_provider()
    resp = await provider.complete(
        AIRequest(
            messages=[
                AIMessage(role="system", content=ANALYSIS_SYSTEM),
                AIMessage(role="user", content=prompt),
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
    )

    try:
        data = json.loads(resp.content)
    except json.JSONDecodeError:
        # Try to extract JSON object
        m = re.search(r"\{[\s\S]*\}", resp.content)
        if not m:
            raise AIError("AI analysis response was not valid JSON", code="ai_parse")
        data = json.loads(m.group(0))

    ai_facets = data.get("facets") or []
    include_refs = mode in (1, 3)
    facets = validate_and_merge_facets(
        prompt, ai_facets, include_refs=include_refs, ref_names=ref_names
    )

    conflicts = list(data.get("conflicts") or [])
    # Always merge rule-based conflicts
    for c in detect_conflicts(prompt, facets):
        if c not in conflicts:
            conflicts.append(c)

    assumptions = [str(a) for a in (data.get("assumptions") or []) if a]
    questions = questions_from_facets(facets)

    return {
        "facets": facets,
        "questions": questions,
        "conflicts": conflicts,
        "assumptions": assumptions,
        "usage": resp.usage.model_dump() if resp.usage else None,
        "model": resp.model,
        "provider": resp.provider,
    }


def build_professional_brief(
    *,
    prompt: str,
    facets: List[Dict[str, Any]],
    answers: Dict[str, str],
    conflicts: List[str],
    assumptions: List[str],
    questions: List[Dict[str, Any]],
    project_name: str = "Untitled project",
    direction: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build brief object consumed by frontend briefText / P.brief structure."""
    direction = direction or {}
    confirmed = []
    unclear = []
    missing = []

    for f in facets:
        if f["k"].startswith("refs"):
            continue
        st = f.get("st")
        if st == "Confirmed":
            confirmed.append({"l": f["l"], "v": f.get("ev") or "", "src": "your prompt"})
        elif st == "Unclear":
            unclear.append({"l": f["l"], "v": f.get("ev") or "vague"})
        else:
            missing.append(f"{f['l']}: not stated in the prompt")

    for q in questions:
        k = q.get("k")
        if k and answers.get(k):
            confirmed.append(
                {"l": q.get("l") or k, "v": answers[k], "src": "your clarification answer"}
            )

    # Dependency checklist (honest when not in text)
    txt = prompt + " " + " ".join(answers.values())
    deps = []
    for label, pattern in [
        ("Logo or brand assets", r"logo|brand"),
        ("Written content or copy", r"\b(copy|content|text|wording)\b"),
        ("Images or photography", r"image|photo|picture|illustration"),
        ("Domain and hosting", r"domain|hosting|deploy"),
    ]:
        if not re.search(pattern, txt, re.I):
            deps.append(label)

    pages: List[str] = []
    if direction.get("secs"):
        pages = [s for s in direction["secs"] if s != "Overview"]
    else:
        scope = next((f for f in facets if f["k"] == "scope"), None)
        if scope and scope.get("st") == "Confirmed" and scope.get("ev"):
            pages = [scope["ev"]]
        if answers.get("scope"):
            pages = [answers["scope"]]

    comps = list(
        {
            x.lower()
            for x in re.findall(
                r"\b(form|gallery|carousel|search|login|sign ?up|checkout|cart|booking|payment|map|blog|dashboard)\b",
                txt,
                flags=re.I,
            )
        }
    )

    tech_facet = next((f for f in facets if f["k"] == "tech"), None)
    tech = None
    if tech_facet and tech_facet.get("st") == "Confirmed":
        tech = tech_facet.get("ev")
    tech = answers.get("tech") or tech

    purpose = next((c["v"] for c in confirmed if c["l"] == "Purpose"), None) or "Not stated"
    audience = next((c["v"] for c in confirmed if c["l"] == "Audience"), None) or "Not stated"
    objective = next((c["v"] for c in confirmed if c["l"] == "Goal"), None) or "Not stated"

    to_confirm = [
        f"{q.get('l')}: {q.get('q')}"
        for q in questions
        if q.get("k") and not answers.get(q["k"]) and not q.get("optional")
    ]

    brief = {
        "purpose": purpose,
        "audience": audience,
        "objective": objective,
        "confirmed": confirmed,
        "unclear": unclear,
        "missing": missing,
        "deps": deps,
        "conflicts": conflicts,
        "pages": pages,
        "comps": comps,
        "tech": tech,
        "qs": questions,
        "constraints": [
            f.get("ev")
            for f in facets
            if f.get("k") == "constraints" and f.get("st") == "Confirmed" and f.get("ev")
        ],
        "assumptions": assumptions,
        "toConfirm": to_confirm,
        "project_name": project_name,
        "original_prompt": prompt,
    }
    return brief


def brief_to_text(brief: Dict[str, Any], *, direction: Optional[Dict[str, Any]] = None, answers: Optional[Dict[str, str]] = None) -> str:
    """Plain-text brief matching frontend briefText() section order."""
    direction = direction or {}
    answers = answers or {}
    name = brief.get("project_name") or "Untitled project"
    lines = [
        f"PROJECT BRIEF · {name}",
        "",
        "1. Project overview",
        f"Purpose: {brief.get('purpose') or 'Not stated'}",
        f"Audience: {brief.get('audience') or 'Not stated'}",
        f"Main objective: {brief.get('objective') or 'Not stated'}",
        f"Original prompt: {brief.get('original_prompt') or ''}",
        "",
        "2. Confirmed requirements",
    ]
    confirmed = brief.get("confirmed") or []
    if confirmed:
        for c in confirmed:
            lines.append(f"- {c.get('l')}: {c.get('v')} (from {c.get('src')})")
    else:
        lines.append("- None")

    lines += ["", "3. Unclear requirements"]
    unclear = brief.get("unclear") or []
    conflicts = brief.get("conflicts") or []
    if unclear or conflicts:
        for u in unclear:
            lines.append(f"- {u.get('l')}: {u.get('v') or 'vague'}")
        for c in conflicts:
            lines.append(f"- Possible conflict: {c}")
    else:
        lines.append("- None")

    lines += ["", "4. Missing information"]
    for m in (brief.get("missing") or []) + (brief.get("deps") or []):
        lines.append(f"- {m}")

    lines += [
        "",
        "5. Deliverables checklist",
        f"- Pages: {', '.join(brief.get('pages') or []) or 'not named'}",
        f"- Components and functions mentioned: {', '.join(brief.get('comps') or []) or 'none'}",
        "- Website design with desktop, tablet and mobile layouts (generated)",
        "- Editable design document (generated)",
        "",
        "6. Design and technical direction",
        f"- Direction: {direction.get('name') or 'Not selected'} · {direction.get('lay') or ''} · {direction.get('type') or ''}".strip(
            " ·"
        ),
        f"- Palette: {' '.join(direction.get('pal') or []) or 'Not selected'}",
        f"- Technology: {brief.get('tech') or 'Not specified'}",
        "",
        "7. Clarification questions",
    ]
    for q in brief.get("qs") or []:
        k = q.get("k")
        answered = bool(answers.get(k)) if k else False
        tag = "Answered" if answered else "Unanswered"
        line = f"- [{tag}] {q.get('q')}"
        if answered:
            line += f" → {answers[k]}"
        lines.append(line)

    lines += ["", "8. Constraints and assumptions"]
    for c in brief.get("constraints") or []:
        lines.append(f"- Constraint (confirmed): {c}")
    for a in brief.get("assumptions") or []:
        lines.append(f"- Assumption: {a}")
    for t in brief.get("toConfirm") or []:
        lines.append(f"- To confirm: {t}")

    return "\n".join(lines)
