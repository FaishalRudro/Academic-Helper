from google import genai
from app.core.config import settings

# Global singleton client to reuse the underlying aiohttp connection pool 
# and prevent 'Unclosed client session' memory leaks.
llm_client = genai.Client(api_key=settings.GEMINI_API_KEY)
