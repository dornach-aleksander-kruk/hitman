import json

import pytest

from hitman.importer import ImportFailedError, import_postman, parse_typed_paths
from hitman.models import Auth, KeyValue, Request
from hitman.storage import Storage

BEARER = {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}"}]}


def collection(*items, **extra):
    return {"info": {"name": "My API"}, "item": list(items), **extra}


def item(name="r", **request):
    return {"name": name, "request": {"method": "GET", "url": "http://x", **request}}


@pytest.fixture
def run(tmp_path):
    """Import documents and return the storage with the summary."""
    storage = Storage(tmp_path / "data")

    def run(*documents):
        paths = []
        for number, document in enumerate(documents):
            path = tmp_path / f"{number}.json"
            path.write_text(json.dumps(document))
            paths.append(path)
        return storage, import_postman(paths, storage)

    return run


def test_converts_a_whole_request(run):
    users = {
        "name": "Users",
        "item": [
            {
                "name": "GET /users/:id",
                "request": {
                    "method": "POST",
                    "header": [
                        {"key": "X-A", "value": "1"},
                        {"key": "X-B", "value": "2", "disabled": True},
                    ],
                    "url": {
                        "raw": "{{base}}/users/:id/:part?q=a%20b",
                        "query": [
                            {"key": "q", "value": "a%20b"},
                            {"key": "off", "value": None, "disabled": True},
                        ],
                        "variable": [{"key": "id", "value": "7"}, {"key": "part", "value": ""}],
                    },
                    "body": {
                        "mode": "raw",
                        "raw": '{"a": 1}',
                        "options": {"raw": {"language": "json"}},
                    },
                },
                "event": [
                    {
                        "listen": "test",
                        "script": {"exec": ["pm.response.to.have.status(201);"]},
                    }
                ],
            }
        ],
    }
    storage, summary = run(collection(users, auth=BEARER))
    assert storage.list_collections() == ["My API - Users"]
    assert storage.load_request("My API - Users", "GET -users--id") == Request(
        name="GET -users--id",
        method="POST",
        url="{{base}}/users/7/{{part}}",
        params=[KeyValue("q", "a b"), KeyValue("off", "", enabled=False)],
        headers=[KeyValue("X-A", "1"), KeyValue("X-B", "2", enabled=False)],
        auth=Auth("bearer", token="{{token}}"),
        body_type="json",
        body='{"a": 1}',
        tests=["status == 201"],
    )
    assert "Path variables" in summary


@pytest.mark.parametrize(
    ("auth", "expected"),
    [
        ({"type": "noauth"}, Request("r", url="http://x")),
        (
            {"type": "bearer", "bearer": {"token": "t"}},
            Request("r", url="http://x", auth=Auth("bearer", "t")),
        ),  # noqa: E501
        (
            {
                "type": "apikey",
                "apikey": [{"key": "key", "value": "X-Key"}, {"key": "value", "value": "v"}],
            },  # noqa: E501
            Request("r", url="http://x", headers=[KeyValue("X-Key", "v")]),
        ),
    ],
)
def test_auth_overrides_inherited(run, auth, expected):
    storage, _ = run(collection(item(auth=auth), auth=BEARER))
    assert storage.load_request("My API", "r") == expected


def test_other_bodies(run):
    form = {
        "mode": "urlencoded",
        "urlencoded": [{"key": "a", "value": "1"}, {"key": "b", "value": "2", "disabled": True}],
    }  # noqa: E501
    graphql = {"mode": "graphql", "graphql": {"query": "{ me }", "variables": '{"a": {{id}}}'}}
    upload = {"mode": "formdata", "formdata": [{"key": "f", "type": "file", "src": "a.png"}]}
    storage, summary = run(
        collection(
            item("form", method="POST", body=form),
            item("graphql", method="POST", body=graphql),
            item("upload", method="POST", body=upload),
            item("leftover", body=form),
        )
    )
    assert storage.load_request("My API", "form").body == "a=1\n# b=2"
    assert '"variables": {"a": {{id}}}' in storage.load_request("My API", "graphql").body
    assert storage.load_request("My API", "leftover").body_type == "none"
    assert "multipart" in summary and "My API / upload" in summary


def test_environments_get_collection_variables_and_win(run):
    variables = [{"key": "base", "value": "default"}, {"key": "page", "value": 2}]
    dev = {
        "name": "dev",
        "values": [
            {"key": "base", "value": "http://dev", "enabled": True},
            {"key": "old", "value": "x", "enabled": False},
        ],
    }
    storage, _ = run(collection(item(), variable=variables), dev)
    assert storage.list_environments() == ["dev"]
    assert storage.load_environment("dev").variables == {"base": "http://dev", "page": "2"}


def test_never_overwrites(run):
    first = collection(
        item("a", url="http://one"), item("A", url="http://two"), variable=[{"key": "x"}]
    )
    storage, _ = run(first)
    run(first)
    assert storage.list_collections() == ["My API", "My API (2)"]
    assert storage.list_requests("My API") == ["A (2)", "a"]
    assert storage.list_environments() == ["My API", "My API (2)"]


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ({"requests": []}, "Collection v2.1"),
        ({"foo": 1}, "not a Postman"),
        ([1], "not a Postman"),
        (collection({"name": "x", "request": 5}), "damaged"),
        (collection(item(method="PROPFIND")), "PROPFIND"),
    ],
)
def test_bad_file_imports_nothing(run, tmp_path, document, message):
    with pytest.raises(ImportFailedError, match=message):
        run(collection(item()) if message != "PROPFIND" else document, document)
    assert not (tmp_path / "data").exists()


def test_string_scripts_and_requests(run):
    storage, _ = run(
        collection(
            {
                "name": "r",
                "request": "http://x/a?b=1",
                "event": {"listen": "test", "script": "pm.response.to.have.status(204)"},
            }
        )
    )
    request = storage.load_request("My API", "r")
    assert (request.url, request.params) == ("http://x/a", [KeyValue("b", "1")])
    assert request.tests == ["status == 204"]


def test_typed_paths(tmp_path):
    path = tmp_path / "My API.json"
    path.write_text("{}")
    escaped = str(path).replace(" ", "\\ ")
    for text in (str(path), f"'{path}' ", escaped, path.as_uri()):
        assert parse_typed_paths(text) == [path]
    assert parse_typed_paths(" ") == []
