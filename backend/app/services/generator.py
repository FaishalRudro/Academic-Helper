import json
import re
import logging
from dataclasses import dataclass
from google import genai
from google.genai import types
from app.core.config import settings
from app.prompts.generation_prompt import (
    SCHOLARLY_SYSTEM_PROMPT_BN, SCHOLARLY_SYSTEM_PROMPT_EN,
    MATH_ANSWER_PROMPT_BN, MATH_ANSWER_PROMPT_EN
)
from app.formatters.chunk_formatter import ChunkFormatter
from pydantic import BaseModel, Field
from typing import Optional

logger = logging.getLogger("app.generator")

_MEANING_RE = re.compile(
    r'(?m)^[^\S\n]*(?:'
    r'অর্থ|অনুবাদ|সহজ\s*অর্থ|অর্থাৎ|এর\s*অর্থ\s*হলো|'
    r'Meaning|Translation|In\s+other\s+words|This\s+means'
    r')\s*[:\-][\s\S]*?(?=\n\n|\Z)',
    re.IGNORECASE,
)

def _clean(text: str) -> str:
    if not text:
        return ""
    result = re.sub(_MEANING_RE, "", text)
    result = re.sub(r'\n{3,}', '\n\n', result).strip()
    return result


def _repair_truncated_json(text: str) -> str:
    """Attempt to close an unterminated JSON string so json.loads can parse it.
    
    When the LLM hits token limits the JSON may be cut mid-string.  We close
    any open string, then close any open arrays/objects in reverse order so
    the parser can at least decode the partial data.
    """
    text = text.rstrip()
    if not text:
        return text

    # Count unescaped quotes to determine if we are inside a string
    in_string = False
    escaped = False
    stack = []  # tracks open '[' and '{'
    for ch in text:
        if escaped:
            escaped = False
            continue
        if ch == '\\' and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
        elif not in_string:
            if ch in ('{', '['):
                stack.append(ch)
            elif ch in ('}', ']'):
                if stack:
                    stack.pop()

    # Close open string first
    if in_string:
        text += '"'

    # Remove trailing comma before closing (invalid JSON)
    text = re.sub(r',\s*$', '', text)

    # Close open containers in reverse order
    for opener in reversed(stack):
        text += '}' if opener == '{' else ']'

    return text


# Maximum number of steps allowed in step_by_step_solution before we suspect
# a hallucination loop. Complex proofs rarely exceed ~25 meaningful steps.
_MAX_SOLUTION_STEPS = 25
# If the same (normalised) step string appears this many times, it's a loop.
_MAX_STEP_DUPLICATES = 2


def _deduplicate_steps(steps: list[str]) -> list[str]:
    """Remove repetitive / looping steps from a solution array.

    Strategy:
    1. Drop exact-duplicate steps beyond _MAX_STEP_DUPLICATES occurrences.
    2. Hard-cap the total output to _MAX_SOLUTION_STEPS steps.

    This catches the case where the LLM enters a generation loop and emits
    hundreds of identical step strings when asked a complex proof question.
    """
    if not steps:
        return steps

    seen: dict[str, int] = {}
    cleaned: list[str] = []
    for step in steps:
        key = step.strip()
        count = seen.get(key, 0)
        if count < _MAX_STEP_DUPLICATES:
            cleaned.append(step)
            seen[key] = count + 1

    if len(cleaned) > _MAX_SOLUTION_STEPS:
        logger.warning(
            f"Generator: step_by_step_solution had {len(cleaned)} steps after dedup "
            f"(original {len(steps)}); capping at {_MAX_SOLUTION_STEPS}."
        )
        cleaned = cleaned[:_MAX_SOLUTION_STEPS]

    if len(cleaned) < len(steps):
        logger.warning(
            f"Generator: deduplicated steps from {len(steps)} → {len(cleaned)}. "
            "This likely indicates the LLM hit a generation loop."
        )

    return cleaned


def _sanitise_math_string(s: str) -> str:
    """
    Fix common LLM output patterns where math delimiters are malformed.
    Called on individual step strings and other math fields before emitting.
    
    Patterns fixed:
    - "$= $expr$"  →  "$= expr$"   (spurious $ before expression start)
    - "$expr$ $more$"  →  kept as-is (valid adjacent inline math)
    - "\\therefore" outside $  →  "$\\therefore$"
    """
    if not s:
        return s

    # Pattern: "$ operator $expression$" — the LLM opens with $ for a continuation
    # operator then opens another $ for the expression content.
    # e.g. "$= $a(a+b) + b(a+b)$" should be "$= a(a+b) + b(a+b)$"
    # Detect: dollar, some operator chars (=, +, -, spaces), dollar, then content, dollar
    s = re.sub(r'\$([=+\-\s×÷≈≤≥]+)\s*\$([^$\n]+)\$', r'$\1 \2$', s)

    return s


def _has_bangla_letters(s: str) -> bool:
    """True if the string contains any Bengali LETTER/sign (not just digits).

    Bengali digits occupy U+09E6–U+09EF; everything else in the Bengali block is
    a letter or sign. Digits alone are fine inside math, but letters mean the
    string is prose and must NOT be wrapped as display math.
    """
    return any(('ঀ' <= c <= '৥') or ('ৰ' <= c <= '৿') for c in s)


def _emit_math_line(raw: str) -> str:
    """Render one model-provided math/step entry into Markdown output.

    The model sometimes drops whole prose sentences (Bengali text, or text with
    inline $..$ math) into fields meant for pure LaTeX. Wrapping such content in
    $$..$$ breaks KaTeX (it can't render prose, and inner $ signs are invalid in
    display mode). So we only wrap an entry as display math when it is genuinely
    pure LaTeX; anything containing Bengali letters or inline $ is emitted as-is
    so the frontend renders the inline math within the prose.
    """
    s = (raw or "").strip()
    if not s:
        return ""
    # Strip a single outer $...$ wrapper the model may have added.
    if s.startswith("$") and s.endswith("$") and s.count("$") == 2:
        s = s[1:-1].strip()
    s = _sanitise_math_string(s)
    if not s:
        return ""
    # Prose (Bengali letters) or content that already carries inline $..$ math →
    # emit verbatim; never force it into a display-math block.
    if "$" in s or _has_bangla_letters(s):
        return f"{s}\n\n"
    # Pure LaTeX (incl. \begin{..} environments) → safe as a display block.
    return f"$$\n{s}\n$$\n\n"


def _fix_json_escapes(raw: str) -> str:
    r"""Make LaTeX-bearing model output safe for json.loads WITHOUT losing any
    backslash command — so ANY math book / command renders, not just a few.

    Models routinely write LaTeX inside JSON strings with SINGLE backslashes
    ("\frac", "\sqrt", "\bar", "\times", "\neq", "\alpha", "\angle"…). Strict
    JSON then either (a) rejects the whole response ("\s", "\a", "\p" are invalid
    escapes → JSONDecodeError) or (b) silently eats the command as a control
    escape ("\b" "\f" "\t" → backspace / form-feed / tab). Either way the math
    breaks.

    Fix: double every LONE backslash before json.loads, EXCEPT the few escapes
    whose JSON meaning we must keep for the document itself — \" , \/ , \n
    (real Markdown newline) and \uXXXX (unicode). Existing \\ pairs are left
    untouched, so already-correct output is unaffected. This preserves the full
    LaTeX command set generically, with no per-command hardcoding.

    (Only \n-initial commands like \neq cannot be recovered here, because \n is
     indistinguishable from a genuine newline; the prompt asks the model to
     double-escape those, and _repair_latex_escapes is a further safety net.)
    """
    if not raw:
        return raw
    keep = set('"/nu')

    def repl(m: re.Match) -> str:
        tok = m.group(0)
        if tok == "\\\\":          # already an escaped backslash pair — keep
            return tok
        c = tok[1]
        if c in keep:              # structural escape / newline / unicode — keep
            return tok
        return "\\\\" + c          # lone backslash before a command letter — escape it

    return re.sub(r"\\\\|\\(.)", repl, raw, flags=re.DOTALL)


def _repair_latex_escapes(text: str) -> str:
    r"""Safety net: restore any LaTeX command that STILL got mangled into a
    control character by JSON parsing (e.g. if _fix_json_escapes could not run on
    a truncated fragment). Correctly-escaped LaTeX never yields these control
    chars, so their presence unambiguously marks a corrupted command.
    """
    if not text:
        return text
    text = text.replace("\x08", "\\b")   # \bar, \binom, \because, \boxed ...
    text = text.replace("\x0c", "\\f")   # \frac, \forall, \flat ...
    text = re.sub(r"\t(?=[A-Za-z])", lambda _m: "\\t", text)  # \times, \theta, \therefore ...
    text = re.sub(r"\r(?=[A-Za-z])", lambda _m: "\\r", text)  # \rightarrow, \rho ...
    return text


def _wrap_bare_inline_math(text: str) -> str:
    r"""Wrap bare inline LaTeX (written without $...$) in $...$ so it renders.

    The model sometimes drops a formula into Bengali prose without delimiters,
    e.g. "সূত্র (\log_a M^r = r \log_a M) ব্যবহার করে"; unwrapped, it renders as
    literal text AND the Markdown italic rule mangles the underscores. We find
    runs that start with a LaTeX command and wrap them, but ONLY when the run
    actually looks like math (has _, ^, {, = or a second command) — a lone
    "\log 8"-style mention is left alone to avoid over-wrapping. Bengali letters
    reliably bound each run, so this is applied to Bengali answers only.
    Existing $...$ / $$...$$ spans are preserved untouched.
    """
    if not text:
        return text
    parts = re.split(r'(\$\$[\s\S]*?\$\$|\$[^$\n]*?\$)', text)

    def repl(m: re.Match) -> str:
        run = m.group(0)
        if not re.search(r'[_^{=]|\\[a-zA-Z].*\\[a-zA-Z]', run):
            return run  # not math-like enough — leave it
        core, trail = run, ""
        # Peel trailing prose punctuation / spaces and unbalanced closing brackets
        # that got swept into the run.
        pairs = {")": "(", "]": "["}
        while core:
            ch = core[-1]
            if ch in " \t।.,;:":
                trail = ch + trail; core = core[:-1]
            elif ch in pairs and core.count(ch) > core.count(pairs[ch]):
                trail = ch + trail; core = core[:-1]
            else:
                break
        if not core:
            return run
        return f"${core}$" + trail

    out = []
    for seg in parts:
        if seg.startswith("$"):
            out.append(seg)
        else:
            out.append(re.sub(r'\\[a-zA-Z]+(?:[ \t]*[\\^_{}()\[\]=+\-*/.,0-9A-Za-z])*', repl, seg))
    return "".join(out)


def _strip_source_refs(text: str) -> str:
    r"""Remove internal "Source N" citations that leak into the answer body.

    The prompt context labels passages "--- Source N ---"; the model sometimes
    copies those indices into the prose, e.g. "(উপপাদ্য ২০, Source ৪)" or
    "(Source 5, ধাপ ১)". These are internal implementation details, meaningless
    to a student. We drop the "Source N" token (EN or BN digits, and the Bengali
    word উৎস) while keeping any real reference around it, then tidy up the
    leftover punctuation / empty brackets.
    """
    if not text:
        return text
    S = r'(?:Source|উৎস)\s*[0-9০-৯]+'
    # "..., Source ৪"  and  "Source ৪, ..."  → drop just the Source token + its comma
    text = re.sub(rf'\s*[,;]\s*{S}', '', text, flags=re.IGNORECASE)
    text = re.sub(rf'{S}\s*[,;]\s*', '', text, flags=re.IGNORECASE)
    # standalone "(Source ৪)" / "[Source ৪]" → remove wrapper and all
    text = re.sub(rf'[\(\[]\s*{S}\s*[\)\]]', '', text, flags=re.IGNORECASE)
    # any remaining bare "Source ৪"
    text = re.sub(rf'\s*{S}', '', text, flags=re.IGNORECASE)
    # tidy up: empty brackets, doubled spaces, space-before-punctuation
    text = re.sub(r'[\(\[]\s*[\)\]]', '', text)
    text = re.sub(r'  +', ' ', text)
    text = re.sub(r'\s+([,।.;:])', r'\1', text)
    return text


def _collapse_repetitions(text: str, max_repeats: int = 2) -> str:
    """Anti-loop safety net: drop paragraphs that repeat more than max_repeats.

    When the model enters a generation loop it emits the same block dozens of
    times. This removes those excess repeats regardless of which field produced
    them, keeping at most `max_repeats` copies of any identical paragraph.
    """
    if not text:
        return text
    seen: dict[str, int] = {}
    kept = []
    for block in text.split("\n\n"):
        key = block.strip()
        if not key:
            kept.append(block)
            continue
        count = seen.get(key, 0)
        if count < max_repeats:
            kept.append(block)
            seen[key] = count + 1
    return "\n\n".join(kept)


def _dedupe_blocks(blocks: list) -> list:
    """Remove duplicate concept blocks (same title+prose+math) and cap the count.

    Mirrors _deduplicate_steps but for the teaching-path concept_blocks list, so
    a looping model cannot emit hundreds of identical teaching blocks."""
    if not blocks:
        return blocks
    seen: dict[str, int] = {}
    cleaned = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        key = (
            str(b.get("block_title", "")).strip()
            + "||" + str(b.get("prose", "")).strip()
            + "||" + "|".join(str(m) for m in b.get("math_lines", []))
        )
        count = seen.get(key, 0)
        if count < _MAX_STEP_DUPLICATES:
            cleaned.append(b)
            seen[key] = count + 1
    return cleaned[:_MAX_SOLUTION_STEPS]


def _wrap_latex(text: str) -> str:
    """
    Post-process generator output to ensure all LaTeX is properly delimited.
    Dataset chunks contain raw LaTeX without $/$$  wrappers — this fixes that.
    Also repairs common LLM delimiter mistakes.
    """
    if not text:
        return text

    # ── Step 0: sanitise malformed inline math first ─────────────────────────
    # Fix "$= $expr$" pattern line by line before env detection
    lines_pre = text.split('\n')
    text = '\n'.join(_sanitise_math_string(l) for l in lines_pre)

    # ── Step 1: wrap \begin{env}...\end{env} as display math ─────────────────
    def wrap_env(m: re.Match) -> str:
        inner = m.group(0).strip()
        return f"$$\n{inner}\n$$"

    text = re.sub(
        r'\\begin\{[^}]+\}[\s\S]*?\\end\{[^}]+\}',
        wrap_env,
        text,
        flags=re.DOTALL,
    )

    # ── Step 2: line-by-line: wrap bare math-only lines ──────────────────────
    lines = text.split('\n')
    processed = []
    inside_display = False

    for line in lines:
        stripped = line.strip()

        # Track $$-only lines as display block boundaries
        if stripped == '$$':
            inside_display = not inside_display
            processed.append(line)
            continue

        if inside_display:
            processed.append(line)
            continue

        # Already display-wrapped on same line — leave alone
        if stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 4:
            processed.append(line)
            continue
        if stripped.startswith("$$") or stripped.endswith("$$"):
            processed.append(line)
            continue

        if not stripped:
            processed.append(line)
            continue

        # Bare LaTeX line: starts with \command, no $ present, low Bangla ratio
        if stripped.startswith('\\') and '$' not in stripped:
            bangla_ratio = sum(1 for c in stripped if '\u0980' <= c <= '\u09FF') / max(len(stripped), 1)
            if bangla_ratio < 0.45:
                processed.append(f"$${stripped}$$")
                continue

        processed.append(line)

    return '\n'.join(processed)

_BN_DIGITS_MATH_SPAN_RE = re.compile(
    r'\$\$.*?\$\$'          # $$...$$
    r'|\$.*?\$'              # $...$
    r'|\\\[.*?\\\]'          # \[...\]
    r'|\\\(.*?\\\)'          # \(...\)
    r'|\\begin\{(\w+)\}.*?\\end\{\1\}',  # \begin{aligned}...\end{aligned} etc,
    # bare (no $ wrapper) — the frontend renderer (hasBeginEnd) treats these
    # as display math too, so digit-converting their contents would corrupt
    # them: KaTeX has no glyphs for Bengali numerals in math mode and fails
    # to render the whole block.
    re.DOTALL,
)


def _translate_digits(part: str) -> str:
    for en, bn in zip("0123456789", "০১২৩৪৫৬৭৮৯"):
        part = part.replace(en, bn)
    for ar, bn in zip("٠١٢٣٤٥٦٧٨٩", "০১২৩৪৫৬৭৮৯"):
        part = part.replace(ar, bn)
    return part


def bn_digits(text: str) -> str:
    if not text:
        return text

    result = []
    last = 0
    for m in _BN_DIGITS_MATH_SPAN_RE.finditer(text):
        if m.start() > last:
            result.append(_translate_digits(text[last:m.start()]))
        result.append(m.group(0))  # preserve the math span's digits unmodified
        last = m.end()
    if last < len(text):
        result.append(_translate_digits(text[last:]))

    return "".join(result)


@dataclass
class GeneratorResult:
    """Structured result returned by Generator.generate()."""
    text: str
    is_question_text_present: bool = True
    # Number of distinct page-number values the LLM fabricated and that had to
    # be scrubbed (see MetadataVerifier). Exposed so callers (chat.py) can log
    # a per-request hallucination signal without reaching into internals.
    hallucinated_count: int = 0


# --- Schemas ---

class CitedMetadata(BaseModel):
    """
    Structured metadata cited from a specific source passage.
    ALL fields MUST be taken verbatim from the [Source N] header lines.
    NEVER infer, guess, or fabricate any field — especially page_number.
    If a field is not present in the source header, use an empty string.
    """
    source_index: int = Field(
        description="The 'Source N' index this metadata belongs to (e.g. 1, 2, 3)."
    )
    book_name: str = Field(
        description="Exact book name as written in the source header 'book:' field. Copy verbatim."
    )
    class_name: str = Field(
        description="Class/grade as written in the source header 'class:' field. Empty string if absent."
    )
    section_title: str = Field(
        description="Section/chapter title as written in the source header 'section:' field. Empty string if absent."
    )
    page_number: str = Field(
        description=(
            "Page number or range ONLY if it explicitly appears in the source header 'page:' field. "
            "Copy it verbatim (e.g. '50', '50-53'). "
            "If 'page:' is NOT present in the source header, you MUST return empty string ''. "
            "DO NOT guess, infer, calculate, or hallucinate a page number under any circumstances."
        )
    )
    author: str = Field(
        description="Author name ONLY if explicitly stated in the source passage text. Empty string if not mentioned."
    )


class BasicResponse(BaseModel):
    is_question_text_present: bool = Field(
        description=(
            "True if the full original question text is present in the context. "
            "False if only an answer-key entry (উত্তরমালা) is present without the question body."
        )
    )
    missing_question_fallback: str = Field(
        description=(
            "If is_question_text_present is False, write the required disclosure message here. "
            "Otherwise empty string."
        )
    )
    summary: str = Field(description="1-2 sentences: direct short answer. NO quotes. Empty if is_question_text_present is False.")
    source_line: str = Field(description="Max 1 sentence representing the exact relevant book line. Empty string if not found.")
    used_source_indices: list[int] = Field(description="List of 'Source N' indices (e.g. [1, 3]) that were actually used. Empty if no answer.")
    cited_metadata: list[CitedMetadata] = Field(
        description=(
            "Structured metadata for each source index listed in used_source_indices. "
            "Populate ONLY from the [Source N] header lines — never from memory or inference."
        )
    )

class MediumResponse(BaseModel):
    is_question_text_present: bool = Field(
        description=(
            "True if the full original question text is present in the context. "
            "False if only an answer-key entry (উত্তরমালা) is present without the question body."
        )
    )
    missing_question_fallback: str = Field(
        description=(
            "If is_question_text_present is False, write the required disclosure message here. "
            "Otherwise empty string."
        )
    )
    explanation: str = Field(description="2-4 lines of explanation in own words. Empty if is_question_text_present is False.")
    short_quote: str = Field(description="Max 3-4 lines of exact book text quote. Empty string if none.")
    used_source_indices: list[int] = Field(description="List of 'Source N' indices that were actually used. Empty if no answer.")
    cited_metadata: list[CitedMetadata] = Field(
        description=(
            "Structured metadata for each source index listed in used_source_indices. "
            "Populate ONLY from the [Source N] header lines — never from memory or inference."
        )
    )

class DescriptiveResponse(BaseModel):
    is_question_text_present: bool = Field(
        description=(
            "True if the full original question text is present in the context. "
            "False if only an answer-key entry (উত্তরমালা) is present without the question body."
        )
    )
    missing_question_fallback: str = Field(
        description=(
            "If is_question_text_present is False, write the required disclosure message here. "
            "Otherwise empty string."
        )
    )
    structured_essay: str = Field(
        description=(
            "Multi-paragraph analytical synthesis in own words based on context. "
            "Quotes MUST be integrated seamlessly within the prose paragraphs. "
            "If comparing, structure point-by-point. Do not dump quotes at the end. "
            "Empty if is_question_text_present is False."
        )
    )
    used_source_indices: list[int] = Field(description="List of 'Source N' indices that were actually used. Empty if no answer.")
    cited_metadata: list[CitedMetadata] = Field(
        description=(
            "Structured metadata for each source index listed in used_source_indices. "
            "Populate ONLY from the [Source N] header lines — never from memory or inference."
        )
    )

class MathConceptBlock(BaseModel):
    """A single self-contained concept unit within a teaching response."""
    block_title: str = Field(
        description=(
            "A short heading for this block, taken from the book's section/heading if available. "
            "Examples: 'সংজ্ঞা', 'বৈশিষ্ট্য', 'পদ্ধতি', 'উদাহরণ ১', 'সমাধান'. "
            "In English: 'Definition', 'Properties', 'Method', 'Example 1', 'Solution'. "
            "Use the book's own language."
        )
    )
    block_type: str = Field(
        description=(
            "One of: 'definition' | 'property' | 'rule' | 'worked_example' | 'note'. "
            "Classify what kind of content this block contains."
        )
    )
    prose: str = Field(
        description=(
            "Plain explanatory text for this block — sentences and paragraphs only. "
            "Do NOT put any LaTeX or math expressions here. "
            "Put all math in the 'math_lines' field instead."
        )
    )
    math_lines: list[str] = Field(
        description=(
            "Each entry is ONE complete LaTeX math expression or equation. "
            "Write each expression WITHOUT outer $...$ — the renderer adds delimiters. "
            "Examples of valid entries: "
            r'"(a+b)^2 = a^2 + 2ab + b^2"'
            ", "
            r'"\begin{aligned} (a+b)^2 &= (a+b)(a+b) \\ &= a^2 + 2ab + b^2 \end{aligned}"'
            ". "
            "For a worked example, put each step as a separate entry in this list. "
            "Empty list if this block has no math."
        )
    )


class MathResponse(BaseModel):
    is_question_text_present: bool = Field(
        description=(
            "True if the context contains substantive content that can answer the query — "
            "this includes definitions, methods, worked examples, or full problem text. "
            "False ONLY if the context contains nothing but a bare answer-key entry "
            "(e.g. '১(i) = 12') with no explanatory content whatsoever."
        )
    )
    missing_question_fallback: str = Field(
        description=(
            "Populate ONLY when is_question_text_present is False. "
            "State what was found (the answer-key value) and explain that the full "
            "question text was not retrieved. Otherwise empty string."
        )
    )
    response_type: str = Field(
        description=(
            "One of:\n"
            "  'teaching'  — student asked to learn/understand a topic; "
            "               provide concept + method + worked example(s) together.\n"
            "  'definition' — student asked only what something is (short definition query).\n"
            "  'method'    — student asked how to do something (procedure only).\n"
            "  'solution'  — student asked to solve a specific numbered exercise problem.\n"
            "  ''          — leave empty when is_question_text_present is False."
        )
    )
    # ── Used for response_type = 'teaching' ──────────────────────────────────
    topic_title: str = Field(
        description=(
            "For 'teaching' type: the name of the topic being taught, "
            "as it appears in the book (e.g. the section heading). "
            "Empty for other types."
        )
    )
    concept_blocks: list[MathConceptBlock] = Field(
        description=(
            "For 'teaching' type: an ORDERED list of concept blocks that together "
            "form a complete lesson on the topic. "
            "The order must follow the book's presentation order: "
            "definition first, then properties/rules, then worked examples. "
            "Empty list for other response types."
        )
    )
    # ── Used for response_type = 'definition' ────────────────────────────────
    definition_or_concept: str = Field(
        description=(
            "For 'definition' type: the exact definition from the book, "
            "including full name, abbreviation, and any inline example. "
            "Empty for other types."
        )
    )
    # ── Used for response_type = 'method' or 'solution' ──────────────────────
    step_by_step_solution: list[str] = Field(
        description=(
            "For 'method' or 'solution' type: each step as a separate string, "
            "exactly as in the book. Empty for 'teaching' and 'definition' types, "
            "and when is_question_text_present is False."
        )
    )
    final_answer: str = Field(
        description=(
            "For 'solution' type: the final answer. "
            "For 'method' type: the general result or conclusion. "
            "Empty for 'teaching', 'definition', and when is_question_text_present is False."
        )
    )
    formulas_used: list[str] = Field(
        description=(
            "For 'method' or 'solution' type: exact formulas cited from the book. "
            "Use LaTeX. Empty list for 'teaching' (formulas go inside concept_blocks) "
            "and 'definition'."
        )
    )
    used_source_indices: list[int] = Field(
        description="Indices of the Source N passages actually used. Empty if no answer."
    )
    cited_metadata: list[CitedMetadata] = Field(
        description=(
            "Structured metadata for each source index listed in used_source_indices. "
            "Populate ONLY from the [Source N] header lines — never from memory or inference."
        )
    )


class MathAnswer(BaseModel):
    """Simplified math answer: a single clean Markdown solution.

    Replaces the older rigid teaching/method/solution buckets, which forced the
    model into a structure it often couldn't fit — producing question restatements
    or prose stuffed into math fields. Here the model writes one natural,
    fully-worked solution in Markdown (with $$ / $ LaTeX), which renders cleanly
    and, most importantly, actually answers the question.
    """
    is_question_text_present: bool = Field(
        description=(
            "True if the Context contains what is needed to answer the question. "
            "False if only a bare answer-key value is present, or the Context lacks "
            "the required information."
        )
    )
    missing_question_fallback: str = Field(
        description=(
            "Populate ONLY when is_question_text_present is False: politely state what "
            "was found and what was missing. Otherwise empty string."
        )
    )
    answer_markdown: str = Field(
        description=(
            "The complete, worked answer in clean Markdown. Solve/prove fully — do not "
            "restate the question. All math in LaTeX ($...$ inline, $$...$$ display). "
            "Never put prose inside $$. Empty string if is_question_text_present is False."
        )
    )
    used_source_indices: list[int] = Field(
        description="Indices of the Source N passages actually used. Empty if no answer."
    )
    cited_metadata: list[CitedMetadata] = Field(
        description=(
            "Structured metadata for each used source index. "
            "Populate ONLY from the [Source N] header lines — never from memory."
        )
    )


class _MathCheck(BaseModel):
    """Verdict from the post-generation math correctness checker."""
    verdict: str = Field(description="Exactly 'correct' or 'incorrect'.")
    problems: str = Field(
        description=(
            "If incorrect: a concise list of the specific wrong/unjustified steps or "
            "arithmetic errors. Empty string if correct."
        )
    )


_MATH_VERIFY_PROMPT = r"""
You are a meticulous mathematics checker. You are given a PROBLEM, the source
CONTEXT from a textbook, and a PROPOSED SOLUTION written by another teacher.

Check the PROPOSED SOLUTION rigorously:
- Is every logical/deductive step valid?
- Is every calculation / algebra / arithmetic correct?
- For a proof: does it actually establish the required result without circular or
  unjustified steps?
- Are the theorems/definitions applied correctly (consistent with the Context and
  standard mathematics)?

Do NOT rewrite the solution. Only judge it.
- If the solution is fully correct and complete, return verdict = "correct".
- If ANY step is wrong, unjustified, or the arithmetic is incorrect, return
  verdict = "incorrect" and briefly list the concrete problems.

Be strict but fair: applying a standard, correct mathematical step is fine even if
that exact step is not spelled out in the Context.
"""


class Generator:
    def __init__(self):
        from app.core.llm_client import llm_client
        self.client = llm_client
        self.model_name = settings.ANSWER_MODEL
        self.chunk_formatter = ChunkFormatter()

    async def _call_model(self, system_prompt: str, user_prompt: str, schema, max_tokens: int = 10000):
        """Single structured-output model call → parsed dict (with LaTeX-escape repair).

        Shared by the math self-verification / correction passes. Raises on
        empty/unparseable output so callers can fall back safely.
        """
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.1,
                max_output_tokens=max_tokens,
            ),
        )
        raw = response.text or ""
        if not raw.strip():
            raise ValueError("Empty response from model")
        candidate = response.candidates[0] if response.candidates else None
        finish_reason = str(candidate.finish_reason) if candidate else ""
        if "MAX_TOKENS" in finish_reason or "STOP" not in finish_reason:
            raw = _repair_truncated_json(raw)
        try:
            return json.loads(_fix_json_escapes(raw))
        except json.JSONDecodeError:
            return json.loads(raw)

    async def _verify_and_correct_math(
        self, query: str, context: str, answer_markdown: str,
        system_prompt: str, language: str,
    ) -> str:
        """Post-generation correctness pass for MATH answers only.

        Checks the proposed solution; if the checker flags concrete errors, makes
        ONE corrective regeneration incorporating the feedback. Best-effort: any
        failure (API error, parse error) returns the original answer unchanged, so
        this never breaks or blocks a response.
        """
        try:
            check_prompt = (
                f"=== PROBLEM ===\n{query}\n\n"
                f"=== CONTEXT ===\n{context}\n\n"
                f"=== PROPOSED SOLUTION ===\n{answer_markdown}\n"
            )
            check = await self._call_model(_MATH_VERIFY_PROMPT, check_prompt, _MathCheck, max_tokens=2000)
            verdict = str(check.get("verdict", "")).strip().lower()
            problems = str(check.get("problems", "")).strip()
            if verdict == "correct" or not problems:
                return answer_markdown

            logger.info(f"MathVerify: solution flagged incorrect → regenerating once. Issues: {problems[:300]}")
            correction_prompt = (
                f"=== SOURCE PASSAGES ===\n{context}\n=== END SOURCE PASSAGES ===\n\n"
                f"Student Query: {query}\n\n"
                f"A previous attempt at this solution had the following problems:\n{problems}\n\n"
                f"Produce a corrected, complete solution that fixes these problems. "
                f"Follow all the formatting rules."
            )
            fixed = await self._call_model(system_prompt, correction_prompt, MathAnswer)
            new_ans = _clean(fixed.get("answer_markdown", ""))
            return new_ans or answer_markdown
        except Exception as e:
            logger.warning(f"MathVerify skipped (error): {e}")
            return answer_markdown

    async def generate(self, query: str, language: str, chunks: list[dict], classification=None) -> GeneratorResult:
        if not chunks:
            return GeneratorResult(
                text=(
                    "দুঃখিত, আপনার প্রশ্নের উত্তর প্রদত্ত বইয়ের অংশে পাওয়া যায়নি।"
                    if language == "bn" else
                    "Sorry, the answer to your question was not found in the provided textbook references."
                ),
                is_question_text_present=False,
            )

        subject = classification.subject if classification else "general"
        q_type = classification.question_type if classification else "medium"

        if subject == "math":
            system_prompt = MATH_ANSWER_PROMPT_BN if language == "bn" else MATH_ANSWER_PROMPT_EN
            response_schema = MathAnswer
        else:
            system_prompt = SCHOLARLY_SYSTEM_PROMPT_BN if language == "bn" else SCHOLARLY_SYSTEM_PROMPT_EN
            if q_type == "basic":
                response_schema = BasicResponse
            elif q_type == "descriptive":
                response_schema = DescriptiveResponse
            else:
                response_schema = MediumResponse

        context = self.chunk_formatter.format_for_prompt(chunks)
        
        full_prompt = (
            f"=== SOURCE PASSAGES ===\n{context}\n=== END SOURCE PASSAGES ===\n\n"
            f"Student Query: {query}\n\n"
        )

        # Cap output tokens so the model cannot loop indefinitely.
        max_tokens = 10000

        try:
            response = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=full_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    temperature=0.1,
                    max_output_tokens=max_tokens,
                ),
            )

            # Check if the response was truncated before attempting to parse
            raw_text = response.text or ""
            candidate = response.candidates[0] if response.candidates else None
            finish_reason = str(candidate.finish_reason) if candidate else ""

            if not raw_text.strip():
                raise ValueError("Empty response from model")

            # If finish_reason is MAX_TOKENS the JSON may be cut off — attempt repair
            if "MAX_TOKENS" in finish_reason or "STOP" not in finish_reason:
                logger.warning(f"Generator: finish_reason={finish_reason}, attempting JSON repair")
                # Close any open structures so json.loads has a chance
                raw_text = _repair_truncated_json(raw_text)

            # Preserve LaTeX backslash commands through JSON parsing so any math
            # command renders (see _fix_json_escapes). Fall back to the raw text
            # if the repaired form somehow fails to parse.
            try:
                data = json.loads(_fix_json_escapes(raw_text))
            except json.JSONDecodeError:
                data = json.loads(raw_text)
            header = "Academic Helper — বোর্ড বই এক্সপার্ট টিচার" if language == "bn" else "Academic Helper — Board Books Expert Teacher"
            
            out = f"{header}\n\n"

            # Read the cross-schema flag present in all response types
            is_q_present = data.get("is_question_text_present", True)
            fallback_msg = _clean(data.get("missing_question_fallback", ""))

            # If question text is missing, emit only the disclosure message regardless of schema type
            if not is_q_present and fallback_msg:
                out += f"{fallback_msg}\n\n"
            else:
                # Parse and format based on schema
                if response_schema == MathAnswer:
                    answer_md = _clean(data.get("answer_markdown", ""))
                    # Correctness self-check (math only): verify the solution and, if
                    # concrete errors are flagged, regenerate once with the feedback.
                    if answer_md:
                        answer_md = await self._verify_and_correct_math(
                            query=query, context=context, answer_markdown=answer_md,
                            system_prompt=system_prompt, language=language,
                        )
                    # Ensure any \begin{...}\end{...} environment is $$-wrapped so
                    # the frontend routes it straight to KaTeX as one display block
                    # (bare, unwrapped environments break the line-by-line renderer).
                    answer_md = _wrap_latex(answer_md)
                    # Wrap bare inline LaTeX (formulas dropped into prose without
                    # $...$). Bengali-only: Bengali letters bound each run safely.
                    if language == "bn":
                        answer_md = _wrap_bare_inline_math(answer_md)
                    out += f"{answer_md}\n\n"

                elif response_schema == BasicResponse:
                    out += f"**{_clean(data.get('summary', ''))}**\n\n"
                    src = _clean(data.get('source_line', ''))
                    if src:
                        out += f"\"{src}\"\n\n"

                elif response_schema == MediumResponse:
                    out += f"{_clean(data.get('explanation', ''))}\n\n"
                    q = _clean(data.get('short_quote', ''))
                    if q:
                        out += f"**\"{q}\"**\n\n"

                elif response_schema == DescriptiveResponse:
                    out += f"{_clean(data.get('structured_essay', ''))}\n\n"

            # Restore any LaTeX command still mangled into control chars, drop
            # internal "Source N" citations, then collapse repeated blocks.
            out = _repair_latex_escapes(out)
            out = _strip_source_refs(out)
            out = _collapse_repetitions(out)

            if language == "bn":
                out = bn_digits(out)

            used_indices = data.get("used_source_indices", [])

            # --- Metadata Verification ---
            # Cross-check the LLM's cited_metadata against actual chunk metadata.
            # Covers hallucination case (A): LLM put a fake page in cited_metadata.
            from app.services.metadata_verifier import MetadataVerifier
            mv = MetadataVerifier()
            cited_list = data.get("cited_metadata", [])

            if cited_list:
                # verify_and_correct populates mv._hallucinated_pages as a side-effect.
                verified = mv.verify_and_correct(cited_list, chunks)
                ref_map = mv.build_verified_references(verified, used_indices, language)
            else:
                # Fallback: build reference map directly from chunk metadata (no LLM-cited data)
                logger.info("Generator: cited_metadata empty, falling back to chunk metadata for references.")
                ref_map = {}
                for idx, chunk in enumerate(chunks, 1):
                    if used_indices and idx not in used_indices:
                        continue
                    m = chunk.get("metadata", {})
                    name = m.get("book_name") or m.get("source_file") or ("অজ্ঞাত বই" if language == "bn" else "Unknown Book")
                    cls = m.get("class") or ""
                    chapter = m.get("section_title") or m.get("chapter") or ""
                    page = m.get("page_number") or m.get("page") or ""
                    key = (name, cls)
                    if key not in ref_map:
                        ref_map[key] = {"chapters": set(), "pages": set()}
                    if chapter:
                        ref_map[key]["chapters"].add(chapter)
                    if page:
                        ref_map[key]["pages"].add(page)

            # --- Scrub hallucinated page numbers from answer body (two passes) ---
            #
            # Pass 1 — case (A): LLM hallucinated in cited_metadata.page_number.
            #   verify_and_correct() already tracked those in mv._hallucinated_pages.
            #   scrub_text() removes those specific values from the answer body.
            if mv._hallucinated_pages:
                logger.warning(
                    f"Generator: scrubbing hallucinated page(s) {mv._hallucinated_pages} "
                    f"from answer body."
                )
                out = mv.scrub_unverified_page_mentions(out, chunks)

            # --- Build Reference Section from Verified Metadata ---
            if ref_map:
                label = "**রেফারেন্স:**" if language == "bn" else "**References:**"
                refs = []
                for (name, cls), info in ref_map.items():
                    cls_str = bn_digits(str(cls)) if language == "bn" else str(cls)
                    if cls_str.lower().startswith("class"):
                        cls_str = cls_str[5:].strip()

                    book_title = f"**{name}**"
                    if cls_str:
                        book_title += f" (Class {cls_str})"
                    refs.append(f"• {book_title}")

                    for chap in info.get("chapters", set()):
                        chap_str = bn_digits(str(chap)) if language == "bn" else str(chap)
                        chap_label = "অনুচ্ছেদ: " if language == "bn" else "Section: "
                        refs.append(f"  - {chap_label}{chap_str}")

                    for page in info.get("pages", set()):
                        page_str = bn_digits(str(page)) if language == "bn" else str(page)
                        page_label = "পৃষ্ঠা: " if language == "bn" else "Page: "
                        refs.append(f"  - {page_label}{page_str}")

                out += label + "\n" + "\n".join(refs)

            return GeneratorResult(
                text=out.strip(), is_question_text_present=is_q_present,
                hallucinated_count=len(mv._hallucinated_pages),
            )

        except Exception as e:
            logger.error(f"Generator error: {e}", exc_info=True)
            return GeneratorResult(
                text=(
                    "দুঃখিত, উত্তর জেনারেট করতে সমস্যা হয়েছে।"
                    if language == "bn" else
                    "Sorry, there was an error generating the response."
                ),
                is_question_text_present=True,
            )
