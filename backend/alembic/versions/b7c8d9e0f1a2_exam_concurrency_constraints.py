"""De-dupe and add concurrency-safety constraints for exam attempts/answers/weakness

Revision ID: b7c8d9e0f1a2
Revises: f6a7b8c9d0e1
Create Date: 2026-07-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7c8d9e0f1a2'
down_revision: Union[str, Sequence[str], None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # ── 1. De-dupe pre-existing data that would violate the new constraints ──
    # Multiple in_progress attempts accumulated per (exam_id, user_id) before
    # the resume-attempt behavior existed — keep only the most recent, delete
    # the rest (cascades to their answer_records, which are empty/abandoned).
    conn.execute(sa.text("""
        DELETE FROM exam_attempts a
        USING exam_attempts b
        WHERE a.status = 'in_progress' AND b.status = 'in_progress'
          AND a.exam_id = b.exam_id AND a.user_id = b.user_id
          AND (a.started_at, a.id) < (b.started_at, b.id)
    """))

    # Duplicate answer_records for the same (attempt_id, question_id) — keep
    # the highest id (most recent).
    conn.execute(sa.text("""
        DELETE FROM answer_records a
        USING answer_records b
        WHERE a.attempt_id = b.attempt_id AND a.question_id = b.question_id
          AND a.id < b.id
    """))

    # Duplicate student_weakness rows for the same (user_id, subject, chapter)
    # — keep the most recently updated.
    conn.execute(sa.text("""
        DELETE FROM student_weakness a
        USING student_weakness b
        WHERE a.user_id = b.user_id AND a.subject = b.subject
          AND a.chapter IS NOT DISTINCT FROM b.chapter
          AND (a.updated_at, a.id) < (b.updated_at, b.id)
    """))

    # ── 2. Add the constraints ──
    op.create_index(
        "ix_one_in_progress_attempt_per_user_exam",
        "exam_attempts", ["exam_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'in_progress'"),
    )
    op.create_unique_constraint(
        "uq_answer_records_attempt_question", "answer_records", ["attempt_id", "question_id"],
    )
    op.create_unique_constraint(
        "uq_student_weakness_user_subject_chapter", "student_weakness", ["user_id", "subject", "chapter"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_student_weakness_user_subject_chapter", "student_weakness", type_="unique")
    op.drop_constraint("uq_answer_records_attempt_question", "answer_records", type_="unique")
    op.drop_index("ix_one_in_progress_attempt_per_user_exam", table_name="exam_attempts")
