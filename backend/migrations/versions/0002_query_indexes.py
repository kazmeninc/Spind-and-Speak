"""Composite and partial indexes for the hot query paths.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10

  * ix_topics_filter                     random selection / catalogue filters
  * ix_speaking_sessions_user_created    "my sessions", newest first
  * ix_speaking_sessions_user_local_date statistics by calendar day
  * ix_speaking_sessions_user_open       find the user's unfinished session
                                         (partial: only CREATED / IN_PROGRESS rows)
  * ix_user_topic_history_user_selected  no-repeat lookups and history listing

Plain CREATE INDEX is fine while the tables are small. On a large, busy
production table build these with CREATE INDEX CONCURRENTLY instead
(op.get_context().autocommit_block()).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_topics_filter", "topics",
        ["is_active", "category_id", "difficulty", "challenge_type"], unique=False,
    )
    op.create_index(
        "ix_speaking_sessions_user_created", "speaking_sessions",
        ["user_id", "created_at"], unique=False,
    )
    op.create_index(
        "ix_speaking_sessions_user_local_date", "speaking_sessions",
        ["user_id", "local_date"], unique=False,
    )
    op.create_index(
        "ix_speaking_sessions_user_open", "speaking_sessions", ["user_id"], unique=False,
        postgresql_where=sa.text("session_status IN ('CREATED', 'IN_PROGRESS')"),
    )
    op.create_index(
        "ix_user_topic_history_user_selected", "user_topic_history",
        ["user_id", "selected_at"], unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_user_topic_history_user_selected", table_name="user_topic_history")
    op.drop_index("ix_speaking_sessions_user_open", table_name="speaking_sessions")
    op.drop_index("ix_speaking_sessions_user_local_date", table_name="speaking_sessions")
    op.drop_index("ix_speaking_sessions_user_created", table_name="speaking_sessions")
    op.drop_index("ix_topics_filter", table_name="topics")
