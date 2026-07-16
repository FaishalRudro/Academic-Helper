"""
Extracts a structured exam question from a photo of a printed/handwritten
question (teacher/admin manual question authoring): image -> OCR + structure
(type, prompt, options/correct answer if MCQ, marks, solution) in a single
multimodal call.

The result is a DRAFT for the teacher to review/edit before it's saved as a
real Question — OCR of handwriting/print is imperfect, and the model's guess
at marks/solution/correct option is exactly that, a guess.
"""
import json
import logging

from pydantic import BaseModel, Field
from google.genai import types

from app.core.config import settings
from app.services.generator import _fix_json_escapes
from app.services.question_generator import _normalise_field

logger = logging.getLogger("app.question_ocr")


class ExtractedQuestion(BaseModel):
    q_type: str = Field(description="Either 'mcq' or 'written', based on what the image shows.")
    prompt: str = Field(description="The question text, transcribed (Bengali; math in $..$).")
    options: list[str] = Field(
        default_factory=list,
        description="For MCQ: the options shown in the image, in order. Empty for written questions."
    )
    correct_index: int = Field(
        default=0,
        description="For MCQ: 0-based index of the correct option, if marked/indicated in the image "
                    "(e.g. circled, ticked, underlined). If not indicated, best-effort guess."
    )
    marks: int = Field(default=1, description="Marks, if shown in the image; otherwise a reasonable default (1 for MCQ, 5 for written).")
    solution: str = Field(description="Brief correct solution / model answer / marking rubric (Bengali, math in $..$).")


_SYS = r"""
তুমি একজন শিক্ষক-সহায়ক। একটি প্রশ্নের ছবি (হাতে লেখা বা প্রিন্ট করা) দেওয়া হবে — এটি একটি
পরীক্ষার প্রশ্ন (MCQ বা লিখিত/সৃজনশীল), কোনো শিক্ষার্থীর উত্তর নয়।

কাজ:
1) ছবিতে MCQ (একাধিক অপশনসহ) না লিখিত/সৃজনশীল প্রশ্ন তা নির্ধারণ করো (q_type)।
2) প্রশ্নের টেক্সট যতটা সম্ভব নির্ভুলভাবে transcribe করো (prompt) — গাণিতিক রাশি $..$/$$..$$ এ মুড়ে দাও।
3) MCQ হলে: প্রতিটি অপশন transcribe করো (options), এবং ছবিতে সঠিক উত্তর চিহ্নিত থাকলে (গোল করা/টিক/আন্ডারলাইন)
   তার index দাও (correct_index) — না থাকলে যুক্তিসঙ্গতভাবে অনুমান করো।
4) marks ছবিতে উল্লেখ থাকলে তা দাও, না থাকলে যুক্তিসঙ্গত ডিফল্ট (MCQ=১, লিখিত=৫)।
5) solution: সংক্ষিপ্ত সঠিক সমাধান/মডেল উত্তর/মার্কিং রুব্রিক দাও, বাংলায়।
হাতের লেখা পড়া ভুল হতে পারে — অনিশ্চিত হলে যুক্তিসঙ্গতভাবে বিচার করো। বাংলায় উত্তর দাও।
"""


class QuestionOCR:
    def __init__(self):
        from app.core.llm_client import llm_client
        self.client = llm_client
        self.model_name = settings.ANSWER_MODEL

    async def extract(self, *, image_bytes: bytes, mime_type: str) -> ExtractedQuestion:
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                types.Part.from_text(text="এই ছবির প্রশ্নটি structure করে দাও।"),
            ],
            config=types.GenerateContentConfig(
                system_instruction=_SYS,
                response_mime_type="application/json",
                response_schema=ExtractedQuestion,
                temperature=0.1,
                max_output_tokens=3000,
            ),
        )
        raw = response.text or ""
        if not raw.strip():
            raise ValueError("Empty response from model.")
        try:
            data = json.loads(_fix_json_escapes(raw))
        except json.JSONDecodeError:
            data = json.loads(raw)
        q = ExtractedQuestion(**data)

        q.q_type = "mcq" if q.q_type.strip().lower() == "mcq" else "written"
        q.prompt = _normalise_field(q.prompt or "")
        q.solution = _normalise_field(q.solution or "")
        if q.q_type == "mcq":
            q.options = [_normalise_field(o) for o in (q.options or [])][:4]
            if not (q.options and 0 <= q.correct_index < len(q.options)):
                q.correct_index = 0
            q.marks = q.marks or 1
        else:
            q.options = []
            q.correct_index = 0
            q.marks = q.marks or 5
        return q
