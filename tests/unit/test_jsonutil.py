"""Pin JSON output of app.core.jsonutil (stdlib json, replacing orjson)."""

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.core.jsonutil import dumps, loads
from app.core.middleware.response_envelope import ResponseEnvelopeMiddleware


def test_dumps_datetime_is_iso_with_offset():
    value = {"at": datetime(2024, 1, 2, 3, 4, 5, 678901, tzinfo=UTC)}
    assert dumps(value) == '{"at":"2024-01-02T03:04:05.678901+00:00"}'


def test_dumps_naive_datetime_has_no_offset():
    assert (
        dumps({"at": datetime(2024, 1, 2, 3, 4, 5)}) == '{"at":"2024-01-02T03:04:05"}'
    )


def test_dumps_date_is_iso_date():
    assert dumps({"day": date(2024, 1, 2)}) == '{"day":"2024-01-02"}'


def test_dumps_decimal_is_float():
    assert dumps({"price": Decimal("19.50")}) == '{"price":19.5}'


def test_dumps_uuid_is_string():
    value = UUID("12345678-1234-5678-1234-567812345678")
    assert dumps({"id": value}) == '{"id":"12345678-1234-5678-1234-567812345678"}'


def test_dumps_unicode_is_raw_utf8_not_escaped():
    assert dumps({"name": "héllo ✓"}) == '{"name":"héllo ✓"}'


def test_dumps_is_compact():
    assert dumps({"a": [1, 2], "b": None}) == '{"a":[1,2],"b":null}'


def test_loads_unicode_escape_and_raw_utf8():
    assert loads('{"name":"\\u00e9t\\u00e9"}') == {"name": "été"}
    assert loads('{"name":"héllo"}'.encode()) == {"name": "héllo"}


@pytest.mark.parametrize("body", [b"{bad", b"", b"{'a': 1}", b'{"a":1,}'])
def test_loads_malformed_raises_value_error(body):
    with pytest.raises(ValueError):
        loads(body)


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "[NaN]"])
def test_loads_rejects_nan_and_infinity(literal):
    with pytest.raises(ValueError, match="Invalid JSON constant"):
        loads(literal)


async def _items(request):
    return JSONResponse({"name": "héllo", "n": 1})


async def _error(request):
    return JSONResponse({"detail": "nope"}, status_code=404)


async def _text(request):
    return PlainTextResponse("plain")


def _envelope_client() -> TestClient:
    app = Starlette(
        routes=[
            Route("/items", _items),
            Route("/error", _error),
            Route("/text", _text),
        ]
    )
    app.add_middleware(ResponseEnvelopeMiddleware)
    return TestClient(app)


def test_envelope_wraps_success_with_raw_unicode():
    response = _envelope_client().get("/items")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    body = response.content.decode("utf-8")
    assert re.fullmatch(
        r'\{"success":true,"data":\{"name":"héllo","n":1\},'
        r'"requestId":null,"timestamp":"[^"]+"\}',
        body,
    )
    assert int(response.headers["content-length"]) == len(response.content)


def test_envelope_marks_errors_and_keeps_payload():
    response = _envelope_client().get("/error")
    assert response.status_code == 404
    payload = response.json()
    assert payload["success"] is False
    assert payload["data"] == {"detail": "nope"}


def test_envelope_passes_non_json_through():
    response = _envelope_client().get("/text")
    assert response.text == "plain"
    assert response.headers["content-type"].startswith("text/plain")


@pytest.mark.asyncio
async def test_cache_json_round_trip_pins_stored_string(monkeypatch):
    import app.services.cache as cache

    class FakeRedis:
        def __init__(self):
            self.store: dict[str, str] = {}

        async def set(self, key, value):
            self.store[key] = value

        async def setex(self, key, _expire, value):
            self.store[key] = value

        async def get(self, key):
            return self.store.get(key)

    fake = FakeRedis()
    monkeypatch.setattr(cache, "get_redis", lambda: fake)
    service = cache.CacheService()

    value = {
        "at": datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC),
        "day": date(2024, 1, 2),
        "price": Decimal("1.5"),
        "id": UUID("12345678-1234-5678-1234-567812345678"),
        "name": "héllo",
    }
    await service.set_json("k", value, expire=60)
    assert fake.store["k"] == (
        '{"at":"2024-01-02T03:04:05+00:00","day":"2024-01-02","price":1.5,'
        '"id":"12345678-1234-5678-1234-567812345678","name":"héllo"}'
    )
    assert await service.get_json("k") == {
        "at": "2024-01-02T03:04:05+00:00",
        "day": "2024-01-02",
        "price": 1.5,
        "id": "12345678-1234-5678-1234-567812345678",
        "name": "héllo",
    }
    assert await service.get_json("missing") is None


@pytest.mark.asyncio
async def test_rabbitmq_publish_body_is_compact_utf8_json(monkeypatch):
    pytest.importorskip("aio_pika")
    import app.services.messaging.rabbitmq as rabbitmq

    sent = {}

    class FakeExchange:
        async def publish(self, message, routing_key):
            sent["body"] = message.body
            sent["content_type"] = message.content_type
            sent["routing_key"] = routing_key

    async def fake_channel():
        return None, FakeExchange()

    monkeypatch.setattr(rabbitmq, "_get_channel", fake_channel)
    await rabbitmq.publish("orders.created", {"name": "héllo", "n": [1, 2]})

    assert sent["body"] == '{"name":"héllo","n":[1,2]}'.encode()
    assert sent["content_type"] == "application/json"
    assert sent["routing_key"] == "orders.created"
    assert json.loads(sent["body"]) == {"name": "héllo", "n": [1, 2]}
