import pytest

from hitman.kvtext import format_pairs, parse_pairs
from hitman.models import Auth, KeyValue, Request
from hitman.variables import UnresolvedVariablesError, resolve_request


def test_resolves_everywhere_and_nested():
    request = Request(
        name="r",
        url="{{ base }}/users",
        headers=[KeyValue("X-Id", "{{id}}")],
        auth=Auth("bearer", token="{{token}}"),
        body_type="json",
        body='{"id": {{id}}}',
    )
    variables = {"host": "localhost", "base": "http://{{host}}", "id": "7", "token": "t"}
    resolved = resolve_request(request, variables)
    assert resolved.url == "http://localhost/users"
    assert resolved.headers == [KeyValue("X-Id", "7")]
    assert resolved.auth.token == "t"
    assert resolved.body == '{"id": 7}'
    assert request.url == "{{ base }}/users"


def test_reports_missing_and_circular():
    with pytest.raises(UnresolvedVariablesError) as error:
        resolve_request(Request(name="r", url="{{nope}}/{{a}}"), {"a": "{{a}}"})
    assert error.value.names == ["a", "nope"]


def test_ignores_disabled_and_unused_parts():
    request = Request(
        name="r",
        url="x",
        headers=[KeyValue("A", "{{nope}}", enabled=False)],
        auth=Auth("none", token="{{nope}}"),
        body="{{nope}}",
    )
    assert resolve_request(request, {}).headers == []


def test_pairs_round_trip():
    text = "Accept: */*\n# X-Url: http://a:1"
    pairs = parse_pairs(text, ":")
    assert pairs == [KeyValue("Accept", "*/*"), KeyValue("X-Url", "http://a:1", enabled=False)]
    assert format_pairs(pairs, ":") == text
