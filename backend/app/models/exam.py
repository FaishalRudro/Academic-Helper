from sqlalchemy import Column, Integer, String, Text, JSON, DateTime, ForeignKey, Float, Boolean, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.postgres import Base


class Exam(Base):
    """An exam (set of questions) for a subject+chapter. Created by a student for
    self-practice, or by a teacher/admin for reuse."""
    __tablename__ = "exams"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_role = Column(String, nullable=False, default="user")
    class_name = Column(String, nullable=True, index=True)
    subject = Column(String, nullable=True)          # book_name
    book_id = Column(String, nullable=True)
    chapter = Column(String, nullable=True)
    title = Column(String, nullable=True)
    exam_format = Column(String, nullable=False, default="mixed")  # mcq | written | mixed
    total_marks = Column(Integer, nullable=False, default=0)
    # Optional time limit for an attempt, in minutes. Always optional — a
    # student setting up their own practice exam may or may not want a timer,
    # and a teacher/admin building a class test may or may not want to fix one.
    time_limit_minutes = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    questions = relationship("Question", back_populates="exam", cascade="all, delete", order_by="Question.order_index")


class Question(Base):
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, index=True)
    exam_id = Column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True)
    q_type = Column(String, nullable=False)          # mcq | written
    prompt = Column(Text, nullable=False)            # markdown (may contain $..$ math)
    options = Column(JSON, nullable=True)            # list[str] for mcq
    correct_option = Column(Integer, nullable=True)  # index into options (mcq)
    marks = Column(Integer, nullable=False, default=1)
    solution = Column(Text, nullable=True)           # model solution / rubric
    order_index = Column(Integer, nullable=False, default=0)

    exam = relationship("Exam", back_populates="questions")


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"

    id = Column(Integer, primary_key=True, index=True)
    exam_id = Column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String, nullable=False, default="in_progress")  # in_progress | submitted | graded
    score = Column(Float, nullable=True)
    total_marks = Column(Integer, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    submitted_at = Column(DateTime, nullable=True)

    answers = relationship("AnswerRecord", cascade="all, delete")

    __table_args__ = (
        # At most one IN-PROGRESS attempt per (exam, user) at the DB level —
        # closes the race where two rapid "start" calls both see no existing
        # attempt and both insert one. A partial index (not a plain unique
        # constraint) because graded/past attempts for the same exam+user are
        # expected and fine to have many of (self-practice retakes).
        Index(
            "ix_one_in_progress_attempt_per_user_exam",
            "exam_id", "user_id",
            unique=True,
            postgresql_where=(status == "in_progress"),
        ),
    )


class AnswerRecord(Base):
    __tablename__ = "answer_records"

    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(Integer, ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True)
    mcq_choice = Column(Integer, nullable=True)      # chosen option index
    image_path = Column(String, nullable=True)       # handwritten-answer photo (written)
    ocr_text = Column(Text, nullable=True)           # extracted text
    awarded_marks = Column(Float, nullable=True)
    is_correct = Column(Boolean, nullable=True)
    feedback = Column(Text, nullable=True)           # mistakes + solution (markdown)

    # One answer row per question per attempt — prevents a duplicate row (and
    # a later MultipleResultsFound crash in _upsert_answer) if the same
    # answer is submitted twice concurrently.
    __table_args__ = (UniqueConstraint("attempt_id", "question_id", name="uq_answer_records_attempt_question"),)


class StudentWeakness(Base):
    """Per-student, per-subject/chapter rolling performance → drives the assistant."""
    __tablename__ = "student_weakness"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject = Column(String, nullable=False, index=True)
    chapter = Column(String, nullable=True)
    avg_score = Column(Float, nullable=False, default=0.0)   # 0..1
    attempts_count = Column(Integer, nullable=False, default=0)
    level = Column(String, nullable=False, default="ok")     # strong | ok | weak
    updated_at = Column(DateTime, default=datetime.utcnow)

    # One rolling-average row per (user, subject, chapter) — note Postgres
    # treats each NULL `chapter` as distinct, so this doesn't fully dedupe
    # chapter-less rows under a race, but covers the common case.
    __table_args__ = (UniqueConstraint("user_id", "subject", "chapter", name="uq_student_weakness_user_subject_chapter"),)
