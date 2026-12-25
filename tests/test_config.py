import re
import tomllib
from pathlib import Path

from factwarden.cli import main

ROOT = Path(__file__).parent.parent
GOOD = "[[fact]]\nid = 'a'\nrun = 'touch ran; echo 5'\n[[fact.place]]\nfile = 'x.md'\nfind = '{value} tests'\n"


def test_a_config_mistake_stops_the_run_before_any_command(project):
    for old, new, reason in (
        ("[[fact]]", "[[fatc]]", "unknown key 'fatc'"),
        (GOOD, "", "lists no facts"),
        (GOOD, "[[fact]", "not valid TOML"),
        ("[[fact.place]]\nfile = 'x.md'\nfind = '{value} tests'\n", "", "lists no places"),
        ("find =", "floor_witin = 3\nfind =", "unknown key 'floor_witin'"),
        ("find =", "url = 'https://example.com'\nfind =", "exactly one of"),
        ("file = 'x.md'", "url = 'file:///etc/passwd'", "must start with http"),
        ("file = 'x.md'", "file = 'x.md'\nsource = 'x.tex'", "only applies to a pdf"),
        ("file = 'x.md'", "pdf = 'x.pdf'\nraw = true", "does not apply to a pdf"),
        ("{value} tests", "tests", "{value} exactly once"),
        ("find = '{value} tests'", "regex = '\\d+ tests'", "exactly one (group)"),
        ("find = '{value} tests'", "regex = '(\\d+ tests'", "bad pattern"),
        ("run =", "github_token = 'yes'\nrun =", "github_token is true or false"),
        ("find =", "floor_within = true\nfind =", "must be a number"),
        ("find =", "pinned = 5\nfind =", "pinned must be a non-empty string"),
        ("find =", "pinned = '5 or 6'\nfind =", "pinned must be one number"),
        ("find =", "pinned = '5'\nfloor_within = 1\nfind =", "does not apply to a pinned place"),
        (GOOD, GOOD + GOOD, "share the id 'a'"),
        ("file = 'x.md'", "url = 'http://[bad/'", "not a valid address"),
        ("file = 'x.md'", "url = 'http://host:port/'", "not a valid address"),
        (GOOD, "[settings]\ncommand_timeout = inf\n" + GOOD, "at most 86400"),
        (GOOD, "[settings]\nfetch_timeout = nan\n" + GOOD, "at most 86400"),
    ):
        project.write("facts.toml", GOOD.replace(old, new))
        status, out = project.check()
        assert status == 2, new
        assert reason in out, new
    assert not (project.root / "ran").exists()


def test_a_byte_order_mark_does_not_spoil_the_config(project):
    project.write("x.md", "5 tests")
    project.write("facts.toml", "\ufeff" + GOOD)
    status, out = project.check()
    assert status == 0, out


def test_list_shows_the_commands_and_runs_none(project):
    project.write("facts.toml", GOOD)
    status, out = project.check("--list")
    assert status == 0
    assert "touch ran; echo 5" in out and "x.md" in out
    assert not (project.root / "ran").exists()


def test_nothing_printed_can_hide_part_of_a_command_or_page(project, site):
    site.pages["/"] = (200, {"Content-Type": "text/plain"}, b"by Bob\x1b[2K\rby Ada")
    project.write("facts.toml", "[[fact]]\nid = \"a\\u001b[1A\"\ntype = 'text'\n"
                                "run = \"echo 5; touch ran #\\r  runs   echo 5\\u001b[2K\\u202e\\ntrue\"\n"
                                f"[[fact.place]]\nurl = '{site.url}/'\nfind = 'by {{value}}'\n")
    status, listed = project.check("--list")
    assert status == 0
    assert "echo 5; touch ran #\\r  runs   echo 5\\x1b[2K\\u202e\n       | true\n" in listed
    status, checked = project.check()
    assert status == 1 and "Bob" in checked
    for out in (listed, checked):
        assert all(char.isprintable() or char == "\n" for char in out), ascii(out)


def test_nothing_printed_is_blank_or_commands_the_runner(project):
    unseen = "\u3164\u115f\u2800\u034f\ufe0f\U000e0101"
    project.write("facts.toml", f"[[fact]]\nid = '::stop-commands::x'\nrun = 'echo 5 #{unseen}'\n"
                                "[[fact.place]]\nfile = 'x.md'\nfind = '{value} tests'\n")
    for arguments in (["--list"], []):
        _, out = project.check(*arguments)
        assert not any(char in out for char in unseen), ascii(out)
        assert not any(line.lstrip().startswith("::") for line in out.splitlines()), out
    assert "\\u3164\\u115f\\u2800\\u034f\\ufe0f\\U000e0101" in project.check("--list")[1]


def test_offline_says_what_it_did_not_check(project, site):
    project.write("x.md", "5 tests")
    project.write("facts.toml", GOOD + f"[[fact.place]]\nurl = '{site.url}'\nfind = '{{value}} tests'\n")
    status, out = project.check("--offline")
    assert status == 0
    assert "0 problems, 1 ok, 1 skipped" in out
    assert site.seen == []


def test_only_rejects_an_unknown_fact(project):
    project.write("facts.toml", GOOD)
    status, out = project.check("--only", "typo")
    assert (status, "no fact has the id typo" in out) == (2, True)


def test_the_readme_installs_the_version_the_command_reports(capsys):
    assert main(["--version"]) == 0
    version = capsys.readouterr().out.removeprefix("factwarden ").strip()
    assert version == tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert re.findall(r"OmegaKavya/factwarden@v?(\S+)", readme) == [version, version]
    assert re.findall(r"repo: \S+/factwarden\n +rev: v(\S+)", readme) == [version]
