from google import genai
from google.genai import types
from app.core.config import settings
from app.formatters.chunk_formatter import ChunkFormatter
import logging

logger = logging.getLogger("app.verifier")

class Verifier:
    """
    A dedicated verification service to check if the retrieved context 
    can actually answer the query BEFORE sending it to the heavy generation prompt.
    Mixes algorithmic checks with a lightweight LLM check.
    """
    def __init__(self):
        from app.core.llm_client import llm_client
        self.client = llm_client
        self.model_name = settings.GENERATION_MODEL
        self.formatter = ChunkFormatter()

    async def verify(self, query_bn: str, query_en: str, chunks: list[dict]) -> bool:
        if not chunks:
            return False

        max_score = max((c.get("score", 0.0) for c in chunks), default=0.0)

        # Fast reject — completely off-topic
        if max_score < 0.40:
            logger.info(f"Verifier: Rejecting — max score too low ({max_score:.4f})")
            return False

        # Fast accept — clearly on-topic
        if max_score >= 0.70:
            logger.info(f"Verifier: Fast accepting ({max_score:.4f})")
            return True

        # Borderline: AI check — pass only if context has specific enough info
        logger.info(f"Verifier: Borderline ({max_score:.4f}), running AI check...")
        context = self.formatter.format_for_prompt(chunks)
        prompt = (
            "You are a strict relevance filter for an educational RAG system.\n"
            "Read the student query and the retrieved textbook passages.\n\n"
            "Answer YES only if the context contains SPECIFIC information that can directly answer the query — "
            "meaning it has the actual definition, explanation, historical fact, or formula "
            "that the student is asking about.\n\n"
            "Answer NO if:\n"
            "- The context only mentions the topic in passing without specific details\n"
            "- The context is about a related but different subject\n"
            "- The context lacks the specific facts, numbers, or concepts needed to answer\n"
            "- The context contains only general principles without the specific answer\n"
            "- The query names a SPECIFIC person, character, place, or thing (a proper noun — e.g. "
            "'Munira', 'রহিম', a story/chapter title) and that exact name/entity does not appear "
            "anywhere in the context. A generic formula or example about the same general topic "
            "(e.g. a percentage-of-marks calculation) is NOT a match for a question about what "
            "happened to a specific named person — answering it would mean inventing facts about "
            "that person that aren't in the context. This check overrides topical similarity.\n\n"
            "Reply with EXACTLY 'YES' or 'NO'. Do not explain.\n\n"
            f"Bengali Query: {query_bn}\n"
            f"English Query: {query_en}\n\n"
            f"Context:\n{context}"
        )

        try:
            res = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    max_output_tokens=5
                )
            )
            answer = res.text.strip().upper()
            logger.info(f"Verifier AI Result: {answer}")
            return "YES" in answer
        except Exception as e:
            logger.error(f"Verifier AI Error: {e}")
            return True
