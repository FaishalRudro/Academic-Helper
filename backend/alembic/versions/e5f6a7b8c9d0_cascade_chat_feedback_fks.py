"""Add ondelete=CASCADE to chat_sessions/chat_messages/feedbacks FKs

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-07-06 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint('chat_sessions_user_id_fkey', 'chat_sessions', type_='foreignkey')
    op.create_foreign_key(
        'chat_sessions_user_id_fkey', 'chat_sessions', 'users',
        ['user_id'], ['id'], ondelete='CASCADE',
    )

    op.drop_constraint('chat_messages_session_id_fkey', 'chat_messages', type_='foreignkey')
    op.create_foreign_key(
        'chat_messages_session_id_fkey', 'chat_messages', 'chat_sessions',
        ['session_id'], ['id'], ondelete='CASCADE',
    )

    op.drop_constraint('feedbacks_message_id_fkey', 'feedbacks', type_='foreignkey')
    op.create_foreign_key(
        'feedbacks_message_id_fkey', 'feedbacks', 'chat_messages',
        ['message_id'], ['id'], ondelete='CASCADE',
    )

    op.drop_constraint('feedbacks_teacher_id_fkey', 'feedbacks', type_='foreignkey')
    op.create_foreign_key(
        'feedbacks_teacher_id_fkey', 'feedbacks', 'users',
        ['teacher_id'], ['id'], ondelete='CASCADE',
    )


def downgrade() -> None:
    op.drop_constraint('feedbacks_teacher_id_fkey', 'feedbacks', type_='foreignkey')
    op.create_foreign_key(
        'feedbacks_teacher_id_fkey', 'feedbacks', 'users',
        ['teacher_id'], ['id'],
    )

    op.drop_constraint('feedbacks_message_id_fkey', 'feedbacks', type_='foreignkey')
    op.create_foreign_key(
        'feedbacks_message_id_fkey', 'feedbacks', 'chat_messages',
        ['message_id'], ['id'],
    )

    op.drop_constraint('chat_messages_session_id_fkey', 'chat_messages', type_='foreignkey')
    op.create_foreign_key(
        'chat_messages_session_id_fkey', 'chat_messages', 'chat_sessions',
        ['session_id'], ['id'],
    )

    op.drop_constraint('chat_sessions_user_id_fkey', 'chat_sessions', type_='foreignkey')
    op.create_foreign_key(
        'chat_sessions_user_id_fkey', 'chat_sessions', 'users',
        ['user_id'], ['id'],
    )
