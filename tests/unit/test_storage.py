import stat

import pytest

from hitman.models import Auth, Environment, KeyValue, Request
from hitman.storage import Storage, StorageError


def test_request_round_trip(tmp_path):
    storage = Storage(tmp_path)
    request = Request(
        name="Create user",
        method="POST",
        url="{{base}}/users",
        params=[KeyValue("a", "1"), KeyValue("b", "2", enabled=False)],
        headers=[KeyValue("X-Test", "żółw")],
        auth=Auth("bearer", token="{{token}}"),
        body_type="json",
        body='{\n  "id": 1\n}',
    )
    storage.save_request("api", request)
    assert storage.list_collections() == ["api"]
    assert storage.list_requests("api") == ["Create user"]
    assert storage.load_request("api", "Create user") == request


def test_environment_round_trip_is_private(tmp_path):
    storage = Storage(tmp_path)
    environment = Environment("dev", {"port": "8080", "flag": "true"})
    storage.save_environment(environment)
    assert storage.load_environment("dev") == environment
    mode = (tmp_path / "environments" / "dev.yaml").stat().st_mode
    assert stat.S_IMODE(mode) == 0o600


@pytest.mark.parametrize("name", ["", "  ", "../evil", ".hidden", "a/b"])
def test_rejects_unsafe_names(tmp_path, name):
    with pytest.raises(StorageError):
        Storage(tmp_path).save_request("api", Request(name=name))


@pytest.mark.parametrize("content", ["[1, 2]", "a: [", "method: NOPE", "params: [1]", "auth: x"])
def test_invalid_files_raise_storage_error(tmp_path, content):
    path = tmp_path / "collections" / "api" / "bad.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(content)
    with pytest.raises(StorageError):
        Storage(tmp_path).load_request("api", "bad")


def test_move_request_never_overwrites_and_drops_empty_collection(tmp_path):
    storage = Storage(tmp_path)
    storage.save_request("a", Request(name="one", url="http://one"))
    storage.save_request("b", Request(name="two", url="http://two"))
    with pytest.raises(StorageError, match="already exists"):
        storage.move_request(("a", "one"), ("b", "two"))
    assert storage.load_request("b", "two").url == "http://two"

    storage.move_request(("a", "one"), ("b", "uno"))
    assert storage.list_collections() == ["b"]
    assert storage.load_request("b", "uno").url == "http://one"
