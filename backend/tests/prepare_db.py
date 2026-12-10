"""Create (if needed) and wipe the dedicated test database.

Run as a subprocess by tests/conftest.py before the suite starts. Refuses to
touch any database whose name does not end in `_test`.
"""
import asyncio
import os
import sys

import asyncpg
from sqlalchemy.engine import make_url


async def main() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    name = url.database or ""
    if not name.endswith("_test"):
        sys.exit(f"Refusing to prepare non-test database {name!r}")

    connect = dict(host=url.host, port=url.port or 5432, user=url.username,
                   password=url.password)
    admin = await asyncpg.connect(database="postgres", **connect)
    try:
        exists = await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if not exists:
            await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()

    conn = await asyncpg.connect(database=name, **connect)
    try:
        # Fresh schema every run, so the migrations are exercised from scratch.
        await conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        await conn.execute("CREATE SCHEMA public")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
