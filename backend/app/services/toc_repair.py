"""
TOC-driven heading repair
=========================
PDF→Markdown conversion sometimes drops a chapter's own '#' heading line while
leaving everything else intact — including the book's own সূচিপত্র/Contents
table, which still lists the chapter by name. When that happens, extract_headings()
never sees the chapter at all, so it silently vanishes from the chapter list AND
its body text gets mis-attributed to the PRECEDING chapter's metadata during
chunking.

This module cross-checks the heading list against the book's own table of
contents (if it has one) and, for any TOC entry with no matching body heading,
locates the first line where that title's text actually appears verbatim in
the body (outside the TOC block itself) and promotes it to a '#' heading —
before any other ingestion step runs. Fully generic: no per-book keyword list,
just "does this exact string, copied from the book's own TOC, appear as a line
in the body".
"""
import logging
import re

from app.services.chunker import clean_heading_title, extract_headings

logger = logging.getLogger("app.toc_repair")

# A TOC section is a heading whose title, once cleaned, looks like "Contents"
# in Bengali or English — reasoned generically from the word itself, not a
# fixed per-book list.
_TOC_HEADING_RE = re.compile(r'(সূচিপত্র|সূচী|সূচি|contents?)', re.IGNORECASE)

# Markdown table row: leading '|', at least one more '|' before the end.
_TABLE_ROW_RE = re.compile(r'^\s*\|(.+)\|\s*$')
_SEPARATOR_CELL_RE = re.compile(r'^:?-{2,}:?$')


# A cell that is PURELY digits (Bengali or English) — a chapter serial number
# ("১", "২", ...), never an actual title. Used to pick the right column
# generically: some books' TOC tables lead with a serial-number column
# ("অধ্যায় | শিরোনাম | পৃষ্ঠা") before the title column, others put the title
# first ("বিষয় | লেখক | পৃষ্ঠা") — no fixed column position works for both, but
# "is this column just a counting sequence" does, for any book/language.
_PURE_NUMBER_CELL_RE = re.compile(r'^[0-9০-৯]+$')


def extract_toc_titles(text: str) -> list[str]:
    """
    Return the ordered list of titles found in the book's own table-of-contents
    markdown table, if the book has one. Picks whichever column actually holds
    the titles — generically, by skipping any column that's just a serial-number
    sequence (see _PURE_NUMBER_CELL_RE) — rather than assuming column 0.
    Empty if not found or unparseable — TOC cross-checking is a best-effort
    bonus, never required.
    """
    lines = text.split('\n')
    toc_start = None
    for i, line in enumerate(lines):
        m = re.match(r'^(#{1,6})\s+(.*\S)\s*$', line)
        if m and _TOC_HEADING_RE.search(clean_heading_title(line)):
            toc_start = i + 1
            break
    if toc_start is None:
        return []

    rows: list[list[str]] = []
    seen_header_row = False
    for line in lines[toc_start:]:
        stripped = line.strip()
        if not stripped:
            if rows:  # blank line after we've collected rows -> table ended
                break
            continue
        row = _TABLE_ROW_RE.match(line)
        if not row:
            break  # first non-table line after the TOC heading ends the block
        cells = [c.strip() for c in row.group(1).split('|')]
        if not cells or not cells[0]:
            continue
        if all(_SEPARATOR_CELL_RE.match(c) for c in cells):
            continue  # the "| --- | --- |" separator row
        if not seen_header_row:
            # First real row is the column header (e.g. "বিষয় | লেখক | পৃষ্ঠা").
            seen_header_row = True
            continue
        rows.append(cells)
    if not rows:
        return []

    num_cols = max(len(r) for r in rows)

    # Primary signal: which column's values actually match the book's OWN body
    # headings? The real title column will (that's the whole point of a TOC —
    # it lists the same titles that appear as '#' headings in the body); a
    # serial-number/chapter-index column won't, regardless of whether the
    # numbering is digits ("১, ২, ৩") or ordinal words ("প্রথম, দ্বিতীয়, ...") —
    # this needs no ordinal-word list in any language, it's purely data-driven.
    body_headings = set(extract_headings(text))
    best_col, best_score = 0, -1
    for col in range(num_cols):
        values = [r[col] for r in rows if col < len(r) and r[col]]
        score = sum(1 for v in values if v in body_headings)
        if score > best_score:
            best_col, best_score = col, score

    if best_score > 0:
        title_col = best_col
    else:
        # Fallback (e.g. headings unavailable/mismatched): skip any column
        # that's purely a digit sequence, take the first non-numeric one.
        title_col = 0
        for col in range(num_cols):
            values = [r[col] for r in rows if col < len(r) and r[col]]
            if values and all(_PURE_NUMBER_CELL_RE.match(v) for v in values):
                continue
            title_col = col
            break

    return [r[title_col] for r in rows if title_col < len(r) and r[title_col]]


def _resolve_run(lines: list[str], run_titles: list[str], window_start: int, window_end: int,
                  classifier, missing_set: set[str]) -> None:
    """
    Ask the LLM to locate each of `run_titles` inside lines[window_start:window_end],
    then insert a '#' heading for every one it could confidently place. Mutates
    `lines` in place (inserting from the bottom of the window up, so earlier
    insertions within this same run never invalidate later ones) and removes
    resolved titles from `missing_set`.
    """
    window_start = max(0, window_start)
    window_end = min(len(lines), window_end)
    if window_start >= window_end:
        return
    window_text = "\n".join(lines[window_start:window_end])

    starts = classifier.locate_missing_chapter_starts(window_text, run_titles)
    if not starts:
        return

    # Map each snippet to an absolute line index, then insert bottom-up.
    placements = []  # (absolute_line_index, title)
    for title, snippet in starts.items():
        offset = window_text.find(snippet)
        if offset < 0:
            continue
        rel_line = window_text.count("\n", 0, offset)
        placements.append((window_start + rel_line, title))

    for abs_line, title in sorted(placements, reverse=True):
        lines.insert(abs_line, f"# {title}")
        missing_set.discard(title)


def repair_missing_toc_headings(text: str, classifier=None) -> str:
    """
    For every TOC entry that has no corresponding body heading, try three
    generic repairs — no per-book keyword list, always driven by the book's
    own TOC:

    1. Split-heading merge: the conversion sometimes keeps a chapter's title as
       TWO adjacent headings (e.g. a genre label '# নাটিকা' immediately followed
       by '## অমল ও দইওয়ালা') instead of one. If two consecutive body headings,
       joined with a space, exactly equal a missing TOC title, merge them into
       one '#' heading carrying the full title.
    2. Dropped heading: the conversion sometimes drops a chapter's heading line
       entirely while its body text survives untouched. Find the first line in
       the body (after the TOC block) whose text starts with the missing TOC
       title and promote it to a '#' heading.
    3. Vanished title (LLM-assisted): sometimes the title text is gone from the
       body too — no string to search for at all — while the chapter's actual
       narrative content is still there, unmarked. For whatever's still missing
       after 1 & 2, ask an LLM (HeadingClassifier.locate_missing_chapter_starts)
       to read the bounded slice of text between the nearest chapters that ARE
       resolved on either side and identify, from the actual content and topic
       shift, where each remaining chapter's content begins — returning a
       verbatim snippet we then locate and promote. `classifier` is lazily
       constructed if not passed in.

    Returns the text unchanged if there's no TOC, nothing is missing, or
    nothing matches — ingestion must never break because of this step.
    """
    try:
        toc_titles = extract_toc_titles(text)
        if not toc_titles:
            return text

        existing_headings = set(extract_headings(text))
        missing = [t for t in toc_titles if t and t not in existing_headings]
        if not missing:
            return text

        lines = text.split('\n')
        _heading_re = re.compile(r'^#{1,6}\s+')

        # Locate the TOC block so neither repair ever touches/matches inside it.
        search_from = 0
        for i, line in enumerate(lines):
            if _heading_re.match(line) and _TOC_HEADING_RE.search(clean_heading_title(line)):
                search_from = i + 1
                break

        missing_set = set(missing)

        # --- Strategy 1: merge a split heading pair -------------------------
        heading_positions = [i for i in range(search_from, len(lines)) if _heading_re.match(lines[i])]
        merged_away = set()  # indices whose heading line got absorbed into the previous one
        for pos in range(len(heading_positions) - 1):
            i1, i2 = heading_positions[pos], heading_positions[pos + 1]
            if i1 in merged_away:
                continue
            t1 = clean_heading_title(lines[i1])
            t2 = clean_heading_title(lines[i2])
            combined = f"{t1} {t2}"
            if combined in missing_set:
                lines[i1] = f"# {combined}"
                lines[i2] = ""  # drop the now-absorbed heading line
                merged_away.add(i2)
                missing_set.discard(combined)

        # --- Strategy 2: promote a dropped heading's surviving body text ----
        i = search_from
        while i < len(lines) and missing_set:
            if i not in merged_away:
                stripped = lines[i].strip()
                for title in list(missing_set):
                    if stripped == title or stripped.startswith(title):
                        lines[i] = f"# {title}"
                        missing_set.discard(title)
                        break
            i += 1

        # --- Strategy 3: LLM locates a vanished title's content by topic shift ---
        if missing_set:
            if classifier is None:
                from app.services.heading_classifier import HeadingClassifier
                classifier = HeadingClassifier()

            # Position of every TOC title that IS resolved at this point, so we
            # can bound each still-missing title's search window between its
            # nearest resolved neighbours (in TOC order).
            resolved_line = {}
            for idx in range(search_from, len(lines)):
                if idx in merged_away or not _heading_re.match(lines[idx]):
                    continue
                cleaned = clean_heading_title(lines[idx])
                if cleaned in toc_titles and cleaned not in missing_set:
                    resolved_line.setdefault(cleaned, idx)

            # Walk the TOC in order, grouping consecutive still-missing titles
            # into runs bounded by resolved anchors on each side.
            runs = []  # list of (run_titles, window_start, window_end)
            run: list[str] = []
            window_start = search_from
            for title in toc_titles:
                if title in missing_set:
                    run.append(title)
                    continue
                if run:
                    runs.append((run, window_start, resolved_line.get(title, len(lines))))
                    run = []
                window_start = resolved_line.get(title, window_start)
            if run:
                runs.append((run, window_start, len(lines)))

            # Process LAST-in-document run first: inserting heading lines shifts
            # every later line index, so resolving back-to-front means earlier
            # (still-queued) runs' window bounds are never invalidated.
            for run_titles, w_start, w_end in reversed(runs):
                _resolve_run(lines, run_titles, w_start, w_end, classifier, missing_set)

        if missing_set:
            # Couldn't recover these — most likely the title text was dropped
            # from the body entirely (not just the heading markup), so there's
            # no textual anchor left to promote. No safe way to guess the
            # split point automatically; surfacing it here is the best we can
            # do so a human can review and patch the source book if needed.
            logger.warning(
                f"TOC cross-check: {len(missing_set)}/{len(toc_titles)} chapter(s) "
                f"listed in the table of contents have no heading in the body and "
                f"could not be auto-repaired: {sorted(missing_set)}"
            )
        if len(missing_set) < len(missing):
            text = '\n'.join(lines)
        return text
    except Exception:  # noqa: BLE001 — never fail ingestion over this
        return text
