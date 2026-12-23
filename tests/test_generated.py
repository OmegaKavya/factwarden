"""Pages made at random from known right and stale values. Each stale one must be
reported and no right one may be: a stale value that passes is the worst failure."""
import html
import os
import random
from collections import Counter

# measured: right spellings, stale spellings, find patterns
NUMBERS = {
    "1418": (
        "1418|1,418|1\u00a0418|1\u202f418|1'418|1_418|1418.0|1%2C418|1{,}418",
        "1417|418|14180|11418|21,418|1,417|1_417|1,418,000|1\u2009418\u2009000|1 418 000|1,41,800|1418.5|1.418|1418k|"
        "1418 million|1418e3|1418\u00bd|1418+|-1418|\u2265 1418|<1418|over 1418|nearly 1,500|about 1300|"
        "approx. 1300|~1300|1300-odd|1418/2000|1418-1500|1418 - 1500|1300 \u2013 1418|1300 to 1418|1418...1500|TBD",
        "{value} tests|Tests: {value}|runs {value} checks daily|badge/tests-{value}-green|tests, {value}|Total ({value})"),
    "92.5": (
        "92.5|92.50", "92|92.4|92,5|2.5|192.5|92.51|92.5.1|90-92.5|90 - 92.5|\u00b192.5|over 92.5|about 90|n/a",
        "{value}% covered|Coverage: {value}%|coverage-{value}%25|covers {value} percent"),
}
TEXTS = {
    "2.4.1": (
        "2.4.1", "2.4.0|2.4.2|2.4|2.4.10|12.4.1|2.4.1.5|2.4.1-rc1|2.4.1rc2|2.4.1 beta|2.4.1+build5|2.4.x|v2.4.1|next",
        "Release {value}|Version: {value}|version {value} is out|releases/{value}/|app-v{value}.zip|{value} is current"),
    "2026-03-04": (
        "2026-03-04|2026\u201103\u201104",
        "2026-03-05|2025-03-04|2026-04-03|2026-03|2026-03-041|2026-03-04T10:00|March 2026",
        "Updated {value}|Date: {value}|on {value}, all|{value} edition"),
    "4 March 2026": (
        "4 March 2026|4\u00a0March 2026", "5 March 2026|14 March 2026|4 March 2025|4 May 2026|March 2026|4 March 20261",
        "Updated {value}|Date: {value}|on {value}, all|{value} edition"),
    "Ada Lovelace": (
        "Ada Lovelace", "Bob Stone|Ada|Lovelace|Ada Stone|Adam Lovelace|Ada Lovelaces|Ada Lovelace King|ACME",
        "by {value}|Author: {value}|by {value}, now|{value} wrote this"),
    "Java": (
        "Java", "Scala|Rust|JavaScript|Java EE|Java 8|Objective-C|Java/Scala|Java-like",
        "a {value} library|written in {value}|in {value} since|Language: {value}|{value} is required"),
}
# Values made of signs that Markdown would take for its own outside code.
CODE = {
    "src/*.py": ("src/*.py", "src/.py|src/**.py|src/_*.py|lib/*.py|src/*.pyi|src/*.py,*.pyi|src/*",
                 "see {value}|Files: {value}|{value} files|lint {value}, all"),
    "__init__.py": ("__init__.py", "init.py|__main__.py|_init_.py|__init__.pyi|__init__.py.bak|pkg/__init__.py",
                    "edit {value}|File: {value}|{value} file|open {value}, now"),
    "main": ("main", "__main__|main2|main-2|_main|mainline|domain|develop|*main*",
             "branch {value}|Branch: {value}|{value} branch|on {value}, all"),
}
# Beside a right value, none of these is a claim.
OTHER_WORDS = (
    "There are 12 files.", "Built in 2019.", "All e2e tests pass.", "3D tests and 64-bit tests run too.",
    "Tests: see the report.", "It runs in 5 minutes.", "A word about 5 people. They like tests.",
    "Release notes are below.", "Everything is current.", "cut by hand.", "They say she wrote this.",
    "Updated every week.", "It is on by default, all of it.", "The first edition.", "It covers every line.",
    "Requires Python 3.11. All tests pass.", "Run the latest tests first.", "A small library.", "It remains in use since then.",
)
LONG = "https://example.com/7/" + "a_b*" * 80
MARKDOWN = ("{}", "**{}**", "*{}*", "***{}***", "`{}`", "[{}](https://example.com/7/a_(b))", f"[{{}}]({LONG})",
            "[**{}**][ref]", "{}[^1]", "<b>{}</b>", "{}<!-- 9 -->", "~~{other}~~ {}")
HTML = ("{}", "<b>{}</b>", "<code>{}</code>", "<a href='/7'>{}</a>", f"<a href='{LONG}'>{{}}</a>",
        "<span class=n>{}</span>", "<!-- 9 -->{}", "<del>{other}</del> <ins>{}</ins>", "<s>{other}</s> {}")
AROUND = {"md": ("{}", "**{}**", "[{}](/7)", "<i>{}</i>"), "html": ("{}", "<i>{}</i>", "<a href=/7>{}</a>"), "txt": ("{}",)}
BLOCKS = {
    "md": (("", "; ", "; {}"), ("- ", "\n- ", ""), ("| a | b | c | d |\n|---|---|---|---|\n| ", " | ", " |"),
           ("## ", ", ", ""), ("{} ", ". ", "."), ("> ", ";\n> ", ""), ("March 2026\n\n## Tests\n\n", "; ", "")),
    "html": (("<p>", "; ", "; {}"), ("<ul><li>", "<li>", "</ul>"), ("<table><tr><td>", "<td>", "</table>"),
             ("<h2>", ", ", "</h2>"), ("<p hidden>{}<p>", "; ", ""), ("<p>March 2026<h3>Tests</h3>", "; ", "")),
    "txt": (("", "; ", "; {}"), ("- ", "\n- ", ""), ("# {}\n# ", ";\n# ", ";\n# {}"), ("{} ", ". ", "."), ("March 2026\n\nTests\n\n", ", ", "")),
}


def decorate(rng, kind, find, value, other, code):
    """The claim as it is written in a document of that kind."""
    before, after = find.split("{value}")
    if kind == "html":
        value, other = html.escape(value), html.escape(other)
    marks = {"md": MARKDOWN, "html": HTML, "txt": ("{}",)}[kind]
    if code and kind == "md":
        marks = ("`{}`",)
    if " " not in find:
        # A path or badge URL is written without markup inside it.
        path = before + value + after
        return f"![b](<https://example.com/{path}>)" if kind == "md" and rng.random() < 0.5 else path
    # Struck text has to stand apart from the words, or nothing can be said of what follows.
    mark = rng.choice([mark for mark in marks if "other" not in mark or not before or before.endswith(" ")])
    # A row of three "~" would open a block of code.
    claim = before + mark.format(value, other=other.strip("~")) + after
    around = rng.choice(AROUND[kind]) if mark == "{}" and rng.random() < 0.5 else "{}"
    return around.format(claim)


def page(rng, right, stale, find, kind, code):
    """A page, and how many right and stale values it holds."""
    planted, blocks = Counter(), []
    for _ in range(rng.randint(1, 3)):
        row = []
        for _ in range(rng.randint(1, 4)):
            is_right = rng.random() < 0.55
            planted[is_right] += 1
            values = (right, stale) if is_right else (stale, right)
            row.append(decorate(rng, kind, find, *map(rng.choice, values), code))
        start, between, end = rng.choice(BLOCKS[kind])
        # Beside a value of small letters or signs, any word could be another value.
        other = rng.choice(OTHER_WORDS) if planted[True] and not code else ""
        blocks.append(start.format(other) + between.join(row) + end.format(other))
    return "\n\n".join(blocks) + ("\n\n[ref]: https://example.com/9\n" if kind == "md" else ""), planted


def test_every_planted_stale_value_is_reported_and_no_right_one(project, site):
    rng = random.Random(int(os.environ.get("SEED", "7")))
    for measured, (right, stale, finds) in (NUMBERS | TEXTS | CODE).items():
        pages, places = {}, []
        for number in range(int(os.environ.get("PAGES", "120"))):
            find, kind = rng.choice(finds.split("|")), ("md", "html", "txt")[number % 3]
            source, planted = page(rng, right.split("|"), stale.split("|"), find, kind, measured in CODE)
            name = f"{number}.{kind}"
            if number % 6 == 1:
                site.html(f"/{name}", source)
            else:
                project.write(name, source)
            place = f"{site.url}/{name}" if number % 6 == 1 else name
            pages[place] = (find, source, planted)
            places.append(f"{'url' if number % 6 == 1 else 'file'} = '{place}'\nfind = '{find}'")
        _, out = project.check_places(f"echo '{measured}'", *places, more="" if measured in NUMBERS else "type = 'text'")
        found = {place: Counter() for place in pages}
        for line in out.splitlines():
            if line.startswith("  "):
                status, place = line[2:12].strip(), line[13:].split("  ")[0]
                place = place.partition(" ")[0] if place.startswith("http") else place.partition(":")[0]
                found[place][{"ok": True, "ignored": None}.get(status, False)] += 1
        for place, (find, source, planted) in pages.items():
            assert (found[place][True], found[place][False]) == (planted[True], planted[False]), (
                find, source, [line for line in out.splitlines() if f" {place}" in line])
