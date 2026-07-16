"""
Grades a handwritten written-answer photo using Gemini's multimodal model:
image → OCR (extract what the student wrote) + marks + mistakes + solution,
in a single structured call. Handwriting/math OCR is imperfect, so the result
is meant to be reviewable/editable, not final.
"""
import json
import logging
from pydantic import BaseModel, Field
from google.genai import types

from app.core.config import settings
from app.services.generator import _fix_json_escapes
from app.services.question_generator import _normalise_field

logger = logging.getLogger("app.answer_grader")


class WrittenGrade(BaseModel):
    ocr_text: str = Field(description="Best-effort transcription of what the student wrote.")
    awarded_marks: float = Field(description="Marks awarded (0..max_marks).")
    mistakes: str = Field(description="Concise list of mistakes/errors (Bengali). Empty if none.")
    solution: str = Field(description="Brief correct solution (Bengali, math in $..$).")


_SYS = r"""
তুমি একজন কঠোর কিন্তু ন্যায্য পরীক্ষক। শিক্ষার্থীর হাতে লেখা উত্তরের ছবি দেওয়া হবে, সাথে প্রশ্ন, পূর্ণমান ও মডেল উত্তর।
কাজ:
1) ছবি থেকে শিক্ষার্থী যা লিখেছে তা যতটা সম্ভব নির্ভুলভাবে পড়ো (ocr_text)।
2) প্রশ্ন ও মডেল উত্তরের সাথে মিলিয়ে **awarded_marks** দাও (0 থেকে পূর্ণমান, দশমিক হতে পারে)।
3) **mistakes**: ভুলগুলো সংক্ষেপে বাংলায়।
4) **solution**: সঠিক সমাধান সংক্ষেপে (গণিত $..$/$$..$$)।
হাতের লেখা/গণিত পড়া ভুল হতে পারে — অনিশ্চিত হলে যুক্তিসঙ্গতভাবে বিচার করো। বাংলায় উত্তর দাও।
"""


class AnswerGrader:
    def __init__(self):
        from app.core.llm_client import llm_client
        self.client = llm_client
        self.model_name = settings.ANSWER_MODEL

    async def grade_written(self, *, image_bytes: bytes, mime_type: str,
                            question_prompt: str, model_solution: str, max_marks: int) -> WrittenGrade:
        text = (
            f"প্রশ্ন:\n{question_prompt}\n\nপূর্ণমান: {max_marks}\n\n"
            f"মডেল উত্তর/রুব্রিক:\n{model_solution or '(নেই)'}\n\n"
            f"উপরের প্রশ্নের বিপরীতে নিচের ছবির হাতে-লেখা উত্তরটি মূল্যায়ন করো।"
        )
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                types.Part.from_text(text=text),
            ],
            config=types.GenerateContentConfig(
                system_instruction=_SYS,
                response_mime_type="application/json",
                response_schema=WrittenGrade,
                temperature=0.1,
                max_output_tokens=3000,
            ),
        )
        raw = response.text or ""
        if not raw.strip():
            raise ValueError("Empty grading response.")
        try:
            data = json.loads(_fix_json_escapes(raw))
        except json.JSONDecodeError:
            data = json.loads(raw)
        g = WrittenGrade(**data)
        # Clamp marks to [0, max_marks].
        g.awarded_marks = max(0.0, min(float(g.awarded_marks), float(max_marks)))
        # LaTeX-normalise the rendered fields ($-wrap bare math, strip Source refs).
        g.mistakes = _normalise_field(g.mistakes or "")
        g.solution = _normalise_field(g.solution or "")
        return g
