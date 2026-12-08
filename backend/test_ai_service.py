
from app.services.ai_service import (
    generate_text,
    generate_structured,
    AIServiceError,
)

from app.schemas.ai import AIConnectionCheck


def main():
    print("\n1. Testing text generation...")

    result = generate_text(
        "Reply with exactly: DIZENA AI service is ready."
    )

    print(result)

    print("\n2. Testing structured JSON generation...")

    try:
        data = generate_structured(
            prompt=(
                "Return a successful connection check. "
                "Set status to connected and message to "
                "Gemini integration is working."
            ),
            response_model=AIConnectionCheck,
        )

        print(data.model_dump_json(indent=2))

    except AIServiceError as exc:
        print("AI service error:", exc)
        raise


if __name__ == "__main__":
    main()
