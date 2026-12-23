"""Compare each place with the measured value."""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from factwarden.age import AgeError, older
from factwarden.match import number, numbers, texts
from factwarden.measure import MeasureError, measure, to_number
from factwarden.read import Reader, ReadError
from factwarden.text import spelled

SHOWN = 20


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

    if not text.markdown:
        # As the text was read, or an escape such as "\u00e9" would differ from its letter.
        value = spelled(value)
    claims = sorted(numbers(place, text) if fact.numeric else texts(place, text, value),
                    key=lambda claim: claim.start)
    if not claims:
        findings.append(Finding("NOT FOUND", place.label, f"nothing matches {place.looking_for!r}"))
    seen = Counter()
    only_unlike = all(claim.unlike for claim in claims)
    for claim in claims:
        if claim.unlike and not only_unlike:
            status, reason = "ignored", " reads as other text, not as a value"
        else:
            status, reason = _judge(fact, place, claim, value)
        seen[status] += 1
        if seen[status] <= SHOWN:
            findings.append(Finding(status, place.label + text.position(claim.start),
                                    f"{_one_line(claim.shown)!r}{reason}"))
    return findings + [Finding(status, place.label, f"{count - SHOWN} more like these, not shown", count - SHOWN)
                       for status, count in seen.items() if count > SHOWN]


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
