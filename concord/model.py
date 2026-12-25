"""Data types shared across Concord."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITIES = ("blocker", "major", "minor")
KINDS = ("adr", "lint", "standard", "review", "decision")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


@dataclass
class Entry:
    """One atomic rule, ready to become one Meko memory."""

    id: str
    kind: str
    statement: str
    source: str
    source_sha256: str = ""
    scope: list[str] = field(default_factory=list)
    severity: str = "major"
    status: str = "active"

    @property
    def text(self) -> str:
        from concord.protocol import format_record

        fields: dict[str, object] = {"kind": self.kind}
        if self.scope:
            fields["scope"] = self.scope
        if self.status != "active":
            fields["status"] = self.status
        fields["severity"] = self.severity
        fields["source"] = self.source
        return format_record("RULE", self.id, self.statement, fields)

    def fingerprint(self) -> str:
        return sha256_text(self.text)[:16]

    def metadata(self) -> dict[str, str]:
        # Flat string values only: the accepted metadata shape is not documented.
        return {
            "concord_id": self.id,
            "concord_kind": self.kind,
            "concord_source": self.source,
            "concord_source_sha256": self.source_sha256[:16],
            "concord_severity": self.severity,
            "concord_status": self.status,
            "concord_scope": ",".join(self.scope),
            "concord_fingerprint": self.fingerprint(),
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["text"] = self.text
        data["fingerprint"] = self.fingerprint()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Entry":
        return cls(
            id=data["id"],
            kind=data["kind"],
            statement=data["statement"],
            source=data.get("source", ""),
            source_sha256=data.get("source_sha256", ""),
            scope=list(data.get("scope") or []),
            severity=data.get("severity", "major"),
            status=data.get("status", "active"),
        )


@dataclass
class Check:
    """A machine-checkable rule run by ``concord guard``."""

    id: str
    rule_id: str
    type: str  # forbid | require | require-any | max-line
    pattern: str | None
    globs: list[str]
    exclude: list[str] = field(default_factory=list)
    message: str = ""
    source: str = ""
    limit: int | None = None
    severity: str = "major"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Check":
        return cls(
            id=data["id"],
            rule_id=data["rule_id"],
            type=data["type"],
            pattern=data.get("pattern"),
            globs=list(data.get("globs") or []),
            exclude=list(data.get("exclude") or []),
            message=data.get("message", ""),
            source=data.get("source", ""),
            limit=data.get("limit"),
            severity=data.get("severity", "major"),
        )


@dataclass
class KnowledgeDoc:
    """A document to upload to the datapack's knowledge base."""

    name: str
    source: str
    content: str

    @property
    def data(self) -> bytes:
        return self.content.encode("utf-8")

    @property
    def sha256(self) -> str:
        return sha256_bytes(self.data)

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass
class Fact:
    """A canonical style fact (line length, indent, ...) used for drift detection."""

    topic: str
    value: str
    source: str
