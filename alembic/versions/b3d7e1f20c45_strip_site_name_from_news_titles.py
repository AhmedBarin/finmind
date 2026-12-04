"""strip the site name from Daily News Egypt titles

Revision ID: b3d7e1f20c45
Revises: a8e3f8c0ac80
Create Date: 2026-12-05 00:40:00

Titles were stored from the page title, which ends with " - Dailynewsegypt".
New titles drop it on ingestion; this cleans the stored ones. Data only, so
the downgrade leaves the titles as they are.
"""
from typing import Sequence, Union

from alembic import op


revision: str = "b3d7e1f20c45"
down_revision: Union[str, Sequence[str], None] = "a8e3f8c0ac80"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Same pattern as SITE_SUFFIX in app/news/sources/daily_news_preview.py.
PATTERN = r"\s+[-–|]\s*daily\s*news\s*egypt\s*$"


def upgrade() -> None:
    op.execute(
        f"""
        UPDATE news_articles
        SET title_original = regexp_replace(title_original, '{PATTERN}', '', 'i'),
            title_normalized = regexp_replace(title_normalized, '{PATTERN}', '', 'i')
        WHERE title_original ~* '{PATTERN}'
        """
    )


def downgrade() -> None:
    pass
