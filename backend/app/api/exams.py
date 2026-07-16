import asyncio
import io
import logging
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form, Query
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import select, update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
import chromadb

from app.core.postgres import get_pg_db
from app.core.database import get_db
from app.core.config import settings
from app.core.rate_limit import limiter
from app.models.user import User, UserRole
from app.models.exam import Exam, Question, ExamAttempt, AnswerRecord, StudentWeakness
from app.middleware.auth import require_any_user, require_teacher_superadmin
from app.services.question_generator import QuestionGenerator
from app.services.answer_grader import AnswerGrader
from app.services.question_ocr import QuestionOCR

# Only these formats are accepted for handwritten-answer uploads, keyed by
# Pillow's detected format so the extension on disk always matches real content
# (never the client-supplied filename/Content-Type, which are spoofable).
_ALLOWED_IMAGE_EXTS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def _sniff_image_format(data: bytes) -> str | None:
    """CPU-bound Pillow decode/verify — always call via asyncio.to_thread from
    an async route, never directly (blocks the event loop for every
    concurrent request otherwise)."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
            return img.format
    except UnidentifiedImageError:
        return None


def _write_file(path, data: bytes) -> None:
    """Blocking disk write — always call via asyncio.to_thread from an async route."""
    with open(path, "wb") as f:
        f.write(data)


def _read_file(path) -> bytes:
    """Blocking disk read — always call via asyncio.to_thread from an async route."""
    with open(path, "rb") as f:
        return f.read()

logger = logging.getLogger("app.exams")
router = APIRouter()


# ── request bodies ──
class GenerateExamRequest(BaseModel):
    book_id: str
    chapter: str
    subject: str | None = None
    num_mcq: int = Field(default=5, ge=0, le=20)
    num_written: int = Field(default=2, ge=0, le=10)
    instruction: str | None = Field(default=None, max_length=1000,
                                     description="Optional extra command/steer for the AI (teacher use).")
    time_limit_minutes: int | None = Field(default=None, ge=1, le=600,
                                            description="Optional time limit for an attempt. Always optional — "
                                                         "a student may set one for their own practice exam, or leave it untimed.")


class McqAnswerRequest(BaseModel):
    question_id: int
    choice: int


class CreateManualExamRequest(BaseModel):
    """Start an empty exam shell for a teacher/admin to hand-build (manual +
    AI-generated + OCR'd questions can all be appended afterward — a "hybrid" exam)."""
    title: str
    class_name: str | None = None
    subject: str | None = None
    book_id: str | None = None
    chapter: str | None = None
    time_limit_minutes: int | None = Field(default=None, ge=1, le=600,
                                            description="Optional — a teacher/admin may fix a time limit for a "
                                                         "class test, or leave it untimed.")


class ManualQuestionRequest(BaseModel):
    q_type: str = Field(pattern="^(mcq|written)$")
    prompt: str = Field(min_length=1)
    options: list[str] = Field(default_factory=list, max_length=4)
    correct_index: int = Field(default=0, ge=0)
    marks: int = Field(default=1, ge=1, le=100)
    solution: str | None = None


class GenerateMoreQuestionsRequest(BaseModel):
    num_mcq: int = Field(default=0, ge=0, le=20)
    num_written: int = Field(default=0, ge=0, le=10)
    instruction: str | None = Field(default=None, max_length=1000)


def _effective_class(user: User, book_class: str | None) -> str | None:
    return user.class_name if user.role == UserRole.user else book_class


# ── generate ──
@router.post("/exams/generate", summary="AI-generate an exam for a chapter")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def generate_exam(
    request: Request,
    req: GenerateExamRequest,
    db: chromadb.Client = Depends(get_db),
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_any_user),
):
    # Students are scoped to their own class; verify the book belongs to it.
    from app.models.content import BookContent
    bc = (await pg_db.execute(select(BookContent).where(BookContent.book_id == req.book_id))).scalar_one_or_none()
    class_name = bc.class_name if bc else None
    subject = req.subject or (bc.subject if bc else None)
    if current_user.role == UserRole.user and class_name and class_name != current_user.class_name:
        raise HTTPException(status_code=403, detail="This book is not in your class.")

    gen = QuestionGenerator(db)
    try:
        result = await gen.generate(
            book_id=req.book_id, class_name=class_name or current_user.class_name,
            chapter=req.chapter, num_mcq=req.num_mcq, num_written=req.num_written,
            instruction=req.instruction,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.error(f"Exam generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail="প্রশ্ন তৈরি করতে সমস্যা হয়েছে।")

    fmt = "mixed" if (req.num_mcq and req.num_written) else ("mcq" if req.num_mcq else "written")
    exam = Exam(
        user_id=current_user.id, created_by_role=current_user.role.value,
        class_name=class_name, subject=subject, book_id=req.book_id,
        chapter=req.chapter, title=result.title or req.chapter, exam_format=fmt, total_marks=0,
        time_limit_minutes=req.time_limit_minutes,
    )
    pg_db.add(exam)
    await pg_db.flush()  # get exam.id

    order = 0
    total = 0
    for m in result.mcqs:
        opts = m.options[:4] if m.options else []
        ci = m.correct_index if (m.options and 0 <= m.correct_index < len(opts)) else 0
        pg_db.add(Question(exam_id=exam.id, q_type="mcq", prompt=m.prompt, options=opts,
                           correct_option=ci, marks=m.marks or 1, solution=m.solution, order_index=order))
        total += (m.marks or 1); order += 1
    for w in result.written:
        pg_db.add(Question(exam_id=exam.id, q_type="written", prompt=w.prompt, options=None,
                           correct_option=None, marks=w.marks or 5, solution=w.solution, order_index=order))
        total += (w.marks or 5); order += 1
    exam.total_marks = total
    await pg_db.commit()
    await pg_db.refresh(exam)
    return {"exam_id": exam.id, "title": exam.title, "total_marks": total, "num_questions": order}


async def _owned_exam(exam_id: int, pg_db: AsyncSession, user: User) -> Exam:
    ex = (await pg_db.execute(select(Exam).where(Exam.id == exam_id))).scalar_one_or_none()
    if not ex or ex.user_id != user.id:
        raise HTTPException(status_code=404, detail="Exam not found.")
    return ex


def _is_suggested_for(ex: Exam, user: User) -> bool:
    """A teacher/admin-authored exam is visible to a student (read + attempt,
    never edit) when it targets that student's own class — this is the
    "suggested test" surfaced in exam mode."""
    return (
        user.role == UserRole.user
        and ex.created_by_role in ("teacher", "super_admin")
        and bool(ex.class_name) and ex.class_name == user.class_name
    )


async def _accessible_exam(exam_id: int, pg_db: AsyncSession, user: User) -> Exam:
    """Like _owned_exam, but also allows a student to read/attempt a
    teacher/admin-created exam suggested for their class. Editing questions
    still requires _owned_exam (creator-only)."""
    ex = (await pg_db.execute(select(Exam).where(Exam.id == exam_id))).scalar_one_or_none()
    if not ex or (ex.user_id != user.id and not _is_suggested_for(ex, user)):
        raise HTTPException(status_code=404, detail="Exam not found.")
    return ex


async def _questions(exam_id: int, pg_db: AsyncSession) -> list[Question]:
    return list((await pg_db.execute(
        select(Question).where(Question.exam_id == exam_id).order_by(Question.order_index)
    )).scalars().all())


# ── manual / hybrid exam building (teacher, super admin only) ──

@router.post("/exams/manual", summary="Start an empty exam shell to hand-build (manual + AI + OCR questions)")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def create_manual_exam(
    request: Request,
    req: CreateManualExamRequest,
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_teacher_superadmin),
):
    exam = Exam(
        user_id=current_user.id, created_by_role=current_user.role.value,
        class_name=req.class_name, subject=req.subject, book_id=req.book_id,
        chapter=req.chapter, title=req.title, exam_format="mixed", total_marks=0,
        time_limit_minutes=req.time_limit_minutes,
    )
    pg_db.add(exam)
    await pg_db.commit()
    await pg_db.refresh(exam)
    return {"exam_id": exam.id, "title": exam.title, "total_marks": 0, "num_questions": 0}


async def _recompute_total_marks(exam: Exam, pg_db: AsyncSession) -> int:
    qs = await _questions(exam.id, pg_db)
    exam.total_marks = sum(q.marks for q in qs)
    return exam.total_marks


@router.post("/exams/{exam_id}/questions", summary="Append a manually-authored (or OCR-reviewed) question")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def add_manual_question(
    request: Request,
    exam_id: int,
    body: ManualQuestionRequest,
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_teacher_superadmin),
):
    exam = await _owned_exam(exam_id, pg_db, current_user)
    qs = await _questions(exam_id, pg_db)
    next_order = (qs[-1].order_index + 1) if qs else 0

    if body.q_type == "mcq":
        opts = body.options[:4]
        if len(opts) != 4:
            raise HTTPException(status_code=422, detail="MCQ প্রশ্নে ঠিক ৪টি অপশন দিতে হবে।")
        ci = body.correct_index if 0 <= body.correct_index < 4 else 0
        q = Question(exam_id=exam.id, q_type="mcq", prompt=body.prompt, options=opts,
                     correct_option=ci, marks=body.marks, solution=body.solution, order_index=next_order)
    else:
        q = Question(exam_id=exam.id, q_type="written", prompt=body.prompt, options=None,
                     correct_option=None, marks=body.marks, solution=body.solution, order_index=next_order)
    pg_db.add(q)
    await pg_db.flush()
    await _recompute_total_marks(exam, pg_db)
    await pg_db.commit()
    return {"question_id": q.id, "total_marks": exam.total_marks}


@router.patch("/exams/{exam_id}/questions/{question_id}", summary="Edit a question")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def edit_question(
    request: Request,
    exam_id: int, question_id: int,
    body: ManualQuestionRequest,
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_teacher_superadmin),
):
    exam = await _owned_exam(exam_id, pg_db, current_user)
    q = (await pg_db.execute(select(Question).where(Question.id == question_id, Question.exam_id == exam.id))).scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="Question not found.")

    q.q_type = body.q_type
    q.prompt = body.prompt
    q.marks = body.marks
    q.solution = body.solution
    if body.q_type == "mcq":
        opts = body.options[:4]
        if len(opts) != 4:
            raise HTTPException(status_code=422, detail="MCQ প্রশ্নে ঠিক ৪টি অপশন দিতে হবে।")
        q.options = opts
        q.correct_option = body.correct_index if 0 <= body.correct_index < 4 else 0
    else:
        q.options = None
        q.correct_option = None
    await _recompute_total_marks(exam, pg_db)
    await pg_db.commit()
    return {"detail": "updated", "total_marks": exam.total_marks}


@router.delete("/exams/{exam_id}/questions/{question_id}", summary="Remove a question")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def delete_question(
    request: Request,
    exam_id: int, question_id: int,
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_teacher_superadmin),
):
    exam = await _owned_exam(exam_id, pg_db, current_user)
    q = (await pg_db.execute(select(Question).where(Question.id == question_id, Question.exam_id == exam.id))).scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="Question not found.")
    await pg_db.delete(q)
    await pg_db.flush()
    await _recompute_total_marks(exam, pg_db)
    await pg_db.commit()
    return {"detail": "deleted", "total_marks": exam.total_marks}


@router.post("/exams/{exam_id}/questions/generate", summary="AI-generate more questions into an existing exam")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def generate_more_questions(
    request: Request,
    exam_id: int,
    body: GenerateMoreQuestionsRequest,
    db: chromadb.Client = Depends(get_db),
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_teacher_superadmin),
):
    exam = await _owned_exam(exam_id, pg_db, current_user)
    if not exam.book_id or not exam.chapter:
        raise HTTPException(status_code=422, detail="এই exam-এর সাথে কোনো বই/অধ্যায় যুক্ত নেই — AI দিয়ে প্রশ্ন তৈরি করা যাবে না।")
    if body.num_mcq == 0 and body.num_written == 0:
        raise HTTPException(status_code=422, detail="অন্তত ১টি প্রশ্ন চাইতে হবে।")

    gen = QuestionGenerator(db)
    try:
        result = await gen.generate(
            book_id=exam.book_id, class_name=exam.class_name, chapter=exam.chapter,
            num_mcq=body.num_mcq, num_written=body.num_written, instruction=body.instruction,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.error(f"Exam question generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail="প্রশ্ন তৈরি করতে সমস্যা হয়েছে।")

    qs = await _questions(exam_id, pg_db)
    order = (qs[-1].order_index + 1) if qs else 0
    added = 0
    for m in result.mcqs:
        opts = m.options[:4] if m.options else []
        ci = m.correct_index if (m.options and 0 <= m.correct_index < len(opts)) else 0
        pg_db.add(Question(exam_id=exam.id, q_type="mcq", prompt=m.prompt, options=opts,
                           correct_option=ci, marks=m.marks or 1, solution=m.solution, order_index=order))
        order += 1; added += 1
    for w in result.written:
        pg_db.add(Question(exam_id=exam.id, q_type="written", prompt=w.prompt, options=None,
                           correct_option=None, marks=w.marks or 5, solution=w.solution, order_index=order))
        order += 1; added += 1
    await pg_db.flush()
    await _recompute_total_marks(exam, pg_db)
    await pg_db.commit()
    return {"added": added, "total_marks": exam.total_marks}


@router.post("/exams/questions/ocr-extract", summary="OCR a question photo into a draft (not saved — review before adding)")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def ocr_extract_question(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(require_teacher_superadmin),
):
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image too large (max 8 MB).")
    fmt = await asyncio.to_thread(_sniff_image_format, data)
    mime = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}.get(fmt or "")
    if not mime:
        raise HTTPException(status_code=400, detail="Only JPEG, PNG, or WEBP images are supported.")

    try:
        draft = await QuestionOCR().extract(image_bytes=data, mime_type=mime)
    except Exception as e:  # noqa: BLE001
        logger.error(f"Question OCR failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail="ছবি থেকে প্রশ্ন বুঝতে সমস্যা হয়েছে।")

    return {
        "q_type": draft.q_type, "prompt": draft.prompt, "options": draft.options,
        "correct_index": draft.correct_index, "marks": draft.marks, "solution": draft.solution,
    }


@router.get("/exams", summary="List my exams")
async def list_exams(pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    rows = (await pg_db.execute(
        select(Exam).where(Exam.user_id == current_user.id).order_by(Exam.created_at.desc())
    )).scalars().all()
    return {"exams": [{"exam_id": e.id, "title": e.title, "subject": e.subject, "chapter": e.chapter,
                        "class_name": e.class_name, "total_marks": e.total_marks, "format": e.exam_format,
                        "time_limit_minutes": e.time_limit_minutes,
                        "created_at": e.created_at.isoformat() if e.created_at else None} for e in rows]}


@router.get("/exams/suggested", summary="Teacher/admin-authored tests suggested for my class")
async def list_suggested_exams(pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    # Only meaningful for students; teachers/admins don't get suggestions.
    if current_user.role != UserRole.user or not current_user.class_name:
        return {"exams": []}

    rows = (await pg_db.execute(
        select(Exam).where(
            Exam.class_name == current_user.class_name,
            Exam.created_by_role.in_(["teacher", "super_admin"]),
            Exam.total_marks > 0,  # skip empty in-progress exam shells
        ).order_by(Exam.created_at.desc())
    )).scalars().all()

    exam_ids = [e.id for e in rows]
    # Only a GRADED (submitted) attempt counts as "already taken" — merely
    # opening/starting the exam creates an in_progress attempt row too, and
    # that alone must not mark it as done (was showing "দেওয়া হয়েছে" after
    # just viewing the exam, before answering anything). A teacher/admin
    # exam can only be graded once per student (see start_attempt's retake
    # lock), so the attempt_id here is stable — used by the frontend to open
    # the past result directly instead of trying (and failing) to restart it.
    graded_attempt_id: dict[int, int] = {}
    if exam_ids:
        for eid, aid in (await pg_db.execute(
            select(ExamAttempt.exam_id, ExamAttempt.id).where(
                ExamAttempt.exam_id.in_(exam_ids), ExamAttempt.user_id == current_user.id,
                ExamAttempt.status == "graded",
            )
        )).all():
            graded_attempt_id[eid] = aid

    return {"exams": [{
        "exam_id": e.id, "title": e.title, "subject": e.subject, "chapter": e.chapter,
        "class_name": e.class_name, "total_marks": e.total_marks, "format": e.exam_format,
        "time_limit_minutes": e.time_limit_minutes,
        "created_at": e.created_at.isoformat() if e.created_at else None,
        "already_attempted": e.id in graded_attempt_id,
        "attempt_id": graded_attempt_id.get(e.id),
    } for e in rows]}


@router.get("/exams/{exam_id}", summary="Get exam questions (answers hidden until graded)")
async def get_exam(exam_id: int, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    ex = await _accessible_exam(exam_id, pg_db, current_user)
    qs = await _questions(exam_id, pg_db)
    return {
        "exam_id": ex.id, "title": ex.title, "subject": ex.subject, "chapter": ex.chapter,
        "total_marks": ex.total_marks, "format": ex.exam_format,
        "time_limit_minutes": ex.time_limit_minutes,
        "questions": [{"id": q.id, "type": q.q_type, "prompt": q.prompt,
                       "options": q.options or [], "marks": q.marks} for q in qs],
    }


@router.post("/exams/{exam_id}/start", summary="Start (or resume) an attempt")
async def start_attempt(exam_id: int, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    ex = await _accessible_exam(exam_id, pg_db, current_user)

    # Retake rule: a teacher/admin-authored test (suggested to a class) may
    # only be taken once — re-opening it after grading must not let a student
    # who's already seen the graded answer key take it again for a better
    # score. A student's own self-created practice exam has no such limit —
    # unlimited retakes are the point of practice.
    # NOTE: .scalars().first() (not scalar_one_or_none()) below — a student
    # may already have multiple rows in either status from before the
    # resume/retake-lock behavior existed (every re-open used to insert a
    # fresh attempt), and scalar_one_or_none() raises MultipleResultsFound
    # instead of just picking one when more than one row matches.
    if ex.created_by_role in ("teacher", "super_admin"):
        graded = (await pg_db.execute(
            select(ExamAttempt).where(
                ExamAttempt.exam_id == ex.id, ExamAttempt.user_id == current_user.id,
                ExamAttempt.status == "graded",
            ).order_by(ExamAttempt.submitted_at.desc().nullslast())
        )).scalars().first()
        if graded:
            raise HTTPException(status_code=409, detail="এই পরীক্ষা ইতিমধ্যে জমা দেওয়া হয়েছে — পুনরায় দেওয়া যাবে না।")

    # Resume an existing in-progress attempt instead of spawning a new one
    # every time the student re-opens the exam (e.g. navigating away and
    # back) — keeps the original started_at so a time-limited exam's
    # countdown doesn't reset just by reopening it.
    existing = (await pg_db.execute(
        select(ExamAttempt).where(
            ExamAttempt.exam_id == ex.id, ExamAttempt.user_id == current_user.id,
            ExamAttempt.status == "in_progress",
        ).order_by(ExamAttempt.started_at.desc())
    )).scalars().first()
    att = existing or ExamAttempt(exam_id=ex.id, user_id=current_user.id, status="in_progress", total_marks=ex.total_marks)
    if not existing:
        pg_db.add(att)
        try:
            await pg_db.commit()
        except IntegrityError:
            # Lost a race against a concurrent "start" call (e.g. a
            # double-click) — the DB's partial unique index on
            # (exam_id, user_id) WHERE status='in_progress' rejected the
            # second insert. Roll back and use whichever attempt won.
            # NOTE: query by `exam_id` (the route param), not `ex.id` — a
            # rollback() expires every attribute on session objects, so
            # touching `ex.id` here would trigger a synchronous refresh and
            # crash with MissingGreenlet under async SQLAlchemy.
            await pg_db.rollback()
            att = (await pg_db.execute(
                select(ExamAttempt).where(
                    ExamAttempt.exam_id == exam_id, ExamAttempt.user_id == current_user.id,
                    ExamAttempt.status == "in_progress",
                ).order_by(ExamAttempt.started_at.desc())
            )).scalars().first()
            # `ex` is also expired by the rollback above — re-fetch it fresh
            # (by PK, cheap) since its time_limit_minutes is read below.
            ex = await _accessible_exam(exam_id, pg_db, current_user)
        else:
            await pg_db.refresh(att)
    return {
        "attempt_id": att.id,
        # started_at is stored naive (datetime.utcnow()) but IS a UTC instant —
        # append "Z" explicitly, or the frontend's `new Date(...)` parses the
        # bare string as LOCAL time (e.g. UTC+6 in Bangladesh), landing the
        # computed deadline hours in the past and auto-submitting instantly.
        "started_at": (att.started_at.isoformat() + "Z") if att.started_at else None,
        "time_limit_minutes": ex.time_limit_minutes,
    }


async def _owned_attempt(attempt_id: int, pg_db: AsyncSession, user: User) -> ExamAttempt:
    att = (await pg_db.execute(select(ExamAttempt).where(ExamAttempt.id == attempt_id))).scalar_one_or_none()
    if not att or att.user_id != user.id:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    return att


async def _upsert_answer(pg_db, attempt_id, question_id, **fields) -> None:
    # .scalars().first() (not scalar_one_or_none()) — defensive against
    # MultipleResultsFound if a duplicate ever slips through the race window
    # below on some other path.
    rec = (await pg_db.execute(select(AnswerRecord).where(
        AnswerRecord.attempt_id == attempt_id, AnswerRecord.question_id == question_id
    ))).scalars().first()
    if rec:
        for k, v in fields.items():
            setattr(rec, k, v)
        return

    # Insert inside a SAVEPOINT — if a concurrent request (e.g. a rapid
    # double-tap on an MCQ option) already inserted the same (attempt_id,
    # question_id) row a moment ago, the unique constraint added in
    # migration b7c8d9e0f1a2 rejects this one; roll back just the savepoint
    # (not the whole request) and fall back to updating the winner's row.
    try:
        async with pg_db.begin_nested():
            pg_db.add(AnswerRecord(attempt_id=attempt_id, question_id=question_id, **fields))
    except IntegrityError:
        rec = (await pg_db.execute(select(AnswerRecord).where(
            AnswerRecord.attempt_id == attempt_id, AnswerRecord.question_id == question_id
        ))).scalars().first()
        for k, v in fields.items():
            setattr(rec, k, v)


@router.post("/attempts/{attempt_id}/answer-mcq", summary="Answer an MCQ")
async def answer_mcq(attempt_id: int, body: McqAnswerRequest, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    att = await _owned_attempt(attempt_id, pg_db, current_user)
    if att.status != "in_progress":
        raise HTTPException(status_code=400, detail="Attempt already submitted.")
    await _upsert_answer(pg_db, att.id, body.question_id, mcq_choice=body.choice)
    await pg_db.commit()
    return {"detail": "saved"}


@router.post("/attempts/{attempt_id}/answer-written", summary="Upload a handwritten-answer photo")
async def answer_written(
    attempt_id: int,
    question_id: int = Form(...),
    file: UploadFile = File(...),
    pg_db: AsyncSession = Depends(get_pg_db),
    current_user: User = Depends(require_any_user),
):
    att = await _owned_attempt(attempt_id, pg_db, current_user)
    if att.status != "in_progress":
        raise HTTPException(status_code=400, detail="Attempt already submitted.")
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image too large (max 8 MB).")
    # Sniff real image bytes rather than trusting the client-supplied
    # Content-Type/filename, which are trivially spoofable.
    fmt = await asyncio.to_thread(_sniff_image_format, data)
    ext = _ALLOWED_IMAGE_EXTS.get(fmt or "")
    if not ext:
        raise HTTPException(status_code=400, detail="Only JPEG, PNG, or WEBP images are supported.")
    path = settings.UPLOAD_DIR / f"att{att.id}_q{question_id}.{ext}"
    await asyncio.to_thread(_write_file, path, data)
    await _upsert_answer(pg_db, att.id, question_id, image_path=str(path))
    await pg_db.commit()
    return {"detail": "uploaded"}


async def _update_weakness(pg_db, user_id, subject, chapter, fraction):
    if not subject:
        return
    # .scalars().first() (not scalar_one_or_none()) — Postgres treats each
    # NULL `chapter` as distinct under the unique constraint, so two
    # concurrent submits for a chapter-less subject could still both insert;
    # picking the most recently updated one defensively avoids a
    # MultipleResultsFound crash if that ever happens.
    w = (await pg_db.execute(select(StudentWeakness).where(
        StudentWeakness.user_id == user_id, StudentWeakness.subject == subject,
        StudentWeakness.chapter == chapter
    ).order_by(StudentWeakness.updated_at.desc()))).scalars().first()
    if not w:
        w = StudentWeakness(user_id=user_id, subject=subject, chapter=chapter, avg_score=0.0, attempts_count=0)
        pg_db.add(w)
    n = w.attempts_count
    w.avg_score = (w.avg_score * n + fraction) / (n + 1)
    w.attempts_count = n + 1
    w.level = "weak" if w.avg_score < 0.5 else ("ok" if w.avg_score < 0.75 else "strong")
    w.updated_at = datetime.utcnow()


@router.post("/attempts/{attempt_id}/submit", summary="Submit + grade the attempt")
@limiter.limit(settings.RATE_LIMIT_EXAM)
async def submit_attempt(request: Request, attempt_id: int, db: chromadb.Client = Depends(get_db), pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    att = await _owned_attempt(attempt_id, pg_db, current_user)
    if att.status == "graded":
        raise HTTPException(status_code=400, detail="Already graded.")

    # Atomically claim this attempt for grading — an UPDATE ... WHERE
    # status='in_progress' that only one of two concurrent submit() calls can
    # affect. Without this, both requests would pass the check above, both
    # grade and score, and both call _update_weakness (double-counting stats).
    claim = await pg_db.execute(
        sa_update(ExamAttempt).where(ExamAttempt.id == att.id, ExamAttempt.status == "in_progress")
        .values(status="grading")
    )
    await pg_db.commit()
    if claim.rowcount == 0:
        raise HTTPException(status_code=409, detail="এই পরীক্ষা ইতিমধ্যে জমা দেওয়ার প্রক্রিয়ায় আছে বা জমা হয়ে গেছে।")
    await pg_db.refresh(att)

    try:
        ex = await _accessible_exam(att.exam_id, pg_db, current_user)
        qs = {q.id: q for q in await _questions(att.exam_id, pg_db)}
        recs = list((await pg_db.execute(select(AnswerRecord).where(AnswerRecord.attempt_id == att.id))).scalars().all())
        rec_by_q = {r.question_id: r for r in recs}

        grader = AnswerGrader()
        score = 0.0
        for qid, q in qs.items():
            rec = rec_by_q.get(qid)
            if q.q_type == "mcq":
                if rec is None:
                    rec = AnswerRecord(attempt_id=att.id, question_id=qid); pg_db.add(rec)
                correct = rec.mcq_choice is not None and rec.mcq_choice == q.correct_option
                rec.is_correct = correct
                rec.awarded_marks = float(q.marks) if correct else 0.0
                rec.feedback = q.solution
                score += rec.awarded_marks
            else:  # written
                if rec is None or not rec.image_path:
                    if rec is None:
                        rec = AnswerRecord(attempt_id=att.id, question_id=qid); pg_db.add(rec)
                    rec.awarded_marks = 0.0; rec.is_correct = False
                    rec.feedback = "কোনো উত্তর জমা দেওয়া হয়নি।"
                    continue
                try:
                    img = await asyncio.to_thread(_read_file, rec.image_path)
                    if rec.image_path.endswith(("jpg", "jpeg")):
                        mime = "image/jpeg"
                    elif rec.image_path.endswith("webp"):
                        mime = "image/webp"
                    else:
                        mime = "image/png"
                    g = await grader.grade_written(image_bytes=img, mime_type=mime,
                                                   question_prompt=q.prompt, model_solution=q.solution or "", max_marks=q.marks)
                    rec.ocr_text = g.ocr_text
                    rec.awarded_marks = g.awarded_marks
                    rec.is_correct = g.awarded_marks >= q.marks * 0.5
                    rec.feedback = (f"**ভুল:** {g.mistakes}\n\n**সমাধান:** {g.solution}").strip()
                    score += g.awarded_marks
                except Exception as e:  # noqa: BLE001
                    logger.error(f"Grading failed q{qid}: {e}", exc_info=True)
                    rec.awarded_marks = 0.0
                    rec.feedback = "স্বয়ংক্রিয় মূল্যায়নে সমস্যা হয়েছে; শিক্ষক পুনরায় দেখবেন।"

        att.score = round(score, 2)
        att.status = "graded"
        att.submitted_at = datetime.utcnow()
        frac = (score / ex.total_marks) if ex.total_marks else 0.0
        await _update_weakness(pg_db, current_user.id, ex.subject, ex.chapter, frac)
        await pg_db.commit()
    except Exception:
        # Anything failing before the final commit — release the "grading"
        # claim so the attempt is resumable/retryable instead of stuck
        # forever. Issued as a fresh statement (not via the `att` ORM object)
        # since rollback() expires session objects — touching `att`'s
        # attributes here would trigger a sync refresh and crash under async.
        await pg_db.rollback()
        await pg_db.execute(sa_update(ExamAttempt).where(ExamAttempt.id == attempt_id).values(status="in_progress"))
        await pg_db.commit()
        raise
    return {"attempt_id": att.id, "score": att.score, "total_marks": ex.total_marks}


@router.get("/attempts/{attempt_id}/result", summary="Graded result breakdown")
async def attempt_result(attempt_id: int, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    att = await _owned_attempt(attempt_id, pg_db, current_user)
    ex = await _accessible_exam(att.exam_id, pg_db, current_user)
    qs = {q.id: q for q in await _questions(att.exam_id, pg_db)}
    recs = {r.question_id: r for r in (await pg_db.execute(select(AnswerRecord).where(AnswerRecord.attempt_id == att.id))).scalars().all()}
    items = []
    for qid, q in qs.items():
        r = recs.get(qid)
        items.append({
            "question_id": qid, "type": q.q_type, "prompt": q.prompt,
            "options": q.options or [], "correct_option": q.correct_option, "marks": q.marks,
            "your_choice": (r.mcq_choice if r else None),
            "your_answer_text": (r.ocr_text if r else None),
            "awarded_marks": (r.awarded_marks if r else None),
            "is_correct": (r.is_correct if r else None),
            "feedback": (r.feedback if r else None),
            "solution": q.solution,
        })
    return {"attempt_id": att.id, "status": att.status, "score": att.score,
            "total_marks": ex.total_marks, "title": ex.title, "items": items}
