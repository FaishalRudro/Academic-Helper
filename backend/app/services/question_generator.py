"""
Generates exam questions (MCQ + written) grounded in a book chapter's content.

Reuses the existing RAG stack: Retriever pulls the chapter's chunks from
ChromaDB (scoped by book_id + class), ChunkFormatter builds the context, and
Gemini returns a validated structured exam via response_schema.
"""
import json
import logging
from pydantic import BaseModel, Field
from google.genai import types

from app.core.config import settings
from app.services.retriever import Retriever
from app.services.generator import _fix_json_escapes, _repair_latex_escapes, _strip_source_refs
from app.formatters.chunk_formatter import ChunkFormatter

logger = logging.getLogger("app.question_generator")


def _wrap_math_runs(text: str) -> str:
    r"""Wrap bare LaTeX runs (written without $...$) in $...$ so they render.

    The exam model sometimes emits a whole option or an inline fraction as raw
    LaTeX with no delimiters, e.g. an option that is entirely
    ``\frac{\text{পূর্ণসংখ্যা} \times \text{হর}}{\text{হর}}`` or prose with an
    inline ``\frac{১}{৬}``. Left bare, the frontend renders the backslash source
    literally.

    Unlike a plain char-class regex, this scanner is BRACE-AWARE and
    Bengali-aware: a run starts at ``\<letter>`` and greedily consumes balanced
    ``{...}`` groups (so Bengali text/digits *inside* ``\text{...}`` stay part of
    the run), further ``\commands``, sub/superscripts, ASCII alnum, math
    punctuation and Bengali digits — but STOPS at a Bengali *letter* that is
    outside any brace group (that's prose). Existing ``$...$`` spans are left
    untouched (we no-op if the text already contains ``$``).
    """
    if not text or "$" in text:
        return text

    n = len(text)
    out: list[str] = []
    i = 0
    while i < n:
        ch = text[i]
        # A math run must start with a backslash command: \frac, \times, \text…
        if ch == "\\" and i + 1 < n and text[i + 1].isascii() and text[i + 1].isalpha():
            start = i
            i += 1  # past the backslash
            while i < n and text[i].isascii() and text[i].isalpha():
                i += 1  # command name
            # Now consume the argument/expression tail.
            while i < n:
                c = text[i]
                if c == "{":  # balanced group — may contain Bengali inside \text{}
                    depth = 0
                    while i < n:
                        if text[i] == "{":
                            depth += 1
                        elif text[i] == "}":
                            depth -= 1
                            if depth == 0:
                                i += 1
                                break
                        i += 1
                    continue
                if c == "\\" and i + 1 < n and text[i + 1].isascii() and text[i + 1].isalpha():
                    i += 1
                    while i < n and text[i].isascii() and text[i].isalpha():
                        i += 1
                    continue
                if c.isascii() and c.isalnum():
                    i += 1
                    continue
                if c in "^_+-*/=().[]|,: \t":
                    i += 1
                    continue
                if "০" <= c <= "৯":  # Bengali digits ০-৯
                    i += 1
                    continue
                break  # Bengali letter or other prose → end of run
            run = text[start:i]
            core = run.rstrip(" \t.,;:")
            trail = run[len(core):]
            if core:
                out.append(f"${core}$")
            out.append(trail)
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _normalise_field(s: str) -> str:
    """Full LaTeX/citation clean-up for one exam text field (prompt/option/solution)."""
    if not s:
        return s
    s = _repair_latex_escapes(s)   # un-mangle any control-char'd backslash commands
    s = _wrap_math_runs(s)         # $-wrap bare LaTeX (whole-expression or inline)
    s = _strip_source_refs(s)      # drop internal "Source N" leaks
    return s.strip()


class GenMCQ(BaseModel):
    prompt: str = Field(description="MCQ question text (Bengali; math in $..$).")
    options: list[str] = Field(description="Exactly 4 options.")
    correct_index: int = Field(description="0-based index of the correct option.")
    marks: int = Field(description="Marks (usually 1).")
    solution: str = Field(description="Short explanation of the correct answer.")


class GenWritten(BaseModel):
    prompt: str = Field(description="Written/creative question text (Bengali; math in $..$).")
    marks: int = Field(description="Marks for this question.")
    solution: str = Field(description="Concise model answer / marking rubric.")


class GeneratedExam(BaseModel):
    title: str = Field(description="Short exam title (e.g. chapter name).")
    mcqs: list[GenMCQ]
    written: list[GenWritten]

    def normalise(self) -> "GeneratedExam":
        """Return a copy with every text field LaTeX-normalised for rendering."""
        for q in self.mcqs:
            q.prompt = _normalise_field(q.prompt)
            q.options = [_normalise_field(o) for o in q.options]
            q.solution = _normalise_field(q.solution)
        for w in self.written:
            w.prompt = _normalise_field(w.prompt)
            w.solution = _normalise_field(w.solution)
        return self


_SYS_PROMPT = r"""
তুমি একজন বিশেষজ্ঞ শিক্ষক। শুধুমাত্র প্রদত্ত পাঠ্যবইয়ের CONTEXT (একটি নির্দিষ্ট অধ্যায়) ব্যবহার করে পরীক্ষার প্রশ্ন তৈরি করো।

নিয়ম:
- সব প্রশ্ন ও উত্তর **বাংলায়**।
- যেকোনো গাণিতিক রাশি, সূত্র, ভগ্নাংশ বা চিহ্ন অবশ্যই LaTeX-এ লিখবে এবং **সবসময় `$...$` (inline) বা `$$...$$` (display) ডেলিমিটারে মোড়াবে** — এমনকি কোনো MCQ অপশন বা উত্তর যদি পুরোটাই একটি সূত্র হয়, তবুও সেটিকে `$...$` দিয়ে মুড়বে। `\frac`, `\sqrt`, `\times`, `\text` ইত্যাদি কমান্ড দুটি ব্যাকস্ল্যাশে (`\\frac`) লিখবে। কখনো ডেলিমিটার ছাড়া কাঁচা `\frac{...}` লিখবে না।
- MCQ: ঠিক **৪টি অপশন**, প্রতিটি ভিন্ন, একটি সঠিক (`correct_index` 0-ভিত্তিক), সাথে সংক্ষিপ্ত ব্যাখ্যা।
- লিখিত/সৃজনশীল: মার্কস সহ, এবং একটি মডেল উত্তর/রুব্রিক।
- CONTEXT-এর বাইরের তথ্য/সূত্র বানাবে না; প্রশ্ন যেন ঐ অধ্যায়ের বিষয়বস্তুর উপর হয়।
- "Source N" এর মতো internal রেফারেন্স প্রশ্নে লিখবে না।
"""


class QuestionGenerator:
    def __init__(self, db):
        from app.core.llm_client import llm_client
        self.client = llm_client
        self.model_name = settings.ANSWER_MODEL
        self.retriever = Retriever(db)
        self.chunk_formatter = ChunkFormatter()

    async def generate(self, *, book_id: str, class_name: str | None, chapter: str,
                       num_mcq: int = 5, num_written: int = 2, instruction: str | None = None) -> GeneratedExam:
        # Pull grounded chapter content from the vector store.
        chunks = await self.retriever.retrieve_bilingual(
            query_bn=chapter, query_en=chapter,
            book_id=book_id, class_name=class_name, top_k=12,
        )
        if not chunks:
            raise ValueError("No content found for this chapter/book.")
        context = self.chunk_formatter.format_for_prompt(chunks)
        user_prompt = (
            f"=== CONTEXT (অধ্যায়: {chapter}) ===\n{context}\n=== END CONTEXT ===\n\n"
            f"এই অধ্যায়ের উপর {num_mcq}টি MCQ এবং {num_written}টি লিখিত প্রশ্ন তৈরি করো।"
        )
        if instruction and instruction.strip():
            # Teacher's extra command — a style/topic/difficulty steer, layered
            # on top of the chapter-grounded generation above. It must never
            # override the "stay within CONTEXT" rule, so it's appended as a
            # request, not a replacement of the system prompt.
            user_prompt += (
                f"\n\nশিক্ষকের অতিরিক্ত নির্দেশনা (এই অধ্যায়ের বিষয়বস্তুর মধ্যেই থেকে অনুসরণ করো): "
                f"{instruction.strip()}"
            )
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=_SYS_PROMPT,
                response_mime_type="application/json",
                response_schema=GeneratedExam,
                temperature=0.3,
                max_output_tokens=8000,
            ),
        )
        raw = response.text or ""
        if not raw.strip():
            raise ValueError("Empty response from model.")
        # Preserve LaTeX backslash commands through JSON parsing (single-backslash
        # commands are invalid JSON escapes; _fix_json_escapes double-escapes them).
        try:
            data = json.loads(_fix_json_escapes(raw))
        except json.JSONDecodeError:
            data = json.loads(raw)
        return GeneratedExam(**data).normalise()
