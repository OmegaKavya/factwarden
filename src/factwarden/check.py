"""Compare each place with the measured value."""
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from factwarden.age import AgeError, older
from factwarden.match import number, numbers, texts
from factwarden.measure import MeasureError, measure, to_number
from factwarden.read import Reader, ReadError
from factwarden.text import spelled

SHOWN = 20
SPACES = re.compile(r"\s*")
WORD = re.compile(r"\w")


@dataclass(frozen=True)
class Finding:
    status: str
    where: str
    detail: str
    # A place with very many claims gets one finding for those not shown.
    count: int = 1


@dataclass(frozen=True)
class Report:
    fact: object
    value: str | None
    findings: tuple[Finding, ...]


def check(config, offline=False, only=None):
    """Yield one Report per fact, in the order of the config."""
    reader = Reader(config.root, config.fetch_timeout)
    for fact in config.facts:
        if only and fact.id not in only:
            continue
        try:
            value = measure(fact, config.root, config.command_timeout)
        except MeasureError as error:
            yield Report(fact, None, (Finding("FAILED", fact.run, str(error)),))
            continue
        except Exception as error:
            yield Report(fact, None, (_unexpected(fact.run, error),))
            continue
        findings = []
        for place in fact.places:
            if offline and place.remote:
                findings.append(Finding("skipped", place.label, "needs the network"))
            else:
                # One place that breaks the tool must not hide the others.
                try:
                    findings += _check_place(fact, place, value, reader, config.root)
                except Exception as error:
                    findings.append(_unexpected(place.label, error))
        yield Report(fact, value, tuple(findings))


def _check_place(fact, place, value, reader, root):
    findings = []
    if place.source:
        try:
            if older(root / place.target, root / place.source):
                findings.append(Finding("OLD", place.label,
                                        f"built before its source {place.source} last changed; rebuild it"))
        except AgeError as error:
            return [Finding("UNREADABLE", place.label, str(error))]
    try:
        text = reader.read(place)
    except ReadError as error:
        return [*findings, Finding("UNREADABLE", place.label, str(error))]

    value = _expected(place, text, value)
    claims = _claims(fact, place, text, value)
    besides = ""
    if not place.pinned:
        pins = [pin for other in fact.places if other.pinned and _reads_same(place, other)
                for pin in _held(fact, other, text)]
        free = [claim for claim in claims if not any(_is_pin(place, text, claim, pin) for pin in pins)]
        besides = " besides a pinned value" if len(free) < len(claims) else ""
        claims = free
    if not claims:
        findings.append(Finding("NOT FOUND", place.label, f"nothing matches {place.looking_for!r}{besides}"))
    seen = Counter()
    only_unlike = all(claim.unlike for claim in claims)
    for claim in claims:
        if claim.unlike and not only_unlike:
            status, reason = "ignored", " reads as other text, not as a value"
        else:
            status, reason = _judge(fact, place, claim, value)
        if place.pinned and status in ("ok", "WRONG"):
            # A pin that held for several values could hide a stale one among them.
            if sum(not other.unlike for other in claims) > 1:
                status, reason = "UNCLEAR", (" is not the only match, and a pin is for one value; "
                                             "write out more of the text around it")
            else:
                status, reason = ("pinned", "") if status == "ok" else (status, f"{reason}, where it is pinned")
        seen[status] += 1
        if seen[status] <= SHOWN:
            findings.append(Finding(status, place.label + text.position(claim.start),
                                    f"{_one_line(claim.shown)!r}{reason}"))
    return findings + [Finding(status, place.label, f"{count - SHOWN} more like these, not shown", count - SHOWN)
                       for status, count in seen.items() if count > SHOWN]


def _expected(place, text, value):
    """What place should say, as the text was read, or an escape such as "\u00e9"
    would differ from its letter."""
    value = place.pinned or value
    return value if text.markdown else spelled(value)


def _claims(fact, place, text, value):
    claims = numbers(place, text) if fact.numeric else texts(place, text, value)
    return sorted(claims, key=lambda claim: claim.start)


def _reads_same(place, other):
    if (place.kind, place.raw) != (other.kind, other.raw):
        return False
    return place.target == other.target or place.kind in ("file", "pdf") and Path(place.target) == Path(other.target)


def _held(fact, place, text):
    """The value that a pinned place keeps, if it does: a pin that fails excuses nothing."""
    value = _expected(place, text, place.pinned)
    claims = [claim for claim in _claims(fact, place, text, value) if not claim.unlike]
    return claims if len(claims) == 1 and _judge(fact, place, claims[0], value)[0] == "ok" else []


def _span(text, claim):
    start = SPACES.match(text.flow, claim.start).end()
    return start, start + len(claim.value)


def _is_pin(place, text, claim, pin):
    """Whether the value that place found is the pinned one. A claim that is not a
    plain value can run on over other text, so the pin has to stand right next to
    the words that place knows. Anything between them could be a stale value."""
    (start, end), (pin_start, pin_end) = _span(text, claim), _span(text, pin)
    if not start <= pin_start <= pin_end <= end:
        return False
    before, after = place.find or ("", "")
    return not ((before or not after) and WORD.search(text.flow, start, pin_start)
                or (after or not before) and WORD.search(text.flow, pin_end, end))


def _judge(fact, place, claim, value):
    """The status of one claim, and the reason when it is not ok."""
    if claim.unclear is not None:
        return "UNCLEAR", (f" could mean another value because of {_one_line(claim.unclear)!r}; "
                           "write out more of the text around it")
    if not fact.numeric:
        same = " ".join(claim.value.split()) == " ".join(value.split())
        return ("ok", "") if same else ("WRONG", f" should say {_one_line(value)}")
    claimed, measured = number(claim.value), to_number(value)
    if claimed is None and claim.value == value:
        claimed = measured
    if claimed is None:
        return "UNCLEAR", f" does not hold one clear number; measured {value}"
    if place.floor_within is None:
        return ("ok", "") if claimed == measured else ("WRONG", f" should say {value}")
    if claimed > measured:
        return "WRONG", f" claims more than the measured {value}"
    if measured - claimed > Decimal(str(place.floor_within)):
        return "WRONG", f" is more than {place.floor_within:g} below the measured {value}"
    return "ok", ""


def _unexpected(where, error):
    return Finding("ERROR", where, f"unexpected {type(error).__name__}: {error}")


def _one_line(text):
    text = " ".join(text.split())
    return text if len(text) <= 80 else text[:77] + "..."
