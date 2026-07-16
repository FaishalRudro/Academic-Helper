"""Add exam tables (exams, questions, attempts, answers, weakness)

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-07-02 14:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'exams',
        sa.Column('id', sa.Integer(), primary_key=True, index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('created_by_role', sa.String(), nullable=False),
        sa.Column('class_name', sa.String(), nullable=True, index=True),
        sa.Column('subject', sa.String(), nullable=True),
        sa.Column('book_id', sa.String(), nullable=True),
        sa.Column('chapter', sa.String(), nullable=True),
        sa.Column('title', sa.String(), nullable=True),
        sa.Column('exam_format', sa.String(), nullable=False),
        sa.Column('total_marks', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_table(
        'questions',
        sa.Column('id', sa.Integer(), primary_key=True, index=True),
        sa.Column('exam_id', sa.Integer(), sa.ForeignKey('exams.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('q_type', sa.String(), nullable=False),
        sa.Column('prompt', sa.Text(), nullable=False),
        sa.Column('options', sa.JSON(), nullable=True),
        sa.Column('correct_option', sa.Integer(), nullable=True),
        sa.Column('marks', sa.Integer(), nullable=False),
        sa.Column('solution', sa.Text(), nullable=True),
        sa.Column('order_index', sa.Integer(), nullable=False),
    )
    op.create_table(
        'exam_attempts',
        sa.Column('id', sa.Integer(), primary_key=True, index=True),
        sa.Column('exam_id', sa.Integer(), sa.ForeignKey('exams.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('score', sa.Float(), nullable=True),
        sa.Column('total_marks', sa.Integer(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('submitted_at', sa.DateTime(), nullable=True),
    )
    op.create_table(
        'answer_records',
        sa.Column('id', sa.Integer(), primary_key=True, index=True),
        sa.Column('attempt_id', sa.Integer(), sa.ForeignKey('exam_attempts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('question_id', sa.Integer(), sa.ForeignKey('questions.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('mcq_choice', sa.Integer(), nullable=True),
        sa.Column('image_path', sa.String(), nullable=True),
        sa.Column('ocr_text', sa.Text(), nullable=True),
        sa.Column('awarded_marks', sa.Float(), nullable=True),
        sa.Column('is_correct', sa.Boolean(), nullable=True),
        sa.Column('feedback', sa.Text(), nullable=True),
    )
    op.create_table(
        'student_weakness',
        sa.Column('id', sa.Integer(), primary_key=True, index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('subject', sa.String(), nullable=False, index=True),
        sa.Column('chapter', sa.String(), nullable=True),
        sa.Column('avg_score', sa.Float(), nullable=False),
        sa.Column('attempts_count', sa.Integer(), nullable=False),
        sa.Column('level', sa.String(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('student_weakness')
    op.drop_table('answer_records')
    op.drop_table('exam_attempts')
    op.drop_table('questions')
    op.drop_table('exams')
