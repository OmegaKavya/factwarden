"""What a place says once its markup is read, and what is lost by reading it wrongly."""
import time


LONG = "https://example.com/" + "a" * 400
TABLE = "| OS | What | Count | Kind |\n|---|---|---|---|\n| Linux | **Tests** | [418](a) | unit |\n|macOS|Tests|`395`|unit|"
HIDING = ("script", "style", "iframe", "template", "video", "noscript", "textarea", "title", "dialog", "del", "s")
NUMBERS = (
    # file, text, find, what is printed for a measured 418
    ("x.md", f"418 tests\n\n[418]({LONG}) million tests", "{value} tests", ["ok", "UNCLEAR"]),
    ("x.md", f"Tests: [418]({LONG}) million", "Tests: {value}", ["UNCLEAR"]),
    ("x.md", f"[395]({LONG}) tests", "{value} tests", ["WRONG"]),
    ("x.md", "~~418~~ 395 tests", "{value} tests", ["WRONG"]),
    ("x.md", "Tests: ~~418~~ 395", "Tests: {value}", ["WRONG"]),
    ("x.md", "Tests: ~~395~~ 418", "Tests: {value}", ["ok"]),
    ("x.md", "~~418 tests~~", "{value} tests", ["NOT FOUND"]),
    ("x.md", "~~4~~18 tests, ~~1~~418 tests", "{value} tests", ["UNCLEAR", "UNCLEAR"]),
    ("x.html", "<del>418</del> <ins>395</ins> tests", "{value} tests", ["WRONG"]),
    ("x.html", "Tests: <s>395</s> 418", "Tests: {value}", ["ok"]),
    ("x.md", "Requires Python 3.11. All tests pass. 418 tests", "{value} tests", ["ok"]),
    ("x.md", "Run the latest tests first. 418 tests", "{value} tests", ["ok"]),
    ("x.md", "March 2026\n\n## Tests\n\n418 tests", "{value} tests", ["ok"]),
    ("x.md", "March 2026\n## Tests\n\n418 tests", "{value} tests", ["ok"]),
    ("x.html", "<p>March 2026<h2>Tests</h2><p>418 tests", "{value} tests", ["ok"]),
    ("x.txt", "March 2026\n\nTests\n\n418 tests", "{value} tests", ["ok"]),
    ("x.html", "<div>395</div><div>tests</div>", "{value}\\n\\ntests", ["WRONG"]),
    # Emphasis is only removed where it is emphasis.
    ("x.md", "Tests: 418*", "Tests: {value}", ["UNCLEAR"]),
    ("x.md", "Tests: `418*`", "Tests: {value}", ["UNCLEAR"]),
    ("x.md", "Tests: **418", "Tests: {value}", ["UNCLEAR"]),
    ("x.txt", "Tests: **418**", "Tests: {value}", ["UNCLEAR"]),
    ("x.txt", "<b>418</b> tests", "<b>{value}</b> tests", ["ok"]),
    ("x.md", "Tests: **395**", "Tests: **{value}**", ["WRONG"]),
    ("x.md", "![tests](https://img.example/badge/tests-395-green)", "badge/tests-{value}-green", ["WRONG"]),
    ("x.md", "<a href=x>\n<img src='badge/tests-395-green'></a>", "badge/tests-{value}-green", ["WRONG"]),
    ("x.md", "```\n395 tests\n```", "{value} tests", ["WRONG"]),
    ("x.html", "<a>x<div hidden>y<a>418 tests</a></div>", "{value} tests", ["NOT FOUND"]),
    ("x.html", "<a><template><a>418 tests</a></template>", "{value} tests", ["NOT FOUND"]),
    ("x.html", "<b><div hidden></b>418 tests</div>", "{value} tests", ["NOT FOUND"]),
    ("x.html", "<span><div hidden></span>418 tests</div>", "{value} tests", ["NOT FOUND"]),
    ("x.md", "395  \ntests", "{value} tests", ["WRONG"]),
    ("x.html", "395 <br>\n tests", "{value} tests", ["WRONG"]),
    ("x.html", "395\n<br> tests", "{value} tests", ["WRONG"]),
    ("x.html", "<table>\n<tr>\n<td>\n<p>Tests</p>\n</td>\n<td>\n<div>\n395</div>\n</td></table>", "| Tests | {value} |", ["WRONG"]),
    ("x.html", "<table><tr><td>Tests<td>395</table>", "| Tests | {value} |", ["WRONG"]),
    # A row is one line, whichever of its cells the known words are in.
    ("x.md", TABLE, "| Tests | {value}", ["ok", "WRONG"]),
    ("x.md", TABLE, "{value} | unit", ["ok", "WRONG"]),
    ("x.md", TABLE, "| Tests | {value} | unit |", ["ok", "WRONG"]),
    ("x.md", TABLE, "| macOS | Tests | {value} | unit |", ["WRONG"]),
    # A picture for dark screens is an address as well.
    ("x.md", "<picture><source srcset='b/tests-395-dark.svg'><img src='b/tests-418-green.svg'></picture>",
     "tests-{value}-", ["WRONG", "ok"]),
    # A sentence runs on across the sign of a comment or a quotation.
    ("x.py", "# 418 tests\n# checked with 395\n# tests", "{value} tests", ["ok", "WRONG"]),
    ("x.js", "/**\n * 418 tests\n * checked with 395\n * tests", "{value} tests", ["ok", "WRONG"]),
    ("x.txt", "> 418 tests\n> checked with 395\n> tests", "{value} tests", ["ok", "WRONG"]),
    ("x.py", "# in batches of 1\n# 418 tests", "{value} tests", ["UNCLEAR"]),
    ("x.py", "# in 2026\n#\n# tests: 418", "{value} tests", ["NOT FOUND"]),
    ("x.py", "x = 395\n# tests come next\ny = 418", "{value} tests", ["NOT FOUND"]),
    ("x.txt", "* 395\n* tests", "{value} tests", ["NOT FOUND"]),
    ("x.py", "# Suite: a\n# Tests: 395", "# Tests: {value}", ["WRONG"]),
    # Arrows, menus and separators are no ranges.
    ("x.md", "pytest -> 418 tests, => 418 tests, Home > 418 tests", "{value} tests", ["ok"] * 3),
    ("x.md", "Python 3.11 \u2022 418 tests \u00b7 12 stars | 418 tests", "{value} tests", ["ok"] * 2),
    ("x.md", "Tests: 418 \u2022 12 stars\n\nTests: 418 | 12\n\nTests: 418 -- 12 skipped", "Tests: {value}", ["ok"] * 3),
    ("x.md", "Tests: 418 - 2026-03-04", "Tests: {value}", ["ok"]),
    ("x.md", "Tests: 418 -> 500\n\nTests: 418 \u2192 500", "Tests: {value}", ["UNCLEAR"] * 2),
    ("x.md", "HTTP/1.1 418 tests and ~418 tests", "{value} tests", ["ok"] * 2),
    ("x.md", "$418 raised, -$418 raised, 400-$418 raised", "{value} raised", ["ok", "UNCLEAR", "UNCLEAR"]),
    ("x.md", "Raised: 418\u20ac\n\nRaised: 418\u20ac million", "Raised: {value}", ["ok", "UNCLEAR"]),
    ("x.md", "418[^1] tests\n\n[^1]: https://example.com/a", "{value} tests", ["ok"]),
    # Ornaments say nothing, unlike the signs of arithmetic among them.
    ("x.md", "Tests: 418\u2705\n\nTests: \u2705 418\n\nTests: 418\u2796", "Tests: {value}", ["ok", "ok", "UNCLEAR"]),
    ("x.md", "\u2b50418 stars, 418 \u2b50 stars, 395\u2b50 stars, 1\u2b50418 stars", "{value} stars",
     ["ok", "ok", "WRONG", "UNCLEAR"]),
    # The far end of a range and a limit may be marked as well.
    ("x.md", "Tests: 418 - 420 marks\n\nTests: 418 to 420 separate\n\nTests: 418 - 20 May 2026", "Tests: {value}", ["UNCLEAR"] * 3),
    ("x.md", "Tests: 418 - ~420\n\nTests: 418 \u2192 ~420\n\nTests: 418 \u2716\ufe0f 10\n\nTests: 418 \u2a2f 10", "Tests: {value}", ["UNCLEAR"] * 4),
    *(("x.txt", f"{limit}418 raised", "{value} raised", ["UNCLEAR"]) for limit in (
        "over $", "less than \u20ac", "nearly $", "\u2265 $", "< $", "between $400 and $", "over ~", "over EUR ", "400 - ~",
        "EUR1 ", "CHF1 ", "Rs.1 ", "1\u2764\ufe0f")),
    ("x.md", "Step 3 -> 418 tests", "{value} tests", ["ok"]),
    # Every line that opens with the sign is seen, not only the first.
    ("x.rs", "//! Tests: 418\n//! Tests: 395", "//! Tests: {value}", ["ok", "WRONG"]),
    ("x.txt", "> > Tests: 418\n> > Tests: 395", "> > Tests: {value}", ["ok", "WRONG"]),
    # Languages without spaces between words: the known words are found anywhere,
    # and a letter that touches the value has to be among them.
    ("x.md", "我们有418个测试。还有395个测试", "有{value}个测试", ["ok", "WRONG"]),
    ("x.md", "现有418个测试。超过418个测试", "{value}个测试", ["UNCLEAR"] * 2),
    ("x.md", "現在のテストは395件です", "テストは{value}件", ["WRONG"]),
    ("x.md", "มีการทดสอบ395รายการในนี้", "ทดสอบ{value}รายการ", ["WRONG"]),
    ("x.md", "测试：418。测试：418万。测试：约395个", "测试：{value}", ["ok", "UNCLEAR", "UNCLEAR"]),
    ("x.md", "测试：418到500。测试：418至500个。测试：418 到 500", "测试：{value}", ["UNCLEAR"] * 3),
    ("x.md", "400到418个测试。400 到 418个测试。418个测试到500个", "{value}个测试", ["UNCLEAR"] * 3),
    *(("x.md", f"418 tests\n\n{tag}\n\n395 tests", "{value} tests", ["ok", "WRONG"])
      for name in HIDING for tag in (f"Use <{name}> here.", f"<{name}>\nx")),
)
TEXTS = (
    # file, text, find, measured, printed
    ("x.md", "a Rust library. a Java library", "a {value} library", "Rust", ["ok", "WRONG"]),
    ("x.md", "a Rust library. a Scala library", "a {value} library", "Rust", ["ok", "WRONG"]),
    ("x.md", "in Paris since 1. in Berlin since 2", "in {value} since", "Paris", ["ok", "WRONG"]),
    ("x.md", "in Paris since 1. in Stoke in Trent since 2", "in {value} since", "Paris", ["ok", "WRONG"]),
    ("x.md", "run `pkg._load`", "run {value}", "pkg.load", ["WRONG"]),
    ("x.txt", "run pkg._load", "run {value}", "pkg.load", ["WRONG"]),
    ("x.txt", "see tests/_unit", "see {value}", "tests/unit", ["WRONG"]),
    ("x.md", "see `src/*.py`", "see {value}", "src/.py", ["WRONG"]),
    ("x.txt", "see src/*.py", "see {value}", "src/.py", ["WRONG"]),
    ("x.md", f"License: [MIT]({LONG}) No Attribution", "License: {value}", "MIT", ["UNCLEAR"]),
    ("x.md", "branch `__main__`", "branch {value}", "main", ["WRONG"]),
    ("x.txt", "branch __main__", "branch {value}", "main", ["WRONG"]),
    ("x.txt", "the __main__ branch", "{value} branch", "main", ["WRONG"]),
    ("x.md", "edit `*.md` files", "edit {value} files", ".md", ["WRONG"]),
    ("x.txt", "*.md files", "{value} files", ".md", ["UNCLEAR"]),
    ("x.md", "start `__init__.py`", "start {value}", "__init__.py", ["ok"]),
    ("x.txt", "start __init__.py", "start {value}", "__init__.py", ["ok"]),
    ("x.md", "by ~~Ada~~ Bob", "by {value}", "Ada", ["WRONG"]),
    ("x.md", "## Release 1.4.2 - 2026-03-04\n\n## Release 1.4.2 (4 March 2026)", "Release {value}", "1.4.2", ["ok"] * 2),
    ("x.md", "Release 1.4.2 - 1.6\n\nRelease 1.4.2 - 2", "Release {value}", "1.4.2", ["UNCLEAR"] * 2),
    ("x.md", "On 2026-03-04 - 1.4.2\n\nOn 2026-03-04 - 2026-04-01", "On {value}", "2026-03-04", ["UNCLEAR"] * 2),
    ("x.md", "Python 3.11+, Python 3.11's, Python 3.11+b2", "Python {value}", "3.11", ["ok", "ok", "UNCLEAR"]),
    # The known words are looked for as they are written, and as they are shown.
    ("x.md", "```\n__version__ = '1.4.1'\n```", "__version__ = '{value}'", "1.4.2", ["WRONG"]),
    ("x.md", "## Release 1.4.1", "## Release {value}", "1.4.2", ["WRONG"]),
    ("x.json", "by Jos\\u00e9 since 2", "Jos\\\\u00e9 since {value}", "2", ["ok"]),
    ("x.json", "by Jos\\u00e9", "by {value}", "Jos\\u00e9", ["ok"]),
    ("x.md", "Release 1.4.2 -> 1.4.10\n\nRelease 1.4.2 to 1.4.10\n\nRelease 1.4.2 - 1.10.12\n\nRelease 1.4.2 - v1.5.0",
     "Release {value}", "1.4.2", ["UNCLEAR"] * 4),
    ("x.md", "Release 1.4.2\xb7beta\n\nRelease 1.4.2\u2022rc1\n\nRelease 1.4.2到1.5.0\n\nRelease 1.4.2测试版",
     "Release {value}", "1.4.2", ["UNCLEAR"] * 4),
    ("x.md", "by Ada\xb7Lovelace\n\nby Ada \u2b50", "by {value}", "Ada", ["UNCLEAR", "ok"]),
    ("x.md", "Ada\xb7Lovelace wrote. \u2b50Lovelace wrote", "{value} wrote", "Lovelace", ["UNCLEAR", "ok"]),
    ("x.md", "小明 著", "{value} 著", "明", ["UNCLEAR"]),
    ("x.md", "李小明写的", "{value}写的", "小明", ["UNCLEAR"]),
    ("x.md", "대한민국 출시", "{value} 출시", "민국", ["UNCLEAR"]),
    ("x.md", "使用MIT许可证", "使用{value}许可", "MIT", ["ok"]),
    ("x.md", "版本1.4.2。版本1.4.1。", "版本{value}", "1.4.2", ["ok", "WRONG"]),
)


def printed(out):
    return [line[2:12].strip() for line in out.splitlines() if line.startswith("  ")]


def test_what_a_place_says(project, site):
    for rows, more in ((((*row[:3], "418", row[3]) for row in NUMBERS), ""), (TEXTS, "type = 'text'")):
        for name, text, find, measured, expected in rows:
            project.write(name, text)
            status, out = project.check_places(f"echo '{measured}'", f"file = '{name}'\nfind = \"{find}\"", more=more)
            assert printed(out) == expected, (text, out)
            assert status == int(set(expected) != {"ok"})
    for text, find, measured, expected in (("run __main__", "run {value}", "main", ["WRONG"]),
                                           ("*.md files", "{value} files", ".md", ["UNCLEAR"])):
        site.html("/", text)
        _, out = project.check_places(f"echo '{measured}'", f"url = '{site.url}/'\nraw = true\nfind = '{find}'",
                                      more="type = 'text'")
        assert printed(out) == expected, out


def test_a_find_made_of_markup_only_is_refused(project):
    for find in ("**{value}**", "<!-- v -->{value}<!-- /v -->", "[tests](badge/{value})", "# {value}"):
        for place, refused in (("file = 'x.md'", True), ("github_readme = 'a/b'", True), ("url = 'http://a.b/x.md?y'", True),
                               ("file = 'x.md'\nraw = true", False), ("file = 'x.txt'", False)):
            status, out = project.check_places("echo 1", f"{place}\nfind = '{find}'")
            assert (status == 2, "raw = true" in out) == (refused, refused), (place, find, out)


def test_spelled_out_separators_are_read_in_raw_text(project):
    for text, find in (("b/tests-1%2C418-green", "b/tests-{value}-green"), ("1{,}418 tests", "{value} tests"),
                       ("1\\,418 tests", "{value} tests"), ("1&nbsp;418 tests", "{value} tests")):
        project.write("x.txt", text)
        for measured, expected in (("1418", "ok"), ("418", "WRONG")):
            assert printed(project.check_places(f"echo {measured}", f"file = 'x.txt'\nfind = '{find}'")[1]) == [expected]


def test_a_regex_over_a_table_row_sees_one_line(project):
    project.write("x.md", TABLE)
    _, out = project.check_places("echo 418", r"""file = 'x.md'
regex = '(?m)^\| \w+ \| Tests \| (\d+) \| unit \|$'""")
    assert printed(out) == ["ok", "WRONG"], out


def test_every_place_is_named_by_its_line_in_the_source(project):
    filler = "one *two*\nthree [four](five)\n\n| a | b |\n|---|---|\n| c | d |\n\n- six\n\n```\nseven\n```\n\n<div>\neight\n</div>\n\n"
    project.write("x.md", filler + "nine\n**395**\ntests and ![b](badge/tests-395)\n")
    project.write("x.html", "<!-- a\nb -->\n<p\nid=a>x\n\n<script>\n1\n</script><b>395</b>\ntests")
    line = filler.count("\n") + 2
    _, out = project.check_places("echo 418", *(f"file = '{name}'\nfind = '{find}'" for name, find in (
        ("x.md", "{value} tests"), ("x.md", "badge/tests-{value}"), ("x.html", "{value} tests"))))
    assert f"x.md:{line} " in out and f"x.md:{line + 1} " in out and "x.html:8 " in out, out


def test_raw_searches_the_source_of_a_file(project):
    project.write("x.md", "**395** tests")
    place = "file = 'x.md'\nraw = true\nfind = '{}{{value}}{} tests'"
    assert printed(project.check_places("echo 418", place.format("", ""), place.format("**", "**"))[1]) == [
        "UNCLEAR", "WRONG"]


def test_long_runs_of_accents_are_cut(project):
    project.write("x.txt", "418 tests e" + "\u0301\u0316" * 400_000)
    started = time.monotonic()
    assert project.check_places("echo 418", "file = 'x.txt'\nfind = '{value} tests'")[0] == 0
    assert time.monotonic() - started < 3


def test_no_output_can_command_the_runner(project):
    project.write("x.txt", "by ##[add-mask]Bob\nby ##[error]\n")
    for run in ("echo Ada", "echo '##[error]x'", "echo '##[error]x' >&2; exit 1"):
        _, out = project.check_places(run, "file = 'x.txt'\nfind = 'by {value}'", more="type = 'text'")
        assert "##[" not in out + project.check("--list")[1], out
        assert not any(line.lstrip().startswith("::") for line in out.splitlines())


def test_many_claims_are_counted_and_not_all_printed(project):
    project.write("x.txt", "418 tests\n" * 10_000 + "395 tests\n" * 6_000 + "396 tests\n")
    started = time.monotonic()
    status, out = project.check_places("echo 418", "file = 'x.txt'\nfind = '{value} tests'")
    assert status == 1 and len(out.splitlines()) < 60
    assert "x.txt:10001 " in out and "5981 more" in out and "9980 more" in out
    assert "6001 problems, 10000 ok" in out
    assert time.monotonic() - started < 5
