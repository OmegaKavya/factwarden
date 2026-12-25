import argparse
import re
import sys
from importlib.metadata import version

from factwarden.check import check
from factwarden.config import ConfigError, load

PASSING = ("ok", "pinned", "skipped", "ignored")
# Python calls these printable, yet they show as nothing or as a blank.
UNSEEN = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")


def plain(text):
    """The text with every control or invisible character spelled out, so that
    it can neither move the cursor nor hide what stands next to it."""
    return "".join(char if char.isprintable() and not UNSEEN.match(char) else char.encode("unicode_escape").decode("ascii")
                   for char in text)


def show(text, stream=None):
    """Print a line. A GitHub runner obeys "##[command]" wherever it stands, and
    "::command::" at the start of a line."""
    text = re.sub(r"^(\s*):(?=:)", r"\1: ", plain(text).replace("##[", "## ["))
    print(text, file=stream, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="factwarden",
        description="Measure each fact with its command, then check every place that repeats it.",
        epilog="The config runs shell commands. Only use a config you trust; --list shows its commands "
               "without running them. Exit status: 0 all agree, 1 something is wrong, 2 unusable config.",
    )
    parser.add_argument("config", nargs="?", default="facts.toml", help="config file (default: facts.toml)")
    parser.add_argument("--only", action="append", metavar="ID", help="check this fact only; repeatable")
    parser.add_argument("--offline", action="store_true", help="skip live pages and GitHub text")
    parser.add_argument("--list", action="store_true", help="show commands and places, and run nothing")
    parser.add_argument("--version", action="store_true", help="show the version, and run nothing")
    options = parser.parse_args(argv)
    if options.version:
        print(f"factwarden {version('factwarden')}")
        return 0
    for stream in (sys.stdout, sys.stderr):
        # A terminal that cannot show a character gets its code instead.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    try:
        config = load(options.config)
        unknown = set(options.only or ()) - {fact.id for fact in config.facts}
        if unknown:
            raise ConfigError(f"no fact has the id {', '.join(sorted(unknown))}")
    except ConfigError as error:
        show(f"factwarden: {error}", sys.stderr)
        return 2

    if options.list:
        for fact in config.facts:
            if not options.only or fact.id in options.only:
                first, *more = fact.run.split("\n")
                show(fact.id)
                show(f"  runs   {first}")
                for line in more:
                    show(f"       | {line}")
                if fact.github_token:
                    show("         with the GitHub token in its environment")
                for place in fact.places:
                    kept = f"  pinned to {place.pinned}" if place.pinned else ""
                    show(f"  checks {place.label}  {place.looking_for!r}{kept}")
        return 0

    counts = {}
    for report in check(config, options.offline, options.only):
        show(f"{report.fact.id} = {'not measured' if report.value is None else report.value}")
        for finding in report.findings:
            counts[finding.status] = counts.get(finding.status, 0) + finding.count
            show(f"  {finding.status:<10} {finding.where}  {finding.detail}")
    problems = sum(count for status, count in counts.items() if status not in PASSING)
    summary = f"\n{problems} problem{'' if problems == 1 else 's'}, {counts.get('ok', 0)} ok"
    for status in PASSING[1:]:
        if counts.get(status):
            summary += f", {counts[status]} {status}"
    print(summary)
    return 1 if problems else 0
