import json

import pytest

from hitman.assertions import run_tests
from hitman.models import Request, Response
from hitman.storage import Storage, StorageError
from hitman.variables import resolve_request

DATA = {
    "user": {"name": "Ada", "active": True, "email": None},
    "items": [{"id": 1}, {"id": 2}],
    "tags": ["a", 1],
}


def response(text=None):
    return Response(
        status=200,
        reason="OK",
        headers=[("Content-Type", "application/json")],
        text=json.dumps(DATA) if text is None else text,
        elapsed_ms=120.5,
        size=1,
    )


@pytest.mark.parametrize(
    "line",
    [
        "status == 200",
        "status < 300",
        "time <= 500",
        "body contains Ada",
        "header content-type contains json",
        "header X-Nope missing",
        'json user.name == "Ada"',
        "json user.name == Ada",
        "json user.active == true",
        "json user.active != 1",
        "json user.email exists",
        "json user.email == null",
        "json user.phone missing",
        "json items[1].id == 2",
        "json items[9] missing",
        "json $.items.length == 2",
        "json tags contains a",
        "json tags != []",
        "json user contains name",
        'json user.name == "Ada"  ',
    ],
)
def test_passes(line):
    (result,) = run_tests([line], response())
    assert result.passed, result.detail


@pytest.mark.parametrize(
    ("line", "detail"),
    [
        ("status == 404", "got 200"),
        ("json user.phone == 1", "got nothing"),
        ("json user.name > 5", "cannot compare"),
        ("json tags contains true", "got"),
        ("status == ok", "number"),
        ("status contains 2", "contains needs"),
        ("json == 1", "need a name"),
        ("status foo == 1", "take none"),
        ("status ==", "wrong number"),
        ("json a[b] == 1", "invalid path"),
        ("whatever", "cannot understand"),
    ],
)
def test_fails_with_reason(line, detail):
    (result,) = run_tests([line], response())
    assert not result.passed
    assert detail in result.detail


def test_non_json_response_and_skipped_lines():
    results = run_tests(["", "# status == 1", "json a exists"], response("<html>"))
    assert [(r.passed, r.detail) for r in results] == [(False, "response is not JSON")]


def test_variables_and_storage(tmp_path):
    request = Request(name="r", url="x", tests=["json id == {{id}}", "# {{nope}}"])
    assert resolve_request(request, {"id": "7"}).tests == ["json id == 7"]
    storage = Storage(tmp_path)
    storage.save_request("api", request)
    assert storage.load_request("api", "r") == request
    (tmp_path / "collections" / "api" / "bad.yaml").write_text("tests: status == 200")
    with pytest.raises(StorageError):
        storage.load_request("api", "bad")
