"""Gemini image-generation helpers (no live API calls)."""
from __future__ import annotations
from io import BytesIO
from types import SimpleNamespace
from PIL import Image
from app.core.config import Settings
from app.services import image_generation as images

def _png_bytes() -> bytes:
    stream = BytesIO()
    Image.new("RGB", (64, 36), color=(180, 100, 60)).save(stream, format="PNG")
    return stream.getvalue()

def test_image_data_uri_is_compressed_jpeg():
    value = images._image_data_uri(_png_bytes(), "image/png")
    assert value.startswith("data:image/jpeg;base64,")
    assert len(value) < 20_000

def test_extract_image_skips_thought_parts():
    raw = _png_bytes()
    response = SimpleNamespace(candidates=[
        SimpleNamespace(content=SimpleNamespace(parts=[
            SimpleNamespace(thought=True, inline_data=SimpleNamespace(data=b"thought", mime_type="image/png")),
            SimpleNamespace(thought=False, inline_data=SimpleNamespace(data=raw, mime_type="image/png")),
        ]))
    ])
    data, mime = images._extract_image(response)
    assert data == raw
    assert mime == "image/png"

def test_image_model_defaults_are_separate_from_text_model():
    settings = Settings(ai_model="gemini-3.5-flash-lite")
    assert settings.ai_model == "gemini-3.5-flash-lite"
    assert settings.ai_image_model == "gemini-3.1-flash-image"
    assert settings.ai_image_generation_enabled is True
