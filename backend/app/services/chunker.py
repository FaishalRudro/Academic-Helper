import difflib
import re

# ATX markdown heading: 1-6 '#' followed by whitespace and title text.
_HEADING_RE = re.compile(r'^(#{1,6})\s+(.*\S)\s*$')

# When a chapter list comes from the book's own TOC table, a body heading can
# differ from the TOC's spelling by a stray typo (e.g. a missing conjunct) —
# same chapter, not a byte-identical string. A high-similarity fuzzy match
# (not a keyword list) reconciles the two so chunk tagging doesn't silently
# stop tracking that chapter.
_CHAPTER_FUZZY_CUTOFF = 0.85


def clean_heading_title(raw: str) -> str:
    """Normalise a heading line/text into a tidy title.

    Strips the leading '#' markers, surrounding bold markers, a trailing colon
    and surrounding brackets. Used both when extracting headings for
    classification and when assigning a section title, so the two always agree
    on the exact same string (important for matching against the noise set).
    """
    title = raw.lstrip('#').strip()
    title = title.strip('*').strip()
    title = re.sub(r'\s*[:：]\s*$', '', title)           # trailing colon
    title = re.sub(r'^\[(.*)\]$', r'\1', title).strip()   # surrounding [ ]
    return title


def extract_headings(text: str) -> list[str]:
    """Return the ordered, de-duplicated list of cleaned heading titles.

    Headings inside fenced code / display-math blocks are ignored so that a
    stray '#' inside math is never mistaken for a heading.
    """
    seen = set()
    headings = []
    in_block = False
    for line in text.split('\n'):
        if line.startswith('```') or line.startswith('$$'):
            in_block = not in_block
            continue
        if in_block:
            continue
        if _HEADING_RE.match(line):
            title = clean_heading_title(line)
            if title and title not in seen:
                seen.add(title)
                headings.append(title)
    return headings


class Chunker:
    def __init__(self, chunk_size=350, chunk_overlap=80):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_book(self, book_dict: dict, noise_titles: set | None = None, chapters: list[str] | None = None) -> list[dict]:
        text = book_dict.get("book_full_text", "").strip()
        book_id = book_dict.get("book_id")
        book_name = book_dict.get("book_name")
        class_name = book_dict.get("class")

        # NOTE: page_number is intentionally never stored in chunk metadata.
        # There is no reliable per-chunk page source at ingest time, and using
        # a table-of-contents mapping would produce misleading page references.
        # The MetadataVerifier in the generation pipeline enforces this at query
        # time by scrubbing any page mentions the LLM fabricates.

        if not text:
            return []

        # `noise_titles` is the set of heading titles the HeadingClassifier judged
        # to be NON-structural (running page-headers, boilerplate labels,
        # front-matter). Such headings must not become a section reference, so
        # they neither start a new section nor change the current title — the
        # section keeps the nearest real (structural) heading. When None (e.g.
        # classification unavailable), every heading is treated as structural,
        # preserving the original behaviour.
        noise_titles = noise_titles or set()

        # `chapters` is the canonical, LLM-derived table of contents (see
        # HeadingClassifier.chapter_titles), computed once before chunking. As we
        # walk the document below, whenever we pass one of these exact titles we
        # remember it as the "current chapter" — every following section keeps it
        # until the next chapter heading. This is exact by construction (the same
        # document walk that finds section_title), so no extra LLM call is needed
        # for the assignment itself. The ingestor still runs a separate LLM
        # verification pass afterward over the resulting (section_title -> chapter)
        # pairs to catch anything structurally odd (e.g. pre-chapter content).
        chapters_list = list(chapters or [])
        chapters_set = set(chapters_list)
        _fuzzy_cache: dict[str, str | None] = {}

        def _resolve_chapter(title: str) -> str | None:
            if title in chapters_set:
                return title
            if title in _fuzzy_cache:
                return _fuzzy_cache[title]
            match = difflib.get_close_matches(title, chapters_list, n=1, cutoff=_CHAPTER_FUZZY_CUTOFF)
            resolved = match[0] if match else None
            _fuzzy_cache[title] = resolved
            return resolved

        # Split text by markdown headings (#, ##, ###, etc.)
        lines = text.split('\n')
        sections = []
        current_section_title = "Introduction"
        current_chapter = ""
        current_section_text = []

        # A simple flag to avoid splitting inside math block or code block
        in_block = False

        for line in lines:
            if line.startswith('```') or line.startswith('$$'):
                in_block = not in_block

            is_heading = bool(_HEADING_RE.match(line)) and not in_block
            if is_heading:
                title = clean_heading_title(line)
                if title and title not in noise_titles:
                    # Real structural heading → start a new section.
                    if current_section_text:
                        sections.append({
                            "title": current_section_title,
                            "chapter": current_chapter,
                            "text": "\n".join(current_section_text)
                        })
                        current_section_text = []
                    current_section_title = title
                    resolved_chapter = _resolve_chapter(title)
                    if resolved_chapter:
                        current_chapter = resolved_chapter
            current_section_text.append(line)

        if current_section_text:
            sections.append({
                "title": current_section_title,
                "chapter": current_chapter,
                "text": "\n".join(current_section_text)
            })

        chunks = []
        seq = 0

        # Paragraph-based chunking that tries to avoid splitting sentences or equations
        for sec in sections:
            sec_text = sec["text"].strip()
            sec_title = sec["title"]
            sec_chapter = sec["chapter"]

            if not sec_text:
                continue

            paragraphs = re.split(r'\n\s*\n', sec_text)

            current_chunk_paragraphs = []
            current_word_count = 0

            for para in paragraphs:
                para_word_count = len(para.split())

                # If a single paragraph is too large, we just have to add it
                # (splitting further risks breaking math or mid-sentence context)
                if current_word_count + para_word_count > self.chunk_size and current_chunk_paragraphs:
                    chunk_text = "\n\n".join(current_chunk_paragraphs)
                    chunks.append({
                        "text": chunk_text.strip(),
                        "metadata": {
                            "book_id": book_id,
                            "book_name": book_name,
                            "class": class_name,
                            "section_title": sec_title,
                            "chapter": sec_chapter,
                            "chunk_seq": seq,
                            "word_count": len(chunk_text.split()),
                            # page_number is deliberately omitted — see note above.
                        }
                    })
                    seq += 1

                    # Overlap handling (simplistic: keep the last paragraph if possible)
                    overlap_words = len(current_chunk_paragraphs[-1].split())
                    if overlap_words <= self.chunk_overlap:
                        current_chunk_paragraphs = [current_chunk_paragraphs[-1]]
                        current_word_count = overlap_words
                    else:
                        current_chunk_paragraphs = []
                        current_word_count = 0

                current_chunk_paragraphs.append(para)
                current_word_count += para_word_count

            if current_chunk_paragraphs:
                chunk_text = "\n\n".join(current_chunk_paragraphs)
                chunks.append({
                    "text": chunk_text.strip(),
                    "metadata": {
                        "book_id": book_id,
                        "book_name": book_name,
                        "class": class_name,
                        "section_title": sec_title,
                        "chapter": sec_chapter,
                        "chunk_seq": seq,
                        "word_count": len(chunk_text.split()),
                        # page_number is deliberately omitted — see note above.
                    }
                })
                seq += 1

        return chunks
