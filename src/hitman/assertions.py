"""Response tests: one assertion per line, e.g. ``json user.name == "Ada"``.

Subjects: ``status``, ``time`` (ms), ``body``, ``header <name>`` and ``json <path>``.
"""

from __future__ import annotations

import json
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from hitman.models import Response

_LINE = re.compile(
    r"(?P<subject>status|time|body|header|json)(?:\s+(?P<target>(?!==|!=|<|>)\S+))??"
    r"\s+(?P<operator>==|!=|<=|>=|<|>|contains|exists|missing)(?:\s+(?P<expected>.+))?"
)
_PATH_PART = re.compile(r"\.?([^.\[\]]+)|\[(\d+)\]")
_ORDER: dict[str, Callable[[Any, Any], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


class _Missing:
    def __repr__(self) -> str:
        return "nothing"


_MISSING = _Missing()


@dataclass
class TestResult:
    __test__ = False  # not a pytest class

    test: str
    passed: bool
    detail: str = ""


def run_tests(tests: list[str], response: Response) -> list[TestResult]:
    """Run every test; blank lines and lines starting with ``#`` are skipped."""
    lines = [line.strip() for line in tests]
    return [_run(line, response) for line in lines if line and not line.startswith("#")]


def _run(line: str, response: Response) -> TestResult:
    try:
        match = _LINE.fullmatch(line)
        if match is None:
            raise ValueError("cannot understand this test")
        subject, target, op, expected_text = match.group(
            "subject", "target", "operator", "expected"
        )
        if (subject in ("header", "json")) != (target is not None):
            raise ValueError("header and json need a name or path, other subjects take none")
        if (op in ("exists", "missing")) == (expected_text is not None):
            raise ValueError(f"wrong number of values for {op}")
        actual = _actual(subject, target, response)
        if op in ("exists", "missing"):
            passed = (actual is not _MISSING) == (op == "exists")
        else:
            passed = _compare(actual, op, _expected(subject, expected_text))
    except ValueError as error:
        return TestResult(line, False, str(error))
    return TestResult(line, passed, "" if passed else f"got {_shorten(actual)}")


def _actual(subject: str, target: str | None, response: Response) -> Any:
    if subject == "status":
        return response.status
    if subject == "time":
        return response.elapsed_ms
    if subject == "body":
        return response.text or _MISSING
    if subject == "header":
        values = [v for k, v in response.headers if k.lower() == str(target).lower()]
        return ", ".join(values) if values else _MISSING
    try:
        data = json.loads(response.text)
    except ValueError:
        raise ValueError("response is not JSON") from None
    return _find(data, str(target))


def _find(data: Any, path: str) -> Any:
    """Follow ``a.b[0].c``; ``$`` is the root and ``length`` the length of a list."""
    path = path.removeprefix("$")
    position = 0
    while position < len(path):
        part = _PATH_PART.match(path, position)
        if part is None:
            raise ValueError(f"invalid path: {path}")
        position = part.end()
        key, index = part.groups()
        if isinstance(data, dict) and key is not None:
            data = data.get(key, _MISSING)
        elif isinstance(data, list) and key == "length":
            data = len(data)
        elif isinstance(data, list) and index is not None:
            data = data[int(index)] if int(index) < len(data) else _MISSING
        else:
            data = _MISSING
    return data


def _expected(subject: str, text: str) -> Any:
    try:
        value = json.loads(text)
    except ValueError:
        value = text
    if subject in ("status", "time") and not _is_number(value):
        raise ValueError(f"{subject} needs a number")
    if subject in ("body", "header") and not isinstance(value, str):
        return text
    return value


def _compare(actual: Any, op: str, expected: Any) -> bool:
    if actual is _MISSING:
        return op == "!="
    if op in ("==", "!="):
        return _equal(actual, expected) == (op == "==")
    if op == "contains":
        if isinstance(actual, str):
            return (expected if isinstance(expected, str) else json.dumps(expected)) in actual
        if isinstance(actual, list):
            return any(_equal(item, expected) for item in actual)
        if isinstance(actual, dict):
            return expected in actual if isinstance(expected, str) else False
        raise ValueError("contains needs text, a list or an object")
    if _is_number(actual) and _is_number(expected):
        return _ORDER[op](actual, expected)
    if isinstance(actual, str) and isinstance(expected, str):
        return _ORDER[op](actual, expected)
    raise ValueError(f"cannot compare {_shorten(actual)} {op} {_shorten(expected)}")


def _equal(a: Any, b: Any) -> bool:
    """Like JSON: true is not 1, unlike in Python."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return bool(a == b)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _shorten(value: Any, limit: int = 80) -> str:
    text = repr(value) if value is _MISSING else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else f"{text[:limit]}…"
