"""Read and validate the config file.

Anything not understood is an error: a misspelled key would otherwise turn a
check off without anyone noticing.
"""
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from factwarden.markdown import MARKDOWN_NAME, as_read
from factwarden.measure import to_number
from factwarden.text import clean

KINDS = ("file", "pdf", "url", "github_readme", "github_bio")
REMOTE_KINDS = ("url", "github_readme", "github_bio")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Place:
    kind: str
    target: str
    looking_for: str
    find: tuple[str, str] | None = None
    regex: re.Pattern | None = None
    floor_within: float | None = None
    source: str | None = None
    raw: bool = False
    # The value this place keeps on purpose, whatever the fact measures.
    pinned: str | None = None

    @property
    def remote(self):
        return self.kind in REMOTE_KINDS

    @property
    def label(self):
        return self.target if self.kind in ("file", "pdf", "url") else f"{self.kind}:{self.target}"


@dataclass(frozen=True)
class Fact:
    id: str
    run: str
    numeric: bool
    extract: re.Pattern | None
    places: tuple[Place, ...]
    github_token: bool = False


@dataclass(frozen=True)
class Config:
    root: Path
    command_timeout: float
    fetch_timeout: float
    facts: tuple[Fact, ...]


def load(path):
    path = Path(path)
    try:
        # utf-8-sig drops the byte order mark some editors write, which TOML rejects.
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from None

    _only_keys(data, {"settings", "fact"}, str(path))
    settings = data.get("settings", {})
    if not isinstance(settings, dict):
        raise ConfigError("[settings] must be a table")
    _only_keys(settings, {"command_timeout", "fetch_timeout"}, "[settings]")
    tables = data.get("fact", [])
    if not _is_table_list(tables):
        raise ConfigError(f"{path} lists no facts; add at least one [[fact]]")

    facts = tuple(_fact(table, number) for number, table in enumerate(tables, 1))
    ids = [fact.id for fact in facts]
    for fact_id in ids:
        if ids.count(fact_id) > 1:
            raise ConfigError(f"two facts share the id {fact_id!r}")
    return Config(
        root=path.resolve().parent,
        command_timeout=_seconds(settings, "command_timeout", 120),
        fetch_timeout=_seconds(settings, "fetch_timeout", 20),
        facts=facts,
    )


def _fact(table, number):
    where = f"fact {table.get('id', number)!r}"
    _only_keys(table, {"id", "run", "type", "extract", "github_token", "place"}, where)
    kind = table.get("type", "number")
    if kind not in ("number", "text"):
        raise ConfigError(f'{where}: type must be "number" or "text"')
    places = table.get("place", [])
    if not _is_table_list(places):
        raise ConfigError(f"{where} lists no places; add at least one [[fact.place]]")
    if not isinstance(table.get("github_token", False), bool):
        raise ConfigError(f"{where}: github_token is true or false")
    numeric = kind == "number"
    return Fact(
        id=_text(table, "id", where),
        run=_text(table, "run", where),
        numeric=numeric,
        extract=_regex(_text(table, "extract", where), where) if "extract" in table else None,
        places=tuple(_place(place, numeric, where) for place in places),
        github_token=table.get("github_token", False),
    )


def _place(table, numeric, where):
    where = f"{where}, a place"
    _only_keys(table, {*KINDS, "find", "regex", "floor_within", "source", "raw", "pinned"}, where)
    kinds = [kind for kind in KINDS if kind in table]
    if len(kinds) != 1:
        raise ConfigError(f"{where}: give exactly one of {', '.join(KINDS)}")
    kind = kinds[0]
    target = _text(table, kind, where)
    where = f"{where} ({target})"

    if ("find" in table) == ("regex" in table):
        raise ConfigError(f"{where}: give either find or regex")
    looking_for = _text(table, "find" if "find" in table else "regex", where)

    floor_within = table.get("floor_within")
    if floor_within is not None:
        if not _is_number(floor_within) or floor_within < 0:
            raise ConfigError(f"{where}: floor_within must be a number, zero or more")
        if not numeric:
            raise ConfigError(f"{where}: floor_within needs a number fact")
    pinned = clean(_text(table, "pinned", where)).strip() if "pinned" in table else None
    if pinned is not None:
        if floor_within is not None:
            raise ConfigError(f"{where}: floor_within does not apply to a pinned place")
        if not pinned or numeric and to_number(pinned) is None:
            raise ConfigError(f"{where}: pinned must be {'one number' if numeric else 'a visible value'}, in quotes")
    if "source" in table and kind != "pdf":
        raise ConfigError(f"{where}: source only applies to a pdf")
    if "raw" in table and (kind in ("pdf", "github_bio") or not isinstance(table["raw"], bool)):
        raise ConfigError(f"{where}: raw is true or false, and does not apply to a pdf or github_bio")
    if kind == "url":
        if not re.match(r"https?://[^/\s]", target):
            raise ConfigError(f"{where}: a url must start with http:// or https://")
        try:
            urlsplit(target).port  # raises for an unclosed bracket or a port that is not a number
        except ValueError as error:
            raise ConfigError(f"{where}: not a valid address: {error}") from None
    if kind == "github_readme" and not re.fullmatch(r"[\w.-]+(/[\w.-]+)?", target):
        raise ConfigError(f"{where}: github_readme is a user name or owner/repo")
    if kind == "github_bio" and not re.fullmatch(r"[\w-]+", target):
        raise ConfigError(f"{where}: github_bio is a user name")
    find = _template(looking_for, where) if "find" in table else None
    is_markdown = kind == "github_readme" or kind in ("file", "url") and MARKDOWN_NAME.search(target)
    if find and is_markdown and not table.get("raw") and as_read("{value}".join(find)) is None:
        raise ConfigError(f"{where}: without its markup, find = {looking_for!r} says nothing about the value; "
                          "write words that a reader sees, or add raw = true to search the source")
    return Place(
        kind=kind,
        target=target,
        looking_for=looking_for,
        find=find,
        regex=_regex(looking_for, where) if "regex" in table else None,
        floor_within=floor_within,
        source=_text(table, "source", where) if "source" in table else None,
        raw=table.get("raw", False),
        pinned=pinned,
    )


def _template(template, where):
    """Split 'about {value} tests' into the words before and after the value."""
    if template.count("{value}") != 1:
        raise ConfigError(f"{where}: find must contain {{value}} exactly once")
    return tuple(clean(template.strip()).split("{value}"))


def _regex(source, where):
    try:
        pattern = re.compile(source)
    except re.error as error:
        raise ConfigError(f"{where}: bad pattern {source!r}: {error}") from None
    if pattern.groups != 1:
        raise ConfigError(f"{where}: the pattern {source!r} needs exactly one (group) around the value")
    return pattern


def _only_keys(table, allowed, where):
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown key {', '.join(map(repr, unknown))}")


def _text(table, key, where):
    value = table.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}: {key} must be a non-empty string")
    return value


def _seconds(table, key, default):
    value = table.get(key, default)
    # The upper limit also refuses inf and nan, which the timers cannot take.
    if not _is_number(value) or not 0 < value <= 86400:
        raise ConfigError(f"[settings]: {key} must be a number of seconds above zero, at most 86400")
    return value


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_table_list(value):
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)
