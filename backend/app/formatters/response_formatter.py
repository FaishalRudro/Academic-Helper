from app.schemas.chat_schema import ChatResponse, Source

class ScholarlyResponseFormatter:
    """
    Validates and enriches the LLM's scholarly response.
    Does NOT reformat the answer — preserves the scholarly prose.
    Only adds source metadata and confidence scoring.
    """

    def format(
        self,
        llm_answer: str,
        retrieved_chunks: list[dict],
        query_lang: str,
        educational_query: str,
        is_question_text_present: bool = True,
    ) -> ChatResponse:

        sources = self._build_sources(retrieved_chunks)
        confidence = self._score_confidence(retrieved_chunks, is_question_text_present)

        return ChatResponse(
            answer=llm_answer,           # preserved as-is from Gemini
            sources=sources,
            confidence=confidence,
            query_language=query_lang,
            educational_query=educational_query,
            books_searched=list({s.book_name for s in sources}),
            total_chunks_retrieved=len(retrieved_chunks),
            is_question_text_present=is_question_text_present,
        )

    def _build_sources(self, chunks) -> list[Source]:
        sources = []
        for chunk in chunks:
            m = chunk["metadata"]
            score = chunk.get("score", 0.0)
            sources.append(Source(
                book_name=m.get("book_name") or m.get("book_title") or m.get("source_file", ""),
                year=m.get("year", ""),
                class_name=m.get("class", ""),
                chapter_title=m.get("section_title", ""),
                relevance_score=round(score, 3),
                relevance_label=(
                    "high" if score >= 0.75 else
                    "medium" if score >= 0.50 else
                    "low"
                ),
                context_text=chunk.get("document", "")
            ))
        return sources

    def _score_confidence(self, chunks, is_question_text_present: bool = True) -> str:
        if not chunks:
            return "not_found"
        # When the LLM signals that only an answer-key entry was retrieved (no question
        # body), we cap confidence at "low" regardless of the cosine similarity score.
        # A bare final answer without its question is never a "high-confidence" response.
        if not is_question_text_present:
            return "low"
        max_score = max(c.get("score", 0.0) for c in chunks)
        if max_score >= 0.75:
            return "high"
        if max_score >= 0.50:
            return "medium"
        return "low"
