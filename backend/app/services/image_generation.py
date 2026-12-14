"""Gemini-powered hero image generation for DIZENA design documents."""
from __future__ import annotations
import base64
from io import BytesIO
import logging
from google import genai
from google.genai import types
from PIL import Image, ImageOps
from app.core.config import get_settings

logger = logging.getLogger("dizena.images")

def _image_data_uri(image_bytes: bytes, mime_type: str) -> str:
    """Normalise generated artwork for compact, portable HTML/ZIP exports."""
    with Image.open(BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((1600, 1000), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="JPEG", quality=84, optimize=True, progressive=True)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"

def _extract_image(response) -> tuple[bytes, str]:
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "thought", False):
                continue
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None) if inline else None
            mime = getattr(inline, "mime_type", None) if inline else None
            if data and mime and mime.startswith("image/"):
                return data, mime
    raise RuntimeError("Gemini image model returned no image data")

async def generate_hero_image_data_uri(
    *, project_prompt: str, concept_name: str, layout_description: str,
    typography_direction: str, palette: list[str],
) -> str:
    """Generate one wide hero visual and return it as an embeddable data URI."""
    settings = get_settings()
    if not settings.ai_image_generation_enabled:
        raise RuntimeError("AI image generation is disabled")
    if (settings.ai_provider or "").strip().lower() != "gemini":
        raise RuntimeError("AI image generation currently requires AI_PROVIDER=gemini")
    if not (settings.ai_api_key or "").strip():
        raise RuntimeError("AI_API_KEY is not configured")

    prompt = (
        "Create one premium, production-quality website hero image. "
        "The image must be a visual photograph or illustration, not a website screenshot, "
        "wireframe, UI mockup, collage, or poster. Do not include words, letters, logos, "
        "watermarks, borders, or interface controls. Compose the subject for a wide 16:9 "
        "website hero crop, with clear focal hierarchy and enough negative space for nearby "
        "headline text.\n\n"
        f"Website brief: {project_prompt[:1600]}\n"
        f"Design concept: {concept_name}\n"
        f"Layout direction: {layout_description}\n"
        f"Typography direction: {typography_direction}\n"
        f"Colour palette: {', '.join(palette[:6])}\n"
        "Create artwork that is specific to the website brief, visually coherent with the "
        "palette, and suitable for a polished commercial website."
    )
    client = genai.Client(
        api_key=settings.ai_api_key.strip(),
        http_options=types.HttpOptions(timeout=int(settings.ai_image_timeout_seconds * 1000)),
    )
    async with client.aio as async_client:
        response = await async_client.models.generate_content(
            model=settings.ai_image_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["TEXT", "IMAGE"],
                image_config=types.ImageConfig(
                    aspect_ratio="16:9", image_size=settings.ai_image_size.upper()
                ),
            ),
        )
    image_bytes, mime_type = _extract_image(response)
    return _image_data_uri(image_bytes, mime_type)

async def generate_content_image_data_uri(
    *,
    project_prompt: str,
    concept_name: str,
    section_title: str,
    visual_direction: str,
    palette: list[str],
) -> str:
    """Generate a distinct 4:3 editorial image for one website content section."""
    settings = get_settings()
    if not settings.ai_image_generation_enabled:
        raise RuntimeError("AI image generation is disabled")
    if (settings.ai_provider or "").strip().lower() != "gemini":
        raise RuntimeError("AI image generation currently requires AI_PROVIDER=gemini")
    if not (settings.ai_api_key or "").strip():
        raise RuntimeError("AI_API_KEY is not configured")

    prompt = (
        "Create one premium, production-quality editorial image for a website content card. "
        "This must be a real photograph or refined illustration, not a website screenshot, "
        "wireframe, UI mockup, collage, poster, or infographic. Do not include words, letters, "
        "logos, watermarks, borders, or interface controls. Compose a clear single subject "
        "for a 4:3 landscape crop, with balanced lighting, intentional art direction, and "
        "a sophisticated commercial-website aesthetic. Make this image visually distinct "
        "from other sections while keeping the same brand art direction.\n\n"
        f"Website brief: {project_prompt[:1400]}\n"
        f"Design concept: {concept_name}\n"
        f"Content section: {section_title}\n"
        f"Visual direction: {visual_direction[:700]}\n"
        f"Brand colour palette: {', '.join(palette[:6])}\n"
        "The scene must communicate the section subject without adding unsupported product "
        "claims or text. Use a clean, professional composition."
    )
    client = genai.Client(
        api_key=settings.ai_api_key.strip(),
        http_options=types.HttpOptions(timeout=int(settings.ai_image_timeout_seconds * 1000)),
    )
    async with client.aio as async_client:
        response = await async_client.models.generate_content(
            model=settings.ai_image_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["TEXT", "IMAGE"],
                image_config=types.ImageConfig(
                    aspect_ratio="4:3", image_size=settings.ai_image_size.upper()
                ),
            ),
        )
    image_bytes, mime_type = _extract_image(response)
    return _image_data_uri(image_bytes, mime_type)

