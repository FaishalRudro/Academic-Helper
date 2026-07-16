import asyncio
import logging
from google import genai
from google.genai import types
import chromadb
from app.core.config import settings
from app.services.embedder import Embedder
from app.prompts.language_prompt import LANGUAGE_DETECTION_PROMPT
from app.prompts.translation_prompt import TRANSLATION_PROMPT_BN_TO_EN, TRANSLATION_PROMPT_EN_TO_BN
from app.prompts.query_expansion_prompt import QUERY_EXPANSION_PROMPT

logger = logging.getLogger("app.retriever")

class Retriever:
    def __init__(self, db: chromadb.Client):
        self.db = db
        from app.core.llm_client import llm_client
        self.collection = db.get_or_create_collection(
            name=settings.CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine"}
        )
        self.embedder = Embedder()
        self.client = llm_client
        self.model_name = settings.GENERATION_MODEL

    async def detect_language(self, query: str) -> str:
        try:
            res = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=query,
                config=types.GenerateContentConfig(system_instruction=LANGUAGE_DETECTION_PROMPT),
            )
            text = (res.text or "").strip().lower()
            if text not in ["bn", "en"]:
                return "other"
            return text
        except Exception as e:
            logger.error(f"detect_language error: {e}", exc_info=True)
            return "other"

    async def translate_query(self, query: str, source_lang: str) -> str:
        try:
            prompt = TRANSLATION_PROMPT_BN_TO_EN if source_lang == "bn" else TRANSLATION_PROMPT_EN_TO_BN
            res = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=query,
                config=types.GenerateContentConfig(system_instruction=prompt),
            )
            return (res.text or query).strip()
        except Exception as e:
            logger.error(f"translate_query error: {e}", exc_info=True)
            return query  # fallback: return original query untranslated

    async def expand_query(self, query: str) -> str:
        try:
            res = await self.client.aio.models.generate_content(
                model=self.model_name,
                contents=query,
                config=types.GenerateContentConfig(system_instruction=QUERY_EXPANSION_PROMPT),
            )
            expanded = (res.text or "").strip()
            # If expansion returned empty, fall back to original query so retrieval still works
            return expanded if expanded else query
        except Exception as e:
            logger.error(f"expand_query error: {e}", exc_info=True)
            return query  # fallback: use original query

    async def retrieve_bilingual(self, query_bn: str, query_en: str, book_id: str = None, class_name: str = None, top_k: int = settings.TOP_K_RESULTS) -> list[dict]:
        # Expand queries concurrently
        expand_bn_task = self.expand_query(query_bn)
        expand_en_task = self.expand_query(query_en)
        
        expanded_bn, expanded_en = await asyncio.gather(expand_bn_task, expand_en_task)
        
        # Embed both expanded queries concurrently
        emb_bn_task = asyncio.to_thread(self.embedder.embed_query, expanded_bn)
        emb_en_task = asyncio.to_thread(self.embedder.embed_query, expanded_en)
        
        bn_embedding, en_embedding = await asyncio.gather(emb_bn_task, emb_en_task)
        
        where_clause = None
        if book_id and class_name:
            where_clause = {"$and": [{"book_id": book_id}, {"class": class_name}]}
        elif book_id:
            where_clause = {"book_id": book_id}
        elif class_name:
            where_clause = {"class": class_name}
            
        # Query ChromaDB with both embeddings
        results = await asyncio.to_thread(
            self.collection.query,
            query_embeddings=[bn_embedding, en_embedding],
            n_results=top_k,
            where=where_clause
        )
        
        # Results is a dictionary of lists of lists. Each query has its own list.
        # We need to merge and deduplicate
        unique_chunks = {}
        
        for i in range(len(results.get('documents', []))):
            docs = results['documents'][i]
            metas = results['metadatas'][i]
            distances = results.get('distances', [[0.0] * len(docs)])[i]
            ids = results['ids'][i]
            
            for doc_id, doc, meta, dist in zip(ids, docs, metas, distances):
                score = 1.0 - float(dist)
                if score >= settings.MIN_SCORE_THRESHOLD:
                    if doc_id not in unique_chunks or score > unique_chunks[doc_id]['score']:
                        unique_chunks[doc_id] = {
                            "document": doc,
                            "metadata": meta,
                            "score": score
                        }
                        
        chunks = list(unique_chunks.values())
        chunks.sort(key=lambda x: x["score"], reverse=True)

        # Strip page_number from all chunk metadata before returning.
        # Rationale: page numbers are never reliable at the chunk level —
        # they were never stored by the current chunker, but old ChromaDB
        # data may still carry them from a previous page_ranges feature.
        # Removing them here ensures the generation pipeline (ChunkFormatter,
        # MetadataVerifier, scrub_unverified_page_mentions) always sees
        # chunks without page data, so no page reference can be verified
        # and all hallucinated page mentions will be scrubbed.
        for chunk in chunks:
            chunk["metadata"].pop("page_number", None)
            chunk["metadata"].pop("page", None)

        return chunks[:top_k]
