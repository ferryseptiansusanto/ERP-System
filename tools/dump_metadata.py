"""Dump schema metadata as deterministic PostgreSQL DDL.

Used to prove that a model refactor (for example splitting ``model/models.py``
into per-domain modules) produces byte-identical DDL. Run before and after the
refactor and diff the output:

    uv run python tools/dump_metadata.py before.sql
    uv run python tools/dump_metadata.py after.sql
    git diff --no-index -- before.sql after.sql
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:  # ``model`` becomes a regular package once the split lands.
    from model import Base  # noqa: E402
except ImportError:  # pragma: no cover - pre-split layout (namespace package)
    from model.models import Base  # noqa: E402


def dump() -> str:
    metadata = Base.metadata
    dialect = postgresql.dialect()
    chunks: list[str] = [f"-- tables: {len(metadata.tables)}"]

    for table_name in sorted(metadata.tables):
        table = metadata.tables[table_name]
        chunks.append(str(CreateTable(table).compile(dialect=dialect)))
        for index in sorted(table.indexes, key=lambda item: item.name or ""):
            chunks.append(str(CreateIndex(index).compile(dialect=dialect)))

    enum_types = {}
    for table in metadata.tables.values():
        for column in table.columns:
            column_type = column.type
            if isinstance(column_type, SAEnum) and column_type.name:
                enum_types[column_type.name] = sorted(
                    str(value) for value in column_type.enums
                )
    for enum_name in sorted(enum_types):
        chunks.append(f"-- enum {enum_name}: {', '.join(enum_types[enum_name])}")

    return "\n".join(chunks) + "\n"


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    payload = dump()
    if target is None:
        sys.stdout.write(payload)
    else:
        target.write_text(payload, encoding="utf-8")
        print(f"wrote {target} ({len(payload)} bytes)")
