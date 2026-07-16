from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, delete as sa_delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.postgres import get_pg_db
from app.models.user import User
from app.models.notebook import Note
from app.schemas.notebook import NoteCreate, NoteUpdate, NoteResponse
from app.middleware.auth import require_any_user

router = APIRouter()


@router.post("/notes", response_model=NoteResponse, summary="Add a note")
async def create_note(data: NoteCreate, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    note = Note(
        user_id=current_user.id,
        subject=data.subject.strip(),
        chapter=(data.chapter or None),
        source_type=data.source_type if data.source_type in ("chat", "reading", "manual") else "manual",
        book_id=data.book_id,
        content=data.content,
    )
    pg_db.add(note)
    await pg_db.commit()
    await pg_db.refresh(note)
    return note


@router.get("/notes", response_model=list[NoteResponse], summary="List my notes (optionally by subject)")
async def list_notes(subject: str | None = Query(None), pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    stmt = select(Note).where(Note.user_id == current_user.id)
    if subject:
        stmt = stmt.where(Note.subject == subject)
    stmt = stmt.order_by(Note.created_at.desc())
    rows = (await pg_db.execute(stmt)).scalars().all()
    return rows


@router.get("/notes/subjects", summary="My note subjects with counts")
async def note_subjects(pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    stmt = (
        select(Note.subject, func.count(Note.id))
        .where(Note.user_id == current_user.id)
        .group_by(Note.subject)
        .order_by(func.count(Note.id).desc())
    )
    rows = (await pg_db.execute(stmt)).all()
    return {"subjects": [{"subject": s, "count": c} for s, c in rows]}


async def _owned_note(note_id: int, pg_db: AsyncSession, current_user: User) -> Note:
    note = (await pg_db.execute(select(Note).where(Note.id == note_id))).scalar_one_or_none()
    if not note or note.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@router.patch("/notes/{note_id}", response_model=NoteResponse, summary="Edit a note")
async def update_note(note_id: int, data: NoteUpdate, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    note = await _owned_note(note_id, pg_db, current_user)
    if data.content is not None:
        note.content = data.content
    if data.subject is not None:
        note.subject = data.subject.strip()
    if data.chapter is not None:
        note.chapter = data.chapter or None
    await pg_db.commit()
    await pg_db.refresh(note)
    return note


@router.delete("/notes/{note_id}", summary="Delete a note")
async def delete_note(note_id: int, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    note = await _owned_note(note_id, pg_db, current_user)
    await pg_db.execute(sa_delete(Note).where(Note.id == note.id))
    await pg_db.commit()
    return {"detail": "Note deleted."}
