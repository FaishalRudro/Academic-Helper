import json
import logging
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from app.core.config import settings

logger = logging.getLogger("app.classifier")


class QuestionClassification(BaseModel):
    subject: str = Field(
        description=(
            "The academic subject area of the query. "
            "Use 'math' if the question is primarily about solving, calculating, proving, or understanding "
            "a quantitative or logical concept that requires step-by-step numerical or symbolic reasoning. "
            "Use 'general' for everything else (language arts, social studies, science concepts, history, etc.)."
        )
    )
    question_type: str = Field(
        description=(
            "The complexity level of the question. "
            "'basic': a single-fact or single-definition question with a short direct answer. "
            "'medium': requires explanation of a process, mechanism, or concept in a few sentences. "
            "'descriptive': requires a broad synthesis, multi-paragraph analysis, or step-by-step reasoning."
        )
    )


class Classifier:
    def __init__(self):
        from app.core.llm_client import llm_client
        self.client = llm_client
        self.model_name = settings.GENERATION_MODEL

    async def classify(self, query: str) -> QuestionClassification:
        prompt = f"""You are an academic query classifier for Bangladesh school board books.

Given a student's query, determine:

1. **subject** — Is the primary intent of the query to:
   - Perform or understand a calculation, solve a numerical problem, work with symbols/expressions, or reason through a quantitative concept?
     → subject = "math"
   - Understand a literary text, historical event, scientific phenomenon, social concept, or any non-quantitative topic?
     → subject = "general"

   Use your understanding of the query's intent. Do not rely on specific keywords — a question asking "what does this term mean" could be math or general depending on context.

2. **question_type** — How much depth does the answer require?
   - "basic": the answer is a single fact, name, date, definition, or short phrase.
   - "medium": the answer requires explaining how or why something works, a short paragraph.
   - "descriptive": the answer requires multi-step reasoning, comparison, or a detailed essay.

Output valid JSON with exactly two fields: "subject" and "question_type".

Query: {query}
"""
        try:
            response = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=QuestionClassification,
                    temperature=0.0,
                ),
            )
            data = json.loads(response.text)
            return QuestionClassification(**data)
        except Exception as e:
            logger.error(f"Classifier error: {e}", exc_info=True)
            return QuestionClassification(subject="general", question_type="medium")
