import asyncio
import logging
from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File, Form, Request
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete as sa_delete
import chromadb
import uuid

from app.core.config import settings
from app.core.database import get_db, get_registry
from app.core.postgres import get_pg_db
from app.core.class_labels import class_label
from app.core.queue import enqueue_ingestion
from app.schemas.book_schema import BookIngestResponse, BookListResponse, BookInfo, DeleteResponse
from app.services.ingestor import Ingestor, register_book, registry_has_book, delete_book
from app.services.chunker import extract_headings
from app.services.heading_classifier import HeadingClassifier
from app.services.toc_repair import extract_toc_titles, repair_missing_toc_headings
from app.models.content import BookContent
from app.models.user import User, UserRole
from app.middleware.auth import require_superadmin, require_teacher_superadmin, require_any_user

logger = logging.getLogger("app.ingest")
router = APIRouter()

MAX_UPLOAD_BYTES = 400 * 1024 * 1024  # 400 MB


@router.get(
    "/classes",
    summary="List Available Classes",
    description="Returns the distinct classes that currently have ingested books, "
                "with friendly labels and book counts. Drives the student's class "
                "selector and the teacher/admin class filter.",
)
async def list_classes(current_user: User = Depends(require_any_user)):
    registry = get_registry()
    res = await asyncio.to_thread(registry.get, include=["metadatas"])
    counts: dict[str, int] = {}
    for meta in (res.get("metadatas") or []):
        cls = (meta or {}).get("class") or ""
        if cls:
            counts[cls] = counts.get(cls, 0) + 1
    classes = [
        {
            "value": cls,
            "label_bn": class_label(cls, "bn"),
            "label_en": class_label(cls, "en"),
            "book_count": n,
        }
        for cls, n in sorted(counts.items())
    ]
    return {"classes": classes}

def process_ingestion(book_dict: dict, chapters: list[str] | None = None):
    # Runs in the RQ worker process (see app/core/queue.py), a completely
    # separate process from the web server — so it gets its OWN ChromaDB
    # client here rather than receiving one from the request (a request-scoped
    # client wouldn't survive serialization across the process boundary, and
    # is exactly the kind of state that shouldn't be shared across processes
    # anyway).
    db = get_db()
    ingestor = Ingestor(db)
    book_id = book_dict["book_id"]

    if registry_has_book(db, book_id):
        logger.info(f"Book {book_id} already exists, skipping.")
        return

    total_chunks = 0
    failure: Exception | None = None
    try:
        total_chunks = ingestor.ingest(book_dict, chapters=chapters)
        if total_chunks > 0:
            register_book(db, {
                **book_dict,
                "total_chunks": total_chunks,
                "ingested_at": datetime.utcnow().isoformat()
            })
            logger.info(f"Ingested {book_dict['book_name']} with {total_chunks} chunks.")
    except Exception as e:
        failure = e
        logger.error(f"Failed to ingest {book_dict['book_name']}: {e}", exc_info=e)

    if failure is not None or total_chunks <= 0:
        # Partial/failed ingestion: purge whatever Chroma chunks/registry entry
        # may have been partially written (delete_book is idempotent, so this
        # is safe even if nothing was ever written), and drop the orphaned
        # BookContent row so the book ends up either fully present or not
        # present at all — never a ghost half-ingested state.
        try:
            delete_book(db, book_id)
        except Exception as cleanup_err:
            logger.error(f"Cleanup (Chroma) failed for {book_id}: {cleanup_err}")

        from app.core.postgres import SyncSessionLocal
        try:
            with SyncSessionLocal() as session:
                session.execute(sa_delete(BookContent).where(BookContent.book_id == book_id))
                session.commit()
        except Exception as cleanup_err:
            logger.error(f"Cleanup (Postgres) failed for {book_id}: {cleanup_err}")

        if failure is not None:
            logger.warning(f"Ingestion of {book_dict['book_name']} rolled back due to failure.")
        else:
            logger.warning(f"Ingestion of {book_dict['book_name']} produced 0 chunks; rolled back.")

@router.post(
    "/books/upload", 
    summary="Upload and Ingest a Board Book",
    description="Uploads a markdown (.md) file containing a board book and ingests it into ChromaDB."
)
async def upload_book(
    request: Request,
    file: UploadFile = File(...),
    book_name: str = Form(...),
    class_name: str = Form(...),
    year: str = Form(""),
    db: chromadb.Client = Depends(get_db),
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_superadmin)
):
    if not file.filename.endswith(".md"):
        raise HTTPException(status_code=400, detail="Only Markdown (.md) files are supported.")

    # Fast pre-check on the declared Content-Length (includes multipart
    # overhead/other form fields, so it's an upper bound, not exact) — rejects
    # an obviously-oversized upload before reading a single byte.
    declared_len = request.headers.get("content-length")
    if declared_len and declared_len.isdigit() and int(declared_len) > MAX_UPLOAD_BYTES + 1024:
        raise HTTPException(status_code=400, detail="File too large (max 400 MB).")

    # Idempotent re-upload: remove ANY existing copy of this book (same
    # subject + class) — from the registry, chunks, AND book_contents — before
    # re-ingesting. This prevents duplicates when an earlier upload's background
    # ingestion failed (e.g. on an embedding 429) so its registry entry was never
    # written but a book_contents row already existed.
    registry = get_registry()
    old_ids: set[str] = set()
    reg_hit = await asyncio.to_thread(registry.get, where={"$and": [{"book_name": book_name}, {"class": class_name}]})
    old_ids.update(reg_hit.get("ids") or [])
    bc_old = (await pg_db.execute(
        select(BookContent.book_id).where(BookContent.subject == book_name, BookContent.class_name == class_name)
    )).scalars().all()
    old_ids.update(bc_old)
    for oid in old_ids:
        try:
            await asyncio.to_thread(delete_book, db, oid)  # chunks + registry
        except Exception:
            pass
    if bc_old:
        await pg_db.execute(sa_delete(BookContent).where(BookContent.subject == book_name, BookContent.class_name == class_name))
        await pg_db.commit()

    # Read in bounded chunks and abort the moment the running total exceeds
    # the limit — a single `await file.read()` would pull the WHOLE file
    # into memory first (up to 400MB) before the size check ever runs, which
    # under a few concurrent oversized/malicious uploads is a real OOM risk.
    chunks: list[bytes] = []
    total = 0
    chunk_size = 8 * 1024 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=400, detail="File too large (max 400 MB).")
        chunks.append(chunk)
    content = b"".join(chunks)
    del chunks
    try:
        book_full_text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="File must be valid UTF-8 encoded text.")

    # Cross-check headings against the book's own table of contents and
    # auto-repair any chapter heading the PDF->Markdown conversion dropped or
    # split in two, BEFORE anything downstream (chunking, classification) sees
    # the text. Can internally fall back to an LLM call with sync retries
    # (up to ~35s of time.sleep) — must run off the event loop, or a single
    # upload freezes the entire app for every concurrent user.
    book_full_text = await asyncio.to_thread(repair_missing_toc_headings, book_full_text)

    book_id = f"book_{uuid.uuid4().hex[:8]}"

    # The book's OWN সূচিপত্র/Contents table (if it has one) is the ground
    # truth for the chapter list — already deduplicated and human-curated, so
    # use it directly rather than re-deriving one from body headings (which
    # can contain noise, e.g. a heading repeated mid-story after a PDF page
    # break). Only when there's no TOC at all do we fall back to LLM-based
    # heading classification. LLM call (when needed) runs off the event loop.
    all_headings = extract_headings(book_full_text)
    chapters = extract_toc_titles(book_full_text)
    if not chapters:
        try:
            # Clean, top-level chapter TOC (drops subsections/exercises/authors/etc.)
            chapters = await asyncio.to_thread(HeadingClassifier().chapter_titles, all_headings)
        except Exception:  # noqa: BLE001 — never fail upload over TOC cleanup
            chapters = all_headings

    # Persist the full text + chapter TOC for the reading view / exam generation
    # (ChromaDB only keeps overlapping chunks, not reconstructable losslessly).
    pg_db.add(BookContent(
        book_id=book_id,
        class_name=class_name,
        subject=book_name,
        full_markdown=book_full_text,
        chapters=chapters,
    ))
    await pg_db.commit()

    book_dict = {
        "book_id": book_id,
        "book_full_text": book_full_text,
        "book_name": book_name,
        "class": class_name,
        "year": year,
    }

    # Enqueued on Redis via RQ (see app/core/queue.py) instead of FastAPI's
    # in-process BackgroundTasks — if the web server restarts/crashes mid
    # upload, the job survives on Redis and an `rq worker` process (running
    # separately, see backend/worker.py) picks it up, instead of the
    # ingestion silently vanishing.
    enqueue_ingestion(book_dict, chapters)

    return {"status": "started", "message": f"Ingestion process started in background for book: {book_name}."}


@router.get(
    "/books", 
    response_model=BookListResponse,
    summary="List All Books",
    description="Retrieves a paginated list of all books currently ingested."
)
async def list_books(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    class_name: str | None = Query(None, description="Filter by class (teacher/admin). Ignored for students — they always see only their own class."),
    db: chromadb.Client = Depends(get_db),
    current_user: User = Depends(require_any_user)
):
    # Effective class filter:
    #  - student (role user): ALWAYS forced to their own class (server-side);
    #    if they haven't picked a class yet, they see no books.
    #  - teacher / super-admin: optional class filter, else all classes.
    if current_user.role == UserRole.user:
        effective_class = current_user.class_name
        if not effective_class:
            return BookListResponse(total=0, page=page, size=size, books=[])
    else:
        effective_class = class_name or None

    registry = get_registry()
    where = {"class": effective_class} if effective_class else None
    # Registry is small (tens of books) — fetch matching and paginate in Python
    # so the count is correct even with a where filter.
    res = await asyncio.to_thread(registry.get, where=where) if where else await asyncio.to_thread(registry.get)

    ids = res.get("ids") or []
    metas = res.get("metadatas") or []
    docs = res.get("documents") or []
    total = len(ids)

    start = (page - 1) * size
    end = start + size
    books = []
    for i in range(start, min(end, total)):
        meta = metas[i] or {}
        try:
            chunks_count = int(meta.get("total_chunks")) if meta.get("total_chunks") not in ["", None] else 0
        except (ValueError, TypeError):
            chunks_count = 0
        books.append(BookInfo(
            book_id=ids[i],
            book_name=docs[i] if docs else meta.get("book_name", ""),
            class_name=meta.get("class", ""),
            year=meta.get("year", ""),
            total_chunks=chunks_count,
            ingested_at=meta.get("ingested_at", "")
        ))

    return BookListResponse(total=total, page=page, size=size, books=books)

@router.delete(
    "/books/{book_id}", 
    response_model=DeleteResponse,
    summary="Delete a Book",
    description="Permanently deletes a book from the RAG system."
)
async def remove_book(book_id: str, db: chromadb.Client = Depends(get_db), pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_superadmin)):
    if not await asyncio.to_thread(registry_has_book, db, book_id):
        raise HTTPException(status_code=404, detail="Book not found in database.")

    await asyncio.to_thread(delete_book, db, book_id)
    # Also remove the persisted full text / chapters.
    await pg_db.execute(sa_delete(BookContent).where(BookContent.book_id == book_id))
    await pg_db.commit()

    return DeleteResponse(
        book_id=book_id,
        status="deleted",
        message="Book and all associated vectors successfully removed."
    )


def _effective_class(current_user: User, requested: str | None) -> str | None:
    """Students are forced to their own class; staff may filter optionally."""
    if current_user.role == UserRole.user:
        return current_user.class_name
    return requested or None


@router.get("/subjects", summary="List subjects (books) for a class")
async def list_subjects(
    class_name: str | None = Query(None),
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_any_user),
):
    eff = _effective_class(current_user, class_name)
    if current_user.role == UserRole.user and not eff:
        return {"subjects": []}
    stmt = select(BookContent.book_id, BookContent.subject, BookContent.class_name)
    if eff:
        stmt = stmt.where(BookContent.class_name == eff)
    rows = (await pg_db.execute(stmt)).all()
    return {"subjects": [
        {"book_id": r.book_id, "subject": r.subject, "class_name": r.class_name} for r in rows
    ]}


async def _get_book_for_user(book_id: str, pg_db: AsyncSession, current_user: User) -> BookContent:
    bc = (await pg_db.execute(select(BookContent).where(BookContent.book_id == book_id))).scalar_one_or_none()
    if not bc:
        raise HTTPException(status_code=404, detail="Book content not found.")
    # Students may only access books of their own class (server-side enforced).
    if current_user.role == UserRole.user and bc.class_name != current_user.class_name:
        raise HTTPException(status_code=403, detail="This book is not in your class.")
    return bc


@router.get("/books/{book_id}/chapters", summary="Chapter table-of-contents for a book")
async def book_chapters(
    book_id: str,
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_any_user),
):
    bc = await _get_book_for_user(book_id, pg_db, current_user)
    return {"book_id": bc.book_id, "subject": bc.subject, "class_name": bc.class_name, "chapters": bc.chapters or []}


@router.get("/reading/{book_id}", summary="Full book content for the reading view")
async def read_book(
    book_id: str,
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_any_user),
):
    bc = await _get_book_for_user(book_id, pg_db, current_user)
    return {
        "book_id": bc.book_id,
        "subject": bc.subject,
        "class_name": bc.class_name,
        "chapters": bc.chapters or [],
        "content": bc.full_markdown,
    }
