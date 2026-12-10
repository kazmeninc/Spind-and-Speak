"""One-off tool: convert the frontend topic bank (src/data/topics.ts) into
backend/seed/data/topics.json so the API serves the exact same curated bank.

Usage (from repo root or backend/):
    python backend/scripts/import_frontend_topics.py

The generated JSON is committed; the seed script reads only the JSON.
"""
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
SOURCE = BACKEND.parent / "src" / "data" / "topics.ts"
TARGET = BACKEND / "seed" / "data" / "topics.json"
CATEGORIES = BACKEND / "seed" / "data" / "categories.json"

ENTRY = re.compile(
    r"\{\s*id:\s*'(?P<id>[^']+)',\s*"
    r"prompt:\s*(?P<q>['\"])(?P<prompt>.*?)(?P=q),\s*"
    r"category:\s*'(?P<category>[^']+)',\s*"
    r"difficulty:\s*'(?P<difficulty>[^']+)',\s*"
    r"lens:\s*'(?P<lens>[^']+)',\s*\}",
    re.S,
)


def main() -> int:
    text = SOURCE.read_text(encoding="utf-8")
    categories = {c["name"]: c for c in json.loads(CATEGORIES.read_text())}
    topics, seen_ids, seen_prompts = [], set(), set()
    for m in ENTRY.finditer(text):
        prompt = m["prompt"].replace("\\'", "'").replace('\\"', '"').strip()
        cat = categories.get(m["category"])
        if cat is None:
            print(f"Unknown category {m['category']!r} for {m['id']}", file=sys.stderr)
            return 1
        if m["id"] in seen_ids or prompt.lower() in seen_prompts:
            print(f"Duplicate topic: {m['id']}", file=sys.stderr)
            return 1
        seen_ids.add(m["id"])
        seen_prompts.add(prompt.lower())
        topics.append({
            "slug": m["id"],
            "title": prompt,
            "category": cat["slug"],
            "difficulty": m["difficulty"],
            "challenge_type": m["lens"],
        })
    declared = len(re.findall(r"\bid:\s*'", text))
    if declared != len(topics):
        print(f"Parsed {len(topics)} of {declared} entries", file=sys.stderr)
        return 1
    TARGET.write_text(json.dumps(topics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(topics)} topics to {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
