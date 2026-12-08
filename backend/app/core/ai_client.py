
from google import genai
from app.core.config import settings


if not settings.AI_API_KEY:
    raise ValueError("AI_API_KEY is missing from .env")


client = genai.Client(
    api_key=settings.AI_API_KEY
)
