"""Canonical FileFact intermediate representation and deterministic metrics."""
import math
from dataclasses import asdict, dataclass, field


def count_tokens(text):
    """Deterministic local token estimate (`ceil(utf8_bytes / 3.8)`)."""
    raw = (text or '').encode('utf-8', errors='replace')
    return math.ceil(len(raw) / 3.8) if raw else 0


def count_loc(text):
    """Non-blank, non-single-line-comment LoC."""
    loc = 0
    for line in (text or '').splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(('//', '#')):
            continue
        loc += 1
    return loc


@dataclass
class FileFact:
    path: str
    loc: int
    tokens: int
    is_test: bool
    imports: list = field(default_factory=list)
    exports: list = field(default_factory=list)
    routes: list = field(default_factory=list)
    emits: list = field(default_factory=list)
    consumes: list = field(default_factory=list)
    env_refs: list = field(default_factory=list)
    host_refs: list = field(default_factory=list)
    invariants: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        cleaned = dict(data)
        if "invs" in cleaned and "invariants" not in cleaned:
            cleaned["invariants"] = cleaned.pop("invs")
        return cls(**cleaned)
