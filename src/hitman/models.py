"""Domain models, independent from the UI and the storage format."""

from __future__ import annotations

from dataclasses import dataclass, field

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
AUTH_TYPES = ("none", "bearer", "basic")
BODY_TYPES = ("none", "json", "text", "form")


@dataclass
class KeyValue:
    key: str
    value: str = ""
    enabled: bool = True


@dataclass
class Auth:
    type: str = "none"
    token: str = ""
    username: str = ""
    password: str = ""


@dataclass
class Request:
    name: str
    method: str = "GET"
    url: str = ""
    params: list[KeyValue] = field(default_factory=list)
    headers: list[KeyValue] = field(default_factory=list)
    auth: Auth = field(default_factory=Auth)
    body_type: str = "none"
    body: str = ""
    tests: list[str] = field(default_factory=list)


@dataclass
class Environment:
    name: str
    variables: dict[str, str] = field(default_factory=dict)


@dataclass
class Response:
    status: int
    reason: str
    headers: list[tuple[str, str]]
    text: str
    elapsed_ms: float
    size: int
    content_type: str = ""
