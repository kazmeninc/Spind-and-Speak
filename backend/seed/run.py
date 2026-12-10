"""Idempotent reference-data seeding: categories, topics, achievements.

    python -m seed.run

Safe to run any number of times and on every deploy: rows are upserted on
their natural keys (category id, topic slug, achievement code), so re-running
never duplicates anything and picks up edits made to the JSON files.
User data is never touched.
"""
import asyncio
import json
import uuid
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import Achievement, Category, ChallengeType, Difficulty, Topic

DATA = Path(__file__).parent / "data"

# Topic ids are derived from the slug, so they are identical in every
# environment (handy for fixtures, support and cross-environment links).
TOPIC_NAMESPACE = uuid.UUID("6f1d2c1e-7a54-4b8e-9c3a-5e0b6d0a7f11")


def topic_uuid(slug: str) -> uuid.UUID:
    return uuid.uuid5(TOPIC_NAMESPACE, slug)


def load(name: str) -> list[dict]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def validate(categories: list[dict], topics: list[dict], achievements: list[dict]) -> None:
    """Fail fast on bad seed data instead of half-loading it."""
    slugs = {c["slug"] for c in categories}
    assert len(slugs) == len(categories), "duplicate category slug"
    difficulties = {d.value for d in Difficulty}
    challenges = {c.value for c in ChallengeType}
    seen_slugs: set[str] = set()
    seen_titles: set[str] = set()
    for t in topics:
        assert t["slug"] not in seen_slugs, f"duplicate topic slug {t['slug']}"
        title_key = " ".join(t["title"].lower().split())
        assert title_key not in seen_titles, f"duplicate topic title {t['slug']}"
        assert len(t["title"].strip()) >= 15, f"topic too short: {t['slug']}"
        assert t["category"] in slugs, f"unknown category for {t['slug']}"
        assert t["difficulty"] in difficulties, f"bad difficulty for {t['slug']}"
        assert t["challenge_type"] in challenges, f"bad challenge type for {t['slug']}"
        seen_slugs.add(t["slug"])
        seen_titles.add(title_key)
    codes = {a["code"] for a in achievements}
    assert len(codes) == len(achievements), "duplicate achievement code"


async def seed(db: AsyncSession) -> dict[str, int]:
    categories = load("categories.json")
    topics = load("topics.json")
    achievements = load("achievements.json")
    validate(categories, topics, achievements)

    for order, c in enumerate(categories, start=1):
        values = dict(
            name=c["name"], slug=c["slug"], description=c.get("description"),
            icon=c.get("icon"), display_order=order, is_active=True,
        )
        await db.execute(
            pg_insert(Category).values(id=c["id"], **values)
            .on_conflict_do_update(index_elements=[Category.id], set_=values)
        )
    category_ids = {c["slug"]: c["id"] for c in categories}
    # Explicit ids bypass the sequence; move it past them for future inserts.
    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('categories', 'id'), "
        "(SELECT max(id) FROM categories))"
    ))

    for t in topics:
        values = dict(
            title=t["title"].strip(), description=t.get("description"),
            category_id=category_ids[t["category"]],
            difficulty=Difficulty(t["difficulty"]),
            challenge_type=ChallengeType(t["challenge_type"]),
        )
        # is_active is deliberately not overwritten: a topic retired by an
        # operator stays retired across re-seeds.
        await db.execute(
            pg_insert(Topic).values(id=topic_uuid(t["slug"]), slug=t["slug"], **values)
            .on_conflict_do_update(
                index_elements=[Topic.slug], set_={**values, "updated_at": func.now()}
            )
        )

    for order, a in enumerate(achievements, start=1):
        values = dict(
            name=a["name"], description=a["description"], icon=a.get("icon"),
            metric=a["metric"], threshold=a["threshold"], display_order=order,
        )
        await db.execute(
            pg_insert(Achievement).values(code=a["code"], **values)
            .on_conflict_do_update(index_elements=[Achievement.code], set_=values)
        )

    await db.commit()
    return {
        "categories": (await db.execute(select(func.count(Category.id)))).scalar_one(),
        "topics": (await db.execute(select(func.count(Topic.id)))).scalar_one(),
        "achievements": (await db.execute(select(func.count(Achievement.id)))).scalar_one(),
    }


async def main() -> None:
    # Seeding writes reference data, so it uses the schema-owning role when one
    # is configured (the runtime role may be DML-only).
    engine = create_async_engine(get_settings().ddl_database_url)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            counts = await seed(db)
        print(
            f"Seed complete: {counts['categories']} categories, {counts['topics']} topics, "
            f"{counts['achievements']} achievements"
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
