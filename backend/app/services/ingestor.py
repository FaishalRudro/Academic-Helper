from app.services.chunker import Chunker, extract_headings
from app.services.heading_classifier import HeadingClassifier
from app.services.embedder import Embedder
from app.core.config import settings
import chromadb
import uuid
import json
import logging
from datetime import datetime

logger = logging.getLogger("app.ingestor")

class Ingestor:
    def __init__(self, db: chromadb.Client):
        self.db = db
        self.chunker = Chunker()
        self.heading_classifier = HeadingClassifier()
        self.embedder = Embedder()
        self.collection = db.get_or_create_collection(
            name=settings.CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine"}
        )

    def ingest(self, book_dict: dict, chapters: list[str] | None = None) -> int:
        """
        Chunks the document, embeds the chunks, and saves to ChromaDB.
        Returns the number of chunks ingested.

        `chapters` is the canonical, LLM-derived chapter TOC (see
        HeadingClassifier.chapter_titles) computed by the caller before ingest
        (and already persisted to BookContent.chapters). Passing it in avoids a
        third redundant LLM call to re-derive the same list, and lets the
        Chunker tag each chunk with an exact `chapter` field. If a caller
        doesn't have it handy, we derive it ourselves as a fallback.
        """
        # 1. Chunk document.
        # First, ask the classifier (once per book) which headings are real
        # structural titles vs. noise, so chunk section references stay clean.
        headings = extract_headings(book_dict.get("book_full_text", ""))
        noise_titles = self.heading_classifier.noise_titles(headings)
        if chapters is None:
            chapters = self.heading_classifier.chapter_titles(headings)
        chunks = self.chunker.chunk_book(book_dict, noise_titles=noise_titles, chapters=chapters)
        if not chunks:
            return 0

        # 2. Post-chunking verification pass: review the (section_title ->
        # chapter) pairs the Chunker deterministically assigned and correct any
        # that are structurally wrong (e.g. pre-chapter front-matter). Runs once
        # per book over the small set of DISTINCT section titles, not per chunk.
        section_to_chapter = {}
        for chunk in chunks:
            section_to_chapter.setdefault(chunk["metadata"]["section_title"], chunk["metadata"]["chapter"])
        verified = self.heading_classifier.verify_chapter_assignments(section_to_chapter, chapters)
        for chunk in chunks:
            chunk["metadata"]["chapter"] = verified.get(chunk["metadata"]["section_title"], chunk["metadata"]["chapter"])

        texts = [chunk["text"] for chunk in chunks]

        # Build metadata for each chunk
        metadatas = []
        for i, chunk in enumerate(chunks):
            m = chunk["metadata"].copy()
            # clean None values
            m = {k: (v if v is not None else "") for k, v in m.items()}
            m["book_id"] = book_dict["book_id"]
            metadatas.append(m)

        ids = [f"{book_dict['book_id']}_{i}" for i in range(len(chunks))]

        # 2. Embed
        embeddings = self.embedder.embed_documents(texts)

        # 3. Upsert to ChromaDB in batches
        batch_size = 5000  # Chroma recommended max batch size
        for i in range(0, len(texts), batch_size):
            self.collection.upsert(
                ids=ids[i:i + batch_size],
                documents=texts[i:i + batch_size],
                metadatas=metadatas[i:i + batch_size],
                embeddings=embeddings[i:i + batch_size]
            )

        return len(chunks)

def register_book(db: chromadb.Client, meta: dict):
    registry = db.get_or_create_collection(name=settings.BOOK_REGISTRY_COLLECTION)
    # clean metadata for chroma (no None values)
    clean_meta = {k: (v if v is not None else "") for k, v in meta.items()}
    # Remove the full text from the registry to avoid bloated DB if you want, 
    # but since chroma handles metadata limits, we can just remove it or keep it short.
    if "book_full_text" in clean_meta:
        del clean_meta["book_full_text"]
    
    registry.upsert(
        ids=[meta["book_id"]],
        documents=[meta.get("book_name", "book")],
        embeddings=[[0.0] * settings.EMBEDDING_DIMENSIONS],
        metadatas=[clean_meta]
    )

def registry_has_book(db: chromadb.Client, book_id: str) -> bool:
    registry = db.get_or_create_collection(name=settings.BOOK_REGISTRY_COLLECTION)
    res = registry.get(ids=[book_id])
    return len(res["ids"]) > 0

def delete_book(db: chromadb.Client, book_id: str):
    # 1. Delete all chunks belonging to this book from main collection
    collection = db.get_or_create_collection(
        name=settings.CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"}
    )
    collection.delete(where={"book_id": book_id})

    # 2. Remove from book registry
    registry = db.get_or_create_collection(name=settings.BOOK_REGISTRY_COLLECTION)
    registry.delete(ids=[book_id])
