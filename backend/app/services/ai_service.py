
import logging
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from google.genai import types, errors

from app.core.ai_client import client
from app.core.config import settings


logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class AIServiceError(Exception):
    """Application-level AI service error."""


def generate_text(
    prompt: str,
    system_instruction: str | None = None,
    temperature: float = 0.3,
) -> str:

    try:
        response = client.models.generate_content(
            model=settings.AI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=temperature,
            ),
        )

        if not response.text:
            raise AIServiceError("Gemini returned an empty response.")

        return response.text

    except errors.APIError as exc:
        logger.error("Gemini API error: HTTP %s", exc.code)
        raise AIServiceError(
            f"Gemini request failed with HTTP {exc.code}"
        ) from exc

    except AIServiceError:
        raise

    except Exception as exc:
        logger.exception("Unexpected AI error")
        raise AIServiceError(
            "Unexpected AI generation error."
        ) from exc


def generate_structured(
    prompt: str,
    response_model: type[T],
    system_instruction: str | None = None,
    temperature: float = 0.2,
) -> T:

    try:
        response = client.models.generate_content(
            model=settings.AI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=response_model,
                temperature=temperature,
            ),
        )

        if not response.text:
            raise AIServiceError("Gemini returned an empty response.")

        return response_model.model_validate_json(response.text)

    except ValidationError as exc:
        logger.warning("Gemini response validation failed")
        raise AIServiceError(
            "Gemini returned invalid structured data."
        ) from exc

    except errors.APIError as exc:
        logger.error("Gemini API error: HTTP %s", exc.code)
        raise AIServiceError(
            f"Gemini request failed with HTTP {exc.code}"
        ) from exc

    except AIServiceError:
        raise

    except Exception as exc:
        logger.exception("Unexpected structured AI error")
        raise AIServiceError(
            "Unexpected structured generation error."
        ) from exc
