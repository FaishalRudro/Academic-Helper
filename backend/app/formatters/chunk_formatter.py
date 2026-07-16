import re

# PDF->Markdown conversion leaves image references like "![img-3.jpeg](img-3.jpeg)"
# pointing at files that were never extracted — meaningless noise for the LLM
# (wastes context and risks being echoed verbatim into an answer). Stripped
# here so it never reaches the prompt in the first place.
_IMAGE_MARKDOWN_RE = re.compile(r'!\[[^\]\n]*\]\([^)\n]*\)')


class ChunkFormatter:
    """
    Formats retrieved educational chunks into a structured prompt context.

    The source header includes only meaningful metadata fields.
    chunk_seq is intentionally excluded — it is an internal implementation
    detail that the LLM must never surface as a page or location reference.

    The LLM is instructed to copy metadata ONLY from these headers —
    so if 'page:' is absent here, it MUST NOT guess a page number.
    """

    def format_for_prompt(self, chunks: list[dict]) -> str:
        parts = []
        for i, chunk in enumerate(chunks, 1):
            m = chunk["metadata"]

            book_name   = m.get("book_name") or m.get("source_file") or ""
            book_class  = m.get("class") or ""
            section     = m.get("section_title") or m.get("chapter") or ""
            page_number = m.get("page_number") or m.get("page") or ""

            # Build a clear, structured header so the LLM understands exactly
            # which part of which book this chunk comes from.
            # Fields are only included if they have a value — absence means
            # the LLM MUST NOT fabricate the missing value.
            # NOTE: chunk_seq is deliberately omitted — it is internal only.
            meta_line = f"book: {book_name}"
            if book_class:
                meta_line += f" | class: {book_class}"
            if section:
                meta_line += f" | section: {section}"
            if page_number:
                meta_line += f" | page: {page_number}"

            document = _IMAGE_MARKDOWN_RE.sub("", chunk["document"])
            parts.append(
                f"--- Source {i} ---\n"
                f"[{meta_line}]\n"
                f"{document}\n"
            )
        return "\n".join(parts)

