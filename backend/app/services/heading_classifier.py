"""
HeadingClassifier
=================
Uses the LLM, ONCE per book at ingest time, to decide which of a book's headings
are real structural titles (chapter/section) and which are noise (running
page-headers, boilerplate labels, front-matter). The result lets the Chunker
attach a meaningful section reference to each chunk instead of a stray label
like "সমাধান" or a repeated running-header like the bare subject name.

Design notes
------------
* No hardcoded keyword lists. The classification criteria live in the prompt and
  the LLM reasons from the actual set of headings, so it generalises to any
  future book, subject or language.
* Fully defensive: any failure (no headings, LLM error, malformed output) falls
  back to an empty noise set, i.e. the original "every heading is structural"
  behaviour. Ingestion must never break because of this step.
* Synchronous, because ingestion runs in a sync background task.
"""

import json
import logging

from pydantic import BaseModel, Field

from app.core.config import settings
from app.prompts.heading_classification_prompt import HEADING_CLASSIFICATION_PROMPT

logger = logging.getLogger("app.heading_classifier")


class _HeadingLabel(BaseModel):
    heading: str = Field(description="The heading text, copied EXACTLY as given in the input list.")
    label: str = Field(description="Either 'structural' or 'noise'.")


class _HeadingClassification(BaseModel):
    headings: list[_HeadingLabel] = Field(
        description="One entry for every input heading, in the same order."
    )


class _ChapterList(BaseModel):
    chapters: list[str] = Field(
        description="Only the main chapter/lesson titles (table-of-contents level), "
                    "copied EXACTLY from the input, in original order."
    )


class _SectionChapterAssignment(BaseModel):
    section_title: str = Field(description="The section title, copied EXACTLY as given in the input.")
    chapter: str = Field(
        description="The chapter this section belongs under — copied EXACTLY from the "
                    "provided chapter list, or '' if it genuinely belongs to none (e.g. "
                    "front-matter/preface content that precedes the first chapter)."
    )


class _SectionChapterVerification(BaseModel):
    assignments: list[_SectionChapterAssignment] = Field(
        description="One entry for every input (section_title, chapter) pair, in the same order."
    )


class _ChapterStart(BaseModel):
    title: str = Field(description="The missing chapter title, copied EXACTLY as given in the input list.")
    opening_snippet: str = Field(
        description="The first ~10-15 words of that chapter's own body content, copied VERBATIM "
                    "(character-for-character) from the supplied text — not a summary or paraphrase. "
                    "Empty string if this chapter's content genuinely isn't findable in the supplied text."
    )


class _ChapterStarts(BaseModel):
    starts: list[_ChapterStart] = Field(
        description="One entry for every title in the input list, in the same order."
    )


class HeadingClassifier:
    def __init__(self):
        from app.core.llm_client import llm_client
        from google.genai import types

        self.client = llm_client
        self._types = types
        self.model_name = settings.GENERATION_MODEL

    def _generate(self, *, contents, system_instruction, response_schema, retries: int = 4):
        """
        Shared call path for every classification method here, with backoff
        retry on transient errors (Gemini 503/"high demand" is common enough in
        practice that a single failed attempt should never be treated as "no
        signal" — these ingest-time calls aren't latency-sensitive, so it's
        worth waiting a few times before falling back).
        """
        import time
        last_err = None
        for attempt in range(retries):
            try:
                return self.client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=self._types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=0.0,
                    ),
                )
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < retries - 1:
                    wait = 5 * (2 ** attempt)
                    logger.warning(f"HeadingClassifier call failed (attempt {attempt + 1}/{retries}): {e}; retrying in {wait}s.")
                    time.sleep(wait)
        raise last_err

    def noise_titles(self, headings: list[str]) -> set[str]:
        """
        Return the subset of `headings` classified as non-structural (noise).

        On any problem this returns an empty set so the caller behaves exactly
        as it did before classification existed.
        """
        # Nothing to do for a trivially small book.
        if not headings or len(headings) < 2:
            return set()

        payload = "\n".join(f"{i + 1}. {h}" for i, h in enumerate(headings))
        prompt = f"HEADINGS ({len(headings)} total):\n{payload}"

        try:
            response = self._generate(
                contents=prompt,
                system_instruction=HEADING_CLASSIFICATION_PROMPT,
                response_schema=_HeadingClassification,
            )
            raw = response.text or ""
            if not raw.strip():
                logger.warning("HeadingClassifier: empty LLM response; treating all headings as structural.")
                return set()

            data = json.loads(raw)
            # Only trust labels for headings that actually exist in the input,
            # so a hallucinated/renamed heading can never suppress a real one.
            valid = set(headings)
            noise = {
                entry["heading"]
                for entry in data.get("headings", [])
                if entry.get("heading") in valid and str(entry.get("label", "")).strip().lower() == "noise"
            }
            logger.info(
                f"HeadingClassifier: {len(noise)}/{len(headings)} headings classified as noise."
            )
            return noise
        except Exception as e:
            logger.error(f"HeadingClassifier error: {e}. Treating all headings as structural.", exc_info=True)
            return set()

    def chapter_titles(self, headings: list[str]) -> list[str]:
        """
        Return ONLY the main chapter/lesson titles (a clean table-of-contents),
        in order — dropping sub-sections, exercises, sample-question headings,
        author names, front-matter and running headers. Used for the reading TOC
        and the exam chapter picker (which should be short, not every subsection).

        Falls back to all headings on any error.
        """
        if not headings:
            return []
        if len(headings) < 2:
            return list(headings)

        payload = "\n".join(f"{i + 1}. {h}" for i, h in enumerate(headings))
        sys_prompt = (
            "You are given the ordered list of every heading from ONE textbook "
            "(converted from PDF, so it mixes real chapters with lots of noise). "
            "Return ONLY the MAIN chapter / lesson titles — exactly the short list a "
            "student sees in the table of contents (the top-level units). Reason from "
            "STRUCTURE and PATTERN, not a fixed vocabulary — it must work for any "
            "language and subject.\n\n"
            "Rules:\n"
            "1. A chapter title is a TOP-LEVEL unit. A heading that BEGINS with a "
            "multi-part section number — e.g. '1.2 ...', '১.২ ...', '৩-৬ ...', "
            "'2.10 ...' — is a SUB-section, NOT a chapter. Exclude all of these.\n"
            "2. Many books mark a chapter with an ordinal + a generic 'chapter/lesson' "
            "word on ONE heading (e.g. 'প্রথম অধ্যায়', 'দ্বিতীয় অধ্যায়', 'Chapter 1', "
            "'Unit 2') and put the actual chapter NAME on the very NEXT heading. In that "
            "case return the chapter NAME (the content title), NOT the bare ordinal "
            "marker. If a chapter has only the ordinal marker and no separate name "
            "heading, return the marker itself.\n"
            "3. EXCLUDE: exercises (e.g. অনুশীলনী, Exercise), sample/model/MCQ/creative/"
            "short-answer question sections (নমুনা প্রশ্ন, বহুনির্বাচনী, সৃজনশীল, "
            "সংক্ষিপ্ত উত্তর), answer keys (উত্তরমালা), author/person by-lines, the book "
            "title, the table-of-contents heading (সূচিপত্র), front-matter (publisher, "
            "edition, copyright), running page-headers, learning-objective lines "
            "('অধ্যায় শেষে শিক্ষার্থীরা...'), and generic recurring labels "
            "(solution/activity/note/লক্ষ্য করি/কাজ/সমাধান).\n\n"
            "Copy each returned title EXACTLY as it appears in the input, and keep the "
            "original order. The result should be a clean, short chapter list (typically "
            "5–20 items for one book), never every heading."
        )
        try:
            response = self._generate(
                contents=f"HEADINGS ({len(headings)} total):\n{payload}",
                system_instruction=sys_prompt,
                response_schema=_ChapterList,
            )
            raw = response.text or ""
            if not raw.strip():
                return list(headings)
            data = json.loads(raw)
            valid = set(headings)
            # Keep only real headings (no hallucinations), preserve input order.
            chosen = {c for c in data.get("chapters", []) if c in valid}
            result = [h for h in headings if h in chosen]
            logger.info(f"HeadingClassifier: {len(result)}/{len(headings)} headings kept as chapters.")
            return result or list(headings)
        except Exception as e:  # noqa: BLE001
            logger.error(f"chapter_titles error: {e}; using all headings.", exc_info=True)
            return list(headings)

    def verify_chapter_assignments(
        self, section_to_chapter: dict[str, str], chapters: list[str]
    ) -> dict[str, str]:
        """
        Post-chunking verification pass: the Chunker deterministically tags every
        chunk's section with the nearest preceding canonical chapter heading it
        walked past (see Chunker.chunk_book). That's exact for well-behaved books,
        but can misfire in edge cases — e.g. content that appears before the first
        recognised chapter heading, or a section whose chapter came back empty.
        This asks the LLM to review the actual (section_title -> chapter) pairs
        that were produced and correct any that look structurally wrong, using
        ONLY the canonical chapter list (never inventing a new chapter name).

        Returns a possibly-corrected copy of `section_to_chapter`. On any error,
        or if there's nothing to review, returns the input unchanged — ingestion
        must never fail or block on this step.
        """
        if not section_to_chapter or not chapters:
            return section_to_chapter

        chapters_payload = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(chapters))
        pairs_payload = "\n".join(
            f"{i + 1}. section=\"{s}\" -> chapter=\"{c}\""
            for i, (s, c) in enumerate(section_to_chapter.items())
        )
        sys_prompt = (
            "You are given the canonical, ordered chapter list of ONE textbook, and a "
            "list of (section_title -> chapter) assignments that were computed "
            "automatically (each section was tagged with the nearest chapter heading "
            "that preceded it in the document).\n\n"
            "Review each assignment. Most will already be correct — leave those as-is. "
            "Fix an assignment ONLY if it is structurally wrong, for example:\n"
            "- The section is front-matter/preface/table-of-contents content that comes "
            "BEFORE the first real chapter — its chapter should be '' (empty), not the "
            "first chapter.\n"
            "- The chapter value is empty but the section title itself IS one of the "
            "canonical chapters, or is clearly a sub-section of a specific chapter you "
            "can identify from its title/number (e.g. '2.3 ...' belongs under chapter 2).\n\n"
            "Never invent a chapter name that is not in the canonical list — the only "
            "valid `chapter` values are entries copied EXACTLY from that list, or ''. "
            "Copy `section_title` EXACTLY as given. Return one entry per input pair, in "
            "the same order."
        )
        prompt = (
            f"CANONICAL CHAPTERS ({len(chapters)} total):\n{chapters_payload}\n\n"
            f"AUTOMATIC ASSIGNMENTS TO REVIEW ({len(section_to_chapter)} total):\n{pairs_payload}"
        )
        try:
            response = self._generate(
                contents=prompt,
                system_instruction=sys_prompt,
                response_schema=_SectionChapterVerification,
            )
            raw = response.text or ""
            if not raw.strip():
                return section_to_chapter

            data = json.loads(raw)
            valid_sections = set(section_to_chapter.keys())
            valid_chapters = set(chapters)
            corrected = dict(section_to_chapter)
            changed = 0
            for entry in data.get("assignments", []):
                section = entry.get("section_title")
                chapter = entry.get("chapter", "")
                if section not in valid_sections:
                    continue  # never trust a hallucinated section name
                if chapter and chapter not in valid_chapters:
                    continue  # never trust an invented chapter name
                if corrected.get(section) != chapter:
                    changed += 1
                corrected[section] = chapter
            logger.info(f"HeadingClassifier: verification changed {changed}/{len(section_to_chapter)} chapter assignments.")
            return corrected
        except Exception as e:  # noqa: BLE001
            logger.error(f"verify_chapter_assignments error: {e}; keeping automatic assignments.", exc_info=True)
            return section_to_chapter

    def locate_missing_chapter_starts(self, window_text: str, missing_titles: list[str]) -> dict[str, str]:
        """
        Last-resort recovery for a TOC chapter whose heading AND title text were
        both dropped from the body by the PDF->Markdown conversion (so there's no
        literal string to search for — see toc_repair.py strategies 1/2, which
        handle the more common heading-only-dropped case).

        Given the bounded slice of the document between the nearest chapters
        that ARE resolved on either side, and the ordered list of titles known
        (from the TOC) to be missing somewhere inside that slice, ask the LLM to
        read the actual narrative and identify where each chapter's own content
        begins, returning a verbatim opening snippet the caller can search for
        and promote to a heading. Returns {} on any failure — never invents a
        heading position without a verbatim, locatable snippet.
        """
        if not window_text.strip() or not missing_titles:
            return {}

        titles_payload = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(missing_titles))
        sys_prompt = (
            "You are given a slice of ONE textbook's body text, converted from a PDF. "
            "Some chapter headings were lost in the conversion, but their content is "
            "still present as plain, unmarked narrative text. You are also given the "
            "ordered list of chapter titles (from the book's own table of contents) "
            "whose content should appear SOMEWHERE in this slice, in this order.\n\n"
            "For each title, find where that chapter's own content actually begins in "
            "the text (it will read as a natural start — often right after an image "
            "reference or the end of the previous chapter's exercises/glossary — "
            "reason from the actual content and topic shift, not from any keyword). "
            "Copy the first 10-15 words of that starting point VERBATIM, exactly as "
            "they appear in the text (same spelling, spacing, punctuation) — this will "
            "be used to locate the exact position by string search, so it MUST be an "
            "exact substring of the supplied text. If you cannot confidently find a "
            "given chapter's content in this slice, return an empty opening_snippet for "
            "it rather than guessing."
        )
        prompt = (
            f"MISSING CHAPTER TITLES, in order ({len(missing_titles)} total):\n{titles_payload}\n\n"
            f"TEXT SLICE:\n{window_text}"
        )
        try:
            response = self._generate(
                contents=prompt,
                system_instruction=sys_prompt,
                response_schema=_ChapterStarts,
            )
            raw = response.text or ""
            if not raw.strip():
                return {}
            data = json.loads(raw)
            valid_titles = set(missing_titles)
            result = {}
            for entry in data.get("starts", []):
                title = entry.get("title")
                snippet = (entry.get("opening_snippet") or "").strip()
                if title not in valid_titles or not snippet:
                    continue
                if snippet in window_text:  # must be a real, locatable substring
                    result[title] = snippet
            logger.info(f"HeadingClassifier: located {len(result)}/{len(missing_titles)} missing chapter starts.")
            return result
        except Exception as e:  # noqa: BLE001
            logger.error(f"locate_missing_chapter_starts error: {e}.", exc_info=True)
            return {}
