"""What a text claims, and when it is too unclear to compare."""
import time
from types import SimpleNamespace

from factwarden import config, match
from factwarden.markdown import markdown_text
from factwarden.text import Text, verbatim

CLEAR = (
    # text, find, measured
    ("418 tests", "{value} tests", "418"),
    ("418.0 tests", "{value} tests", "418"),
    ("badge/tests%20418-green", "badge/tests%20{value}-green", "418"),
    ("Python 3.12", "Python 3.{value}", "12"),
    ("418.0 release", "{value}.0 release", "418"),
    ("1,418 tests", "{value} tests", "1418"),
    ("1,20,418 tests", "{value} tests", "120418"),
    ("1\u202f418 tests", "{value} tests", "1418"),
    ("1&nbsp;418 tests", "{value} tests", "1418"),
    ("all 1 418 tests", "all {value} tests", "1418"),
    ("\u22125 degrees", "{value} degrees", "-5"),
    ("418% done", "{value}% done", "418"),
    ("Tests: 418k", "Tests: {value}k", "418"),
    ("92.125% covered", "{value}% covered", "92.125"),
    ("In 2024, 418 tests", "{value} tests", "418"),
    ("| 3 | 418 tests |", "{value} tests", "418"),
    ("<b>418 tests</b>", "{value} tests", "418"),
    ("- 418 tests", "{value} tests", "418"),
    ("Tests: 418.\nLines: 90", "Tests: {value}", "418"),
    ("Tests: 418 passed", "Tests: {value}", "418"),
    ("Tests: 418 - all pass", "Tests: {value}", "418"),
    ("Tests: 418 to date", "Tests: {value}", "418"),
    ("Tests: 418\n- 90 lines\n- 418 tests", "{value} tests", "418"),
    ("Tests: 418\n- 90 lines", "Tests: {value}", "418"),
    ("Tests: 400 - 418", "Tests: 400 - {value}", "418"),
)
NOT_418 = (
    "1 418 tests", "1\n418 tests", "1\u00a0418 tests", "1\u2009418 tests", "1'418 tests", "1\u2019418 tests",
    "1_418 tests", "1%2C418 tests", "1&nbsp;418 tests", "1{,}418 tests", "1\\,418 tests", "1\\u2009418 tests",
    "1\u200b418 tests", "1,<b>418</b> tests", "1,418 tests", "2418 tests", "418.5 tests", "0,418 tests",
    ".418 tests", "\u2212418 tests", "\u2212 418 tests", "-418 tests", "400-418 tests", "400\u2013418 tests",
    "1/418 tests", "<418 tests", "\u2265 418 tests", "...418 tests", "1e418 tests", "1234,418 tests",
    "Tests: 418k", "Tests: 418M", "Tests: 418%", "Tests: 418 %", "Tests: 418\\%", "Tests: 418 million",
    "Tests: 418-thousand", "Tests: 418 lakh", "Tests: 418 KB", "Tests: 418e3", "Tests: 418 \u00d7 10",
    "Tests: 418 000", "Tests: 418\n000", "Tests: 418&nbsp;000", "Tests: 418.000", "Tests: 418,5",
    "Tests: 418+", "Tests: 418/500", "Tests: 418-500", "Tests: 418\u00b2", "Tests: 418<sup>2</sup>",
    "Tests: 418...", "Tests: 418<b>k</b>", "Tests: 418&frac12;",
    "Tests: 418 - 500", "Tests: 418 \u2013 500", "Tests: 418&nbsp;- 500", "Tests: 418 to 500", "Tests: 418 / 500",
    "Tests: 418 \u00b1 5", "Tests: 418 +/- 5", "Tests: 418 ... 500", "Tests: 418% - 500%", "Tests: 418 - $500",
    "400 - 418 tests", "400 \u2010 418 tests", "400 to 418 tests", "400 through 418 tests", "400 / 418 tests",
    "between 400 and 418 tests", "between 1,400 and 418 tests",
    "Tests: 418\\u00a0000", "Tests: 418\u200b\u2009000",
)
BREAKS = ("", "-\n", "\u2010\n", "\u00ad", "\u00ad\n", "-\r\n", "- \n ", "-\n\f", "-\n12\n\f")


def test_numbers(project):
    for text, find, measured in CLEAR:
        project.write("x.md", text)
        status, out = project.check_places(f"echo {measured}", f"file = 'x.md'\nfind = '{find}'")
        assert status == 0, (text, out)
    for text in NOT_418:
        find, regex = ("{value} tests", r"(\d+) tests") if "tests" in text else ("Tests: {value}", r"Tests: (\d+)")
        project.write("x.md", text)
        status, out = project.check_places(
            "echo 418", f"file = 'x.md'\nfind = '{find}'", f"file = 'x.md'\nregex = '{regex}'")
        assert (status, " ok  " in out) == (1, False), (text, out)


def test_markup_hides_no_value(project):
    for marked in ("**{}**", "*{}*", "__{}__", "`{}`", "[{}](https://example.com/a_(b))", "<b>{}</b>",
                   "{}[^1]", "<!-- n -->{}"):
        for find, sentence in (("{value} tests", "{} tests"), ("Tests: {value}", "Tests: {}."),
                               ("Tests: {value}", "**Tests:** {}."), ("Tests: {value}", "[Tests](x): {}."),
                               ("all {value} unit tests", "all {} **unit** tests"),
                               ("all {value} unit tests", "> all {}\n> unit tests")):
            line = sentence.format(marked)
            for value, expected in (("418", " ok "), ("395", "WRONG")):
                project.write("x.md", line.format(value))
                status, out = project.check_places("echo 418", f"file = 'x.md'\nfind = '{find}'")
                assert expected in out, (line, out)
    for text, find in (("Tests: **418** million", "Tests: {value}"), ("Tests: **418**k", "Tests: {value}"),
                       ("1 **418** tests", "{value} tests"), ("**1** [418](x) tests", "{value} tests"),
                       ("400 - **418** tests", "{value} tests"), ("\u2265 **418** tests", "{value} tests"),
                       ("Tests: `418` * 10", "Tests: {value}"), ("Tests: 418 *10", "Tests: {value}")):
        project.write("x.md", text)
        assert "UNCLEAR" in project.check_places("echo 418", f"file = 'x.md'\nfind = '{find}'")[1], text


def test_a_stale_number_said_a_little_differently_is_reported(project):
    for text, find in (
        ("418 tests\n\n## 395 Tests", "{value} tests"),
        ("tests: 418\n\n**Tests:** 395", "tests: {value}"),
        ("| Tests | 418 |\n|Tests|395|", "| Tests | {value} |"),
        ("runs 418 checks. It runs a total of 395 different checks", "runs {value} checks"),
        ("418 tests, >=395 tests", "{value} tests"),
        ("Tests: 418\nTests: about\n395", "Tests: {value}"),
    ):
        project.write("x.md", text)
        status, out = project.check_places("echo 418", f"file = 'x.md'\nfind = '{find}'")
        assert (status, out.count(" ok "), "1 problem, 1 ok" in out) == (1, 1, True), (text, out)


def test_struck_text_is_not_part_of_what_follows(project, site):
    project.write("x.md", "~~395~~ 418 tests")
    site.html("/", "<p><del>395</del> 418 tests")
    status, out = project.check_places("echo 418", "file = 'x.md'\nfind = '{value} tests'",
                                       f"url = '{site.url}/'\nfind = '{{value}} tests'")
    assert status == 0, out


def test_words_next_to_the_value_do_not_hide_the_rest_of_it(project):
    for text, find, measured in (
        ("has 418.5 things", "has {value}.", "418"), ("has 418,000 things", "has {value},", "418"),
        ("418 million", "{value} m", "418"), ("13.418 tests", "3.{value} tests", "418"),
        ("418.05 release", "{value}.0", "418"), ("Python 3.12.4", "Python 3.{value}", "12"),
    ):
        project.write("x.md", text)
        status, out = project.check_places(f"echo {measured}", f"file = 'x.md'\nfind = '{find}'")
        assert (status, " ok  " in out) == (1, False), (text, out)


def test_a_sentence_broken_across_lines_or_pages_is_found(project):
    for line_break in BREAKS:
        for text, find in ((f"over{line_break}all 418 tests", "overall {value} tests"),
                           (f"418% over{line_break}all", "{value}% overall")):
            project.write("x.txt", text)
            for measured, wanted in (("418", 0), ("395", 1)):
                status, out = project.check_places(f"echo {measured}", f"file = 'x.txt'\nfind = '{find}'")
                assert (status, "NOT FOUND" in out) == (wanted, False), (text, out)


def test_text_values(project):
    for text, find, measured, expected in (
        ("by Ada Lovelace.", "by {value}", "Ada Lovelace", "ok"),
        ("by Ada\nLovelace, 2024", "by {value}, 2024", "Ada Lovelace", "ok"),
        ("written in C++", "written in {value}", "C++", "ok"),
        ("license: MIT\nversion: 2", "license: {value}", "MIT", "ok"),
        ("Version 1.4.2 is out", "Version {value}", "1.4.2", "ok"),
        ("kiln-v1.4.2-blue", "kiln-v{value}-blue", "1.4.2", "ok"),
        ("by Bob Stone, 2024", "by {value}, 2024", "Ada Lovelace", "'by Bob Stone, 2024' should say Ada Lovelace"),
        ("written in Go", "written in {value}", "C++", "'written in Go' should say C++"),
        ("Bob Stone wrote this", "{value} wrote this", "Ada", "'Bob Stone wrote this' should say Ada"),
        ("Release 1.4.20", "Release {value}", "1.4.2", "UNCLEAR"),
        ("Release 1.4.2-rc1", "Release {value}", "1.4.2", "UNCLEAR"),
        ("Release 1.4.2 (beta)", "Release {value}", "1.4.2", "UNCLEAR"),
        ("by Ada Lovelace", "by {value}", "Ada", "UNCLEAR"),
        ("Ada Lovelace wrote", "{value} wrote", "Lovelace", "UNCLEAR"),
        ("written in C++", "written in {value}", "C", "UNCLEAR"),
        ("License: MIT-0", "License: {value}", "MIT", "UNCLEAR"),
        ("License: mit", "License: {value}", "MIT", "WRONG"),
    ):
        project.write("x.md", text)
        status, out = project.check_places(
            f"echo {measured}", f"file = 'x.md'\nfind = '{find}'", more="type = 'text'")
        assert status == (0 if expected == "ok" else 1), (text, out)
        assert expected in out, (text, out)


def statuses(project, text, find, measured):
    project.write("x.md", text)
    status, out = project.check_places(
        f"echo '{measured}'", f"file = 'x.md'\nfind = '{find}'", more="type = 'text'")
    found = [line.split("x.md")[0].strip() for line in out.splitlines() if line.startswith("  ")]
    assert status == int(bool(set(found) - {"ok", "ignored"})), out
    return found


def test_a_stale_text_value_beside_the_right_one_is_reported(project):
    for text, find, measured in (
        ("Release 1.4.2, was Release 1.4.1", "Release {value}", "1.4.2"),
        ("Release 1.4.2 | Release next", "Release {value}", "1.4.2"),
        ("releases/1.4.2/a releases/1.4.1/download", "releases/{value}/", "1.4.2"),
        ("v1.4.2-blue v1.4.1-vx-blue", "v{value}-blue", "1.4.2"),
        ("by Ada Lovelace, by Bob Stone", "by {value}", "Ada Lovelace"),
        ("by Ada Lovelace, 2024. by Bob Stone, 2024.", "by {value}, 2024", "Ada Lovelace"),
        ("1.4.2 is out, 1.4.1 is out", "{value} is out", "1.4.2"),
        ("Ada wrote it. Bob wrote it.", "{value} wrote", "Ada"),
    ):
        assert statuses(project, text, find, measured) == ["ok", "WRONG"], (text, find)


def test_words_that_only_begin_like_the_claim_do_not_fail_it(project):
    for text, find, measured, expected in (
        ("cut by hand, by Ada Lovelace, 2024", "by {value}, 2024", "Ada Lovelace", ["ok"]),
        ("cut by hand, by Ada Lovelace", "by {value}", "Ada Lovelace", ["ignored", "ok"]),
        ("Release notes for Release 1.4.2", "Release {value}", "1.4.2", ["ignored", "ok"]),
        ("the server is very much at v1.4.2", "v{value}", "1.4.2", ["ok"]),
        ("What is out? 1.4.2 is out", "{value} is out", "1.4.2", ["ignored", "ok"]),
        # With nothing better in the place, they are what it says.
        ("cut by hand", "by {value}", "Ada Lovelace", ["WRONG"]),
        ("Release notes", "Release {value}", "1.4.2", ["WRONG"]),
        ("license: mit\nlicense: MIT", "license: {value}", "MIT", ["WRONG", "ok"]),
        ("Release version 1.4.1, Release 1.4.2", "Release {value}", "1.4.2", ["WRONG", "ok"]),
    ):
        assert statuses(project, text, find, measured) == expected, (text, find)


def test_only_the_look_of_text_is_compared(project):
    same = ("Zo\u00eb Love-lace", "Zoe\u0308 Love-lace", "Zo\u00eb\u00a0Love-lace", "Zo\u00eb Love\u2011lace",
            "Zo\u00eb \u200bLove\u00ad-lace", "\ufeffZo\u00eb  Love-la\u00adce")
    dates = ("2026-12-23", "2026\u201112\u201123", "2026\u201012\u201023")
    for spellings, other in ((same, "Zoe Love-lace"), (dates, "2026-12-32")):
        for measured in spellings:
            for written in (*spellings, other):
                project.write("x.md", f"by {written}, now")
                status, out = project.check_places(
                    f"echo '{measured}'", "file = 'x.md'\nfind = 'by {value}, now'",
                    "file = 'x.md'\nregex = 'by (.+), now'", more="type = 'text'")
                assert (status, "WRONG" in out) == ((1, True) if written == other else (0, False)), ascii(out)


def test_hostile_text_is_read_and_searched_in_time():
    units = ("1\u00a0", "&1;1", "<!---->", "<!--", "<b>", " ", "\n", "-\n", "1,", "1 ", "7", "a-\n", "&nbsp;", "- 1 ",
             "\\u0031", "tests ", "by ", "\u00ad", "[", "](", "**", "_", "~", "1 - ", "\f1", "1|", "- ", "> ", "|a", "`",
             "[^a", "<b ", "](a(", "1**", "][", "1\n> ", "by [", "~~1", "a\u0301", "\u0301\u0316", "<a><div>", "x. A", "to ",
             "# 1\n", "> 1 ", "<s>", "<s>1</s>", "1{,}", "1%2C", "\u2705", "1 \u2705 ", "\u6d4b1", "1\u20ac ", "<script>")
    finds = ("{value} tests", "all {value} tests", "Tests: {value}", "by {value}, now", "{value} license", "| {value} |")
    for unit in units:
        for start, end in (("", ""), ("all 1", "x"), ("Tests: 418", "x")):
            source = start + unit * (6_000 // len(unit)) + end
            for read in (verbatim, markdown_text):
                started = time.monotonic()
                content = read(source).content
                for find in finds:
                    place = SimpleNamespace(find=config._template(find, ""), regex=None)
                    list(match.numbers(place, Text(content, "page")))
                    list(match.texts(place, Text(content, "page"), "Ada-Lovelace 1"))
                assert time.monotonic() - started < 2, (read, start, unit)
