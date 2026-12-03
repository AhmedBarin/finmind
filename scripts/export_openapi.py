"""Write the FastAPI OpenAPI schema to frontend/openapi.json.

Run after changing API contracts, then regenerate the TypeScript types:

    uv run python scripts/export_openapi.py
    cd frontend && npm run api:types
"""

import json
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused/unused")
os.environ.setdefault("JWT_SECRET_KEY", "openapi-export-only-not-a-real-secret-key")

from app.main import app  # noqa: E402

REF = "#/components/schemas/"


def _refs(node: object, found: set[str]) -> set[str]:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith(REF):
            found.add(ref[len(REF):])
        for value in node.values():
            _refs(value, found)
    elif isinstance(node, list):
        for value in node:
            _refs(value, found)
    return found


def _closure(names: set[str], schemas: dict) -> set[str]:
    seen: set[str] = set()
    todo = list(names)
    while todo:
        name = todo.pop()
        if name in seen or name not in schemas:
            continue
        seen.add(name)
        todo.extend(_refs(schemas[name], set()) - seen)
    return seen


def mark_response_fields_required(spec: dict) -> dict:
    """Pydantic always serializes every field, so in schemas reachable from a
    response a field with a default is still present. Marking them required
    gives the generated TypeScript types non-optional response fields."""
    schemas = spec["components"]["schemas"]
    roots: set[str] = set()
    for path in spec["paths"].values():
        for op in path.values():
            for response in op.get("responses", {}).values():
                _refs(response, roots)
    for name in _closure(roots, schemas):
        props = schemas[name].get("properties")
        if props:
            schemas[name]["required"] = list(props)
    return spec


out = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"
spec = mark_response_fields_required(app.openapi())
out.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Wrote {out}")
