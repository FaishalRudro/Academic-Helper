"""
MetadataVerifier
================
Algorithmically cross-checks the metadata cited by the LLM (via CitedMetadata schema)
against the actual metadata of the retrieved source chunks.

Why this is needed
------------------
Even with strict schema constraints, LLMs can still hallucinate page numbers in TWO ways:
  (A) Inside cited_metadata[].page_number → caught by verify_and_correct() / scrub_text()
  (B) Directly in the free-text answer body (explanation, essay, summary…)
      without going through the schema field at all
      → caught by scrub_unverified_page_mentions()

This verifier acts as a deterministic safety net AFTER generation:

1. verify_and_correct(): cross-checks each CitedMetadata entry against chunk metadata.
   Fabricated page values are cleared and tracked in _hallucinated_pages.
2. scrub_text(): removes tracked hallucinated values from free text (covers case A).
3. scrub_unverified_page_mentions(): scans ALL page references in the answer text and
   removes any whose digits do not appear in any chunk's real metadata (covers case B).

This means: if no chunk has a page_number, the final output will never contain a page
reference — regardless of where the LLM put it.
"""

import re
import logging
from typing import Optional

logger = logging.getLogger("app.metadata_verifier")

_EN_TO_BN_DIGIT = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


class MetadataVerifier:
    """
    Verifies and corrects LLM-cited metadata against actual chunk metadata.
    All checks are purely algorithmic (no LLM calls).

    After calling verify_and_correct(), the instance tracks all hallucinated
    values so that scrub_text() can remove them from the generated answer body.
    """

    def __init__(self) -> None:
        # Populated by verify_and_correct(); consumed by scrub_text().
        self._hallucinated_pages: set[str] = set()

    def verify_and_correct(
        self,
        cited_metadata_list: list[dict],
        chunks: list[dict],
    ) -> list[dict]:
        """
        Cross-check each CitedMetadata entry against the corresponding chunk.

        Parameters
        ----------
        cited_metadata_list : list of dicts with keys:
            source_index, book_name, class_name, section_title, page_number, author
        chunks : list of retrieved chunk dicts (0-indexed), each with:
            chunk["metadata"] containing book_name, class, section_title, page_number, etc.

        Returns
        -------
        List of verified (and corrected) metadata dicts, ready to use for
        building the reference section.

        Side-effect
        -----------
        Populates self._hallucinated_pages with every page value the LLM invented
        that had no corresponding entry in chunk metadata.  Call scrub_text() afterwards
        to strip those values from the free-text answer body.
        """
        # Reset per-call so the instance can be reused safely.
        self._hallucinated_pages = set()

        if not cited_metadata_list:
            return []

        verified = []
        for cited in cited_metadata_list:
            source_idx = cited.get("source_index")
            # Convert 1-based source index to 0-based chunk index
            chunk_idx = (source_idx - 1) if source_idx else None

            if chunk_idx is None or chunk_idx < 0 or chunk_idx >= len(chunks):
                logger.warning(
                    f"MetadataVerifier: cited source_index={source_idx} out of range "
                    f"(chunks len={len(chunks)}). Skipping."
                )
                continue

            actual_meta = chunks[chunk_idx].get("metadata", {})
            corrected = self._correct_entry(cited, actual_meta, source_idx)
            verified.append(corrected)

        return verified

    def _correct_entry(
        self,
        cited: dict,
        actual: dict,
        source_index: int,
    ) -> dict:
        """
        Compare one CitedMetadata entry against actual chunk metadata.
        Clears any field the LLM fabricated that isn't in the actual chunk.
        """
        corrected = {
            "source_index": source_index,
            "book_name": "",
            "class_name": "",
            "section_title": "",
            "page_number": "",
            "author": "",
        }

        # --- book_name ---
        actual_book = actual.get("book_name") or actual.get("book_title") or actual.get("source_file") or ""
        cited_book = cited.get("book_name", "")
        if actual_book:
            # Always trust actual over LLM (LLM may slightly rephrase; use actual)
            corrected["book_name"] = actual_book
            if cited_book and cited_book.strip() != actual_book.strip():
                logger.info(
                    f"MetadataVerifier [src {source_index}]: book_name corrected "
                    f"'{cited_book}' → '{actual_book}'"
                )
        else:
            corrected["book_name"] = cited_book  # fallback to LLM if actual has nothing

        # --- class_name ---
        actual_class = actual.get("class") or ""
        corrected["class_name"] = actual_class  # always use actual

        # --- section_title ---
        actual_section = actual.get("section_title") or actual.get("chapter") or ""
        cited_section = cited.get("section_title", "")
        if actual_section:
            corrected["section_title"] = actual_section
            if cited_section and cited_section.strip() != actual_section.strip():
                logger.info(
                    f"MetadataVerifier [src {source_index}]: section_title corrected "
                    f"'{cited_section}' → '{actual_section}'"
                )
        else:
            corrected["section_title"] = cited_section

        # --- page_number (THE critical field) ---
        actual_page = actual.get("page_number") or actual.get("page") or ""
        cited_page = cited.get("page_number", "")

        if actual_page:
            # Actual chunk has a page number — use it (ground truth)
            corrected["page_number"] = actual_page
            if cited_page and cited_page.strip() != actual_page.strip():
                logger.warning(
                    f"MetadataVerifier [src {source_index}]: PAGE NUMBER HALLUCINATION detected! "
                    f"LLM claimed '{cited_page}', actual is '{actual_page}'. Using actual."
                )
        else:
            # Actual chunk has NO page number → LLM MUST NOT have cited one
            if cited_page:
                logger.warning(
                    f"MetadataVerifier [src {source_index}]: PAGE NUMBER HALLUCINATION detected! "
                    f"LLM claimed page='{cited_page}' but no page exists in chunk metadata. "
                    f"Clearing hallucinated value."
                )
                # Track every individual page token so scrub_text() can find
                # them even inside hyphenated ranges like "86-88".
                for token in re.split(r'[-–,\s]+', cited_page):
                    token = token.strip()
                    if token:
                        self._hallucinated_pages.add(token)
            # Either way: no page in actual → no page in output
            corrected["page_number"] = ""

        # --- author ---
        # Author is not typically in chunk metadata, so we keep the LLM's value
        # only as a "soft" field — but log if it looks suspicious.
        corrected["author"] = cited.get("author", "")

        return corrected

    def scrub_unverified_page_mentions(self, text: str, chunks: list[dict]) -> str:
        """
        Scan the generated answer body for ALL page number references and remove
        any that cannot be verified against the actual chunk metadata.

        This is the primary defence against case (B): the LLM writing page numbers
        directly into free-text fields (explanation, essay, summary…) without going
        through the cited_metadata schema field, which means verify_and_correct() /
        scrub_text() would never see them.

        Algorithm
        ---------
        1. Collect every real page number token from the retrieved chunks.
        2. Scan the text for all page-reference phrases (Bengali + English patterns).
        3. For each match, normalize digit form to EN and check against step-1 set.
        4. Any mention whose digits are NOT present in chunk metadata is removed.
        """
        if not text:
            return text

        BN_TO_EN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
        BN_DIGIT = "০১২৩৪৫৬৭৮৯"

        # --- Step 1: collect ground-truth page tokens from chunk metadata ---
        actual_pages: set[str] = set()
        for chunk in chunks:
            m = chunk.get("metadata", {})
            page_raw = m.get("page_number") or m.get("page") or ""
            if page_raw:
                for token in re.split(r'[-–,\s]+', str(page_raw)):
                    t = token.strip().translate(BN_TO_EN)
                    if t.isdigit():
                        actual_pages.add(t)

        # --- Step 2: define page-phrase patterns ---
        # D matches a single digit run (EN or BN); RANGE matches "50" or "50-53" / "৫০-৫৩"
        D = rf'[0-9{BN_DIGIT}]+'
        RANGE = rf'{D}(?:[-–]{D})?'

        # Each tuple: (full phrase regex, capture group index for the digit portion)
        # The full match is what gets removed; group(1) is used for verification.
        phrase_patterns: list[str] = [
            # "৫০-৫৩ নম্বর পৃষ্ঠায়" / "৫০ নম্বর পৃষ্ঠায়"
            rf'({RANGE})\s*নম্বর\s*পৃষ্ঠা(?:য়|তে|তেকে)?(?:\s*শুরু)?',
            # "৫০-৫৩ পৃষ্ঠায়" / "৫০ পৃষ্ঠায়"
            rf'({RANGE})\s*পৃষ্ঠা(?:য়|তে|তেকে)?(?:\s*(?:পাওয়া\s*যায়|শুরু))?',
            # "পৃষ্ঠা নম্বর ৫০" / "পৃষ্ঠা ৫০"
            rf'পৃষ্ঠা\s*(?:নম্বর\s*)?({RANGE})',
            # "page 50" / "page number 50" / "pages 50-53"
            rf'(?i)\bpages?\s*(?:number\s*)?({RANGE})\b',
            # "p. 50"
            rf'(?i)\bp\.\s*({RANGE})\b',
            # "৮৭ নম্বর চাঙ্ক" / "৮৭ চাঙ্ক"  — LLM misusing chunk_seq as location
            rf'({RANGE})\s*নম্বর\s*চাঙ্ক(?:\s*থেকে)?(?:\s*শুরু)?',
            rf'({RANGE})\s*চাঙ্ক(?:\s*থেকে)?(?:\s*শুরু)?',
            rf'চাঙ্ক\s*(?:নম্বর\s*)?({RANGE})',
            # "chunk 87" / "chunk number 87"
            rf'(?i)\bchunk\s*(?:number\s*|seq(?:uence)?\s*)?({RANGE})\b',
        ]

        def _should_scrub(digit_str: str) -> bool:
            """True when the page digits are not backed by any chunk."""
            if not actual_pages:
                # No chunk has any page metadata → every page mention is hallucinated.
                return True
            tokens = re.split(r'[-–]', digit_str.translate(BN_TO_EN))
            return not any(t.strip() in actual_pages for t in tokens if t.strip())

        # --- Step 3 & 4: scan text and remove unverified mentions ---
        for pattern in phrase_patterns:
            def _replace(m: re.Match, _pat=pattern) -> str:
                digit_str = m.group(1)
                if _should_scrub(digit_str):
                    logger.warning(
                        f"MetadataVerifier: scrubbing unverified page mention "
                        f"'{m.group(0).strip()}' (digits='{digit_str}') "
                        f"— not found in any chunk metadata."
                    )
                    return ''
                return m.group(0)  # verified → keep as-is
            text = re.sub(pattern, _replace, text)

        # Clean up any double spaces or stray punctuation.
        text = re.sub(r'  +', ' ', text)
        text = re.sub(r' ([।,!?])', r'\1', text)
        return text


    def build_verified_references(
        self,
        verified_metadata: list[dict],
        used_source_indices: list[int],
        language: str,
    ) -> dict:
        """
        Build a deduplicated reference map from verified metadata entries.

        Returns a dict: {(book_name, class_name): {"chapters": set(), "pages": set()}}
        suitable for rendering the reference section.
        """
        seen: dict = {}

        for meta in verified_metadata:
            if used_source_indices and meta["source_index"] not in used_source_indices:
                continue

            name = meta["book_name"] or ("অজ্ঞাত বই" if language == "bn" else "Unknown Book")
            cls = meta["class_name"] or ""
            chapter = meta["section_title"] or ""
            page = meta["page_number"] or ""

            key = (name, cls)
            if key not in seen:
                seen[key] = {"chapters": set(), "pages": set()}
            if chapter:
                seen[key]["chapters"].add(chapter)
            if page:
                seen[key]["pages"].add(page)

        return seen
