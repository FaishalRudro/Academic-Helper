"""Add book_contents (full text + chapters for reading / exam-gen)

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-07-02 13:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'book_contents',
        sa.Column('book_id', sa.String(), primary_key=True, index=True),
        sa.Column('class_name', sa.String(), nullable=True, index=True),
        sa.Column('subject', sa.String(), nullable=True, index=True),
        sa.Column('full_markdown', sa.Text(), nullable=False),
        sa.Column('chapters', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('book_contents')
