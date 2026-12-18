import pytest

from app.core.jsonutil import loads


@pytest.mark.parametrize(
    "body",
    [
        b'\xef\xbb\xbf{"a": 1}',  # UTF-8 BOM
        '{"a": 1}'.encode("utf-16"),  # UTF-16 with BOM
        b'{"a": "\xff"}',  # invalid UTF-8
        b"NaN",
        b'{"x": Infinity}',
    ],
)
def test_loads_rejects_inputs_orjson_rejected(body):
    with pytest.raises(ValueError):
        loads(body)


def test_loads_accepts_plain_utf8_bytes():
    assert loads('{"a": "é"}'.encode()) == {"a": "é"}
