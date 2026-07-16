import os
import uuid
from datetime import datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from app.core.database import get_db
from app.services.ingestor import Ingestor, register_book, registry_has_book
from app.services.chunker import extract_headings
from app.services.heading_classifier import HeadingClassifier
from app.services.toc_repair import extract_toc_titles, repair_missing_toc_headings
from app.models.content import BookContent

# Sync SQLAlchemy session (psycopg2 DATABASE_URL) for persisting BookContent —
# the bulk script isn't async, so we use a plain sync engine here.
_sync_engine = create_engine(settings.DATABASE_URL)
_SyncSession = sessionmaker(bind=_sync_engine)


def _persist_book_content(book_id: str, class_name: str, book_name: str, full_text: str) -> list[str]:
    """Derive the chapter TOC and store the full text — mirrors the API upload
    path so reading/exam-gen work either way.

    The book's OWN সূচিপত্র/Contents table (if it has one) is the ground truth
    for the chapter list — it's already deduplicated and human-curated, so we
    use it directly rather than re-deriving a list from body headings (which
    can contain noise like a heading repeated mid-story after a PDF page
    break). Only when there's no TOC at all do we fall back to LLM-based
    heading classification. No per-book keyword list either way.

    Returns the derived chapter list so the caller can pass it into Ingestor.ingest
    (which tags each chunk with a verified `chapter` field) without a redundant
    second LLM call to re-derive the same list.
    """
    toc_titles = extract_toc_titles(full_text)
    if toc_titles:
        chapters = toc_titles
    else:
        headings = extract_headings(full_text)
        try:
            # Clean, top-level chapter TOC (drops subsections/exercises/authors/etc.)
            chapters = HeadingClassifier().chapter_titles(headings)
        except Exception:
            chapters = headings
    with _SyncSession() as s:
        s.merge(BookContent(book_id=book_id, class_name=class_name, subject=book_name,
                            full_markdown=full_text, chapters=chapters))
        s.commit()
    return chapters

def bulk_ingest():
    db = get_db()
    ingestor = Ingestor(db)
    
    data_dir = settings.DATA_DIR
    if not data_dir.exists():
        print(f"Data directory not found: {data_dir}")
        return

    print(f"Starting bulk ingestion from: {data_dir}")

    # Process each markdown file in the directory
    for file_name in os.listdir(data_dir):
        if not file_name.endswith(".md"):
            continue
            
        file_path = data_dir / file_name
        
        # Extract class and book name based on the naming convention, e.g. Class6(English For Today).md
        class_name = "Unknown"
        book_name = file_name.replace(".md", "")
        if "(" in book_name and ")" in book_name:
            class_name = book_name.split("(")[0]
            book_name = book_name.split("(")[1].split(")")[0]
            
        # We can try to avoid duplicates using the book_name by checking the registry first if needed
        # but here we generate a new ID each time. A better check is if we already have a book with this name.
        # Let's do a simple name check to prevent duplicate ingestion if script runs twice.
        registry = db.get_or_create_collection(name=settings.BOOK_REGISTRY_COLLECTION)
        existing = registry.get(where={"book_name": book_name})
        if existing and existing["ids"]:
            print(f"Skipping '{book_name}' — already exists in registry.")
            continue

        book_id = f"book_{uuid.uuid4().hex[:8]}"
            
        with open(file_path, "r", encoding="utf-8") as f:
            book_full_text = f.read()

        # Cross-check headings against the book's own table of contents and
        # auto-repair any chapter heading the PDF->Markdown conversion dropped
        # or split in two, BEFORE anything downstream sees the text.
        book_full_text = repair_missing_toc_headings(book_full_text)

        book_dict = {
            "book_id": book_id,
            "book_full_text": book_full_text,
            "book_name": book_name,
            "class": class_name,
            "year": "2024"  # Default year, update if needed
        }
        
        print(f"Ingesting: {book_name} (Class: {class_name})...")
        try:
            # Persist full text + auto chapter TOC (for reading + exam generation)
            chapters = _persist_book_content(book_id, class_name, book_name, book_full_text)
            total_chunks = ingestor.ingest(book_dict, chapters=chapters)
            if total_chunks > 0:
                register_book(db, {
                    **book_dict,
                    "total_chunks": total_chunks,
                    "ingested_at": datetime.utcnow().isoformat()
                })
                print(f"  -> Successfully ingested {total_chunks} chunks + chapters.")
            else:
                print(f"  -> No chunks created for {book_name}.")
        except Exception as e:
            print(f"  -> Failed to ingest {book_name}: {e}")

if __name__ == "__main__":
    bulk_ingest()
