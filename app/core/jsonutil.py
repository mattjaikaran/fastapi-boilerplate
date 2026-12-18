"""JSON helpers on the stdlib ``json`` module.

``dumps`` runs values through FastAPI's ``jsonable_encoder`` first, so
datetime, date and UUID serialize the same way they do in FastAPI response
bodies (ISO strings). Decimal becomes a float, or an int when it is integral
(``Decimal("10")`` -> ``10``).
"""

import codecs
import json
from typing import Any

from fastapi.encoders import jsonable_encoder


def _reject_constant(name: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {name}")


def loads(data: bytes | str) -> Any:
    """Parse JSON. Rejects NaN/Infinity literals and BOM, and requires UTF-8 bytes."""
    if isinstance(data, bytes):
        if data.startswith(codecs.BOM_UTF8):
            raise ValueError("UTF-8 BOM is not allowed")
        data = data.decode("utf-8")  # strict: raises UnicodeDecodeError
    return json.loads(data, parse_constant=_reject_constant)


def dumps(value: Any) -> str:
    """Serialize to compact JSON with raw UTF-8 characters (no \\u escapes)."""
    return json.dumps(
        jsonable_encoder(value),
        separators=(",", ":"),
        ensure_ascii=False,
    )
