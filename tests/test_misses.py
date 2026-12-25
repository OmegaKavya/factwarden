"""Each test plants one kind of stale fact and expects the tool to name it."""
import os
import shutil
import subprocess
import sys
import time

from conftest import EXAMPLE, build_guide

from factwarden import read


def test_a_copy_left_behind_is_named_with_its_line(project):
    project.write("README.md", "# Kiln\n\nCovered by 418 tests.\n")
    project.write("docs/about.md", "# About\n\nIt has\n395 tests in all, and 418 tests in CI.\n")
    status, out = project.check_places(
        "echo 418",
        "file = 'README.md'\nfind = '{value} tests'",
        "file = 'docs/about.md'\nfind = '{value} tests'",
    )
    assert status == 1
    assert "ok         README.md:3" in out
    assert "WRONG      docs/about.md:4  '395 tests' should say 418" in out
    assert "1 problem, 2 ok" in out


def test_a_badge_url_carrying_the_old_number(project):
    project.write("README.md", "![t](https://img.shields.io/badge/tests-395%20passing-green)\n418 tests\n")
    status, out = project.check_places(
        "echo 418",
        "file = 'README.md'\nfind = '{value} tests'",
        "file = 'README.md'\nfind = 'badge/tests-{value}%20passing'",
    )
    assert status == 1
    assert "WRONG      README.md:1  'badge/tests-395%20passing' should say 418" in out


PINNED = """
[[fact]]
id = "release"
type = "text"
run = "echo 1.5.0"
[[fact.place]]
file = "README.md"
find = "rev: {value}"
[[fact.place]]
file = "README.md"
find = "the 2024 benchmark: rev: {value}"
pinned = "1.4.2"
"""


def test_a_pinned_value_stays_while_the_others_follow_the_fact(project):
    project.write("facts.toml", PINNED)
    for install, example, status, expected in (
        ("1.5.0", "1.4.2", 0, ("ok         README.md:2", "pinned     README.md:4", "1 ok, 1 pinned")),
        ("1.4.2", "1.4.2", 1, ("WRONG      README.md:2  'rev: 1.4.2' should say 1.5.0", "1 problem, 0 ok, 1 pinned")),
        ("1.5.0", "1.5.0", 1, ("should say 1.4.2, where it is pinned", "1 problem, 2 ok")),
    ):
        project.write("README.md", f"Install:\nrev: {install}\n\nRun the 2024 benchmark: rev: {example}\n")
        assert project.check()[0] == status, (install, example)
        out = project.check()[1]
        assert all(text in out for text in expected), out
    assert "pinned to 1.4.2" in project.check("--list")[1]


def test_a_pin_cannot_hide_a_stale_value(project):
    # The pin's words are so few that they match the install line too.
    project.write("facts.toml", PINNED.replace("the 2024 benchmark: ", ""))
    for text, reason in (("Install:\nrev: 1.4.2\n\nBenchmark:\nrev: 1.4.2\n", "not the only match"),
                         ("Install:\nrev: 1.4.2\n", "besides a pinned value")):
        project.write("README.md", text)
        status, out = project.check()
        assert (status, reason in out) == (1, True), out
    # A stale value right after the pinned one, up to the same closing words.
    for find, pin, text in (
        ("rev: {value} id: main", "rev: {value} id: lint", "rev: 1.4.2\nid: lint\nrev: 1.4.0\nid: main\n\nrev: 1.5.0\nid: main\n"),
        ("{value} to install", "{value} to compare", "1.4.2 to compare and 1.4.0 to install\n\n1.5.0 to install\n"),
    ):
        project.write("facts.toml", PINNED.replace("the 2024 benchmark: rev: {value}", pin).replace('"rev: {value}"', f'"{find}"'))
        project.write("README.md", text)
        status, out = project.check()
        assert status == 1 and "WRONG" in out and "1.4.0" in out and "1 ok, 1 pinned" in out, out
    # A pin in one file says nothing about another.
    project.write("facts.toml", PINNED.replace('file = "README.md"', 'file = "OTHER.md"', 1))
    project.write("OTHER.md", "rev: 1.4.2\n")
    project.write("README.md", "Run the 2024 benchmark: rev: 1.4.2\n")
    status, out = project.check()
    assert status == 1 and "WRONG      OTHER.md:1" in out, out


def test_a_place_where_the_fact_is_gone_fails(project):
    project.write("README.md", "Covered by a large test suite.\n")
    project.write("floor.md", "395+ tests\n")
    for name in ("README.md", "floor.md", "missing.md"):
        status, out = project.check_places("echo 418", f"file = '{name}'\nfind = '{{value}} tests'")
        assert status == 1, name
        assert " ok " not in out.splitlines()[1], name


def test_a_floor_may_be_neither_too_high_nor_far_too_low(project):
    for floor, status, reason in (
        ("418+", 0, ""), ("395+", 0, ""), ("318+", 0, ""),
        ("425+", 1, "claims more than the measured 418"),
        ("290+", 1, "is more than 100 below the measured 418"),
        ("1,395+", 1, "claims more than the measured 418"),
    ):
        project.write("README.md", f"{floor} tests\n")
        got, out = project.check_places(
            "echo 418", "file = 'README.md'\nfind = '{value}+ tests'\nfloor_within = 100")
        assert (got, reason in out) == (status, True), floor


def test_a_pdf_that_disagrees_with_the_measurement(project):
    project.pdf("cv.pdf", "Curriculum\nBacked by 395 automated\ntests in all")
    place = "pdf = 'cv.pdf'\nfind = '{value} automated tests'"
    status, out = project.check_places("echo 418", place)
    assert status == 1
    assert "WRONG      cv.pdf page 1  '395 automated tests' should say 418" in out
    project.pdf("cv.pdf", "Curriculum\nBacked by 418 automated\ntests in all")
    assert project.check_places("echo 418", place)[0] == 0


def test_a_pdf_older_than_its_source(project):
    pdf = project.pdf("cv.pdf", "418 tests")
    place = "pdf = 'cv.pdf'\nsource = 'cv.txt'\nfind = '{value} tests'"
    assert project.check_places("echo 418", place)[0] == 0
    os.utime(pdf, (1_000_000, 1_000_000))
    status, out = project.check_places("echo 418", place)
    assert status == 1
    assert "OLD        cv.pdf  built before its source cv.txt" in out


def test_commit_times_decide_when_git_holds_both_files(project, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    # Some machines trust every directory in the system config.
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def git(*arguments, day=1, **options):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *arguments],
                              cwd=project.root, check=True, capture_output=True, text=True, **options,
                              env=os.environ | {"GIT_COMMITTER_DATE": f"2020-01-0{day}T00:00:00Z"}).stdout

    place = "pdf = 'cv.pdf'\nsource = 'cv.txt'\nfind = '{value} tests'"
    pdf = project.pdf("cv.pdf", "418 tests")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "both")
    os.utime(pdf, (1_000_000, 1_000_000))
    assert project.check_places("echo 418", place)[0] == 0

    source = project.write("cv.txt", "418 tests and a new line")
    git("commit", "-qam", "source only", day=2)
    os.utime(source, (1_000_000, 1_000_000))
    os.utime(pdf)
    status, out = project.check_places("echo 418", place)
    assert status == 1 and "OLD        cv.pdf" in out

    # A signed commit, whose signature report git can print before the time.
    signer = project.write("signer", "#!/bin/sh\necho good >&2\n")
    signer.chmod(0o755)
    signature = "\ngpgsig -----BEGIN PGP SIGNATURE-----\n x\n -----END PGP SIGNATURE-----\n\n"
    signed = git("cat-file", "commit", "HEAD").replace("\n\n", signature, 1)
    git("update-ref", "HEAD", git("hash-object", "-t", "commit", "-w", "--stdin", input=signed).strip())
    git("config", "gpg.program", str(signer))
    git("config", "log.showSignature", "true")
    assert "good" in git("log", "-1", "--format=%ct")
    status, out = project.check_places("echo 418", place)
    assert status == 1 and "OLD        cv.pdf" in out

    # File times alone would call the PDF new, so git failing must not be
    # mistaken for git not holding the files.
    for name, value in (("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1"), ("PATH", "/nowhere")):
        with monkeypatch.context() as patch:
            patch.setenv(name, value)
            status, out = project.check_places("/bin/echo 418", place)
            assert status == 1 and "UNREADABLE cv.pdf  cannot tell whether it is older" in out, name

    clone = project.root / "clone"
    git("clone", "-q", "--depth", "1", f"file://{project.root}", str(clone))
    project.root = clone
    status, out = project.check_places("echo 418", place)
    assert status == 1 and "shallow clone" in out


def test_a_live_page_still_serving_the_old_value(project, site):
    place = f"url = '{site.url}/'\nfind = '{{value}} tests'"
    site.html("/", "<script>var next = '418 tests'</script><p><b>395</b>\n tests</p>")
    status, out = project.check_places("echo 418", place)
    assert status == 1
    assert f"WRONG      {site.url}/  '395 tests' should say 418" in out
    assert "0 ok" in out
    site.html("/", "<p><b>418</b>&nbsp;tests</p>")
    assert project.check_places("echo 418", place)[0] == 0


def test_a_live_pdf_and_raw_page_source(project, site):
    old = project.pdf("cv.pdf", "395 tests").read_bytes()
    site.pages["/cv.pdf"] = (200, {"Content-Type": "application/octet-stream"}, old)
    site.html("/", '<meta name="description" content="395 tests"><p>418 tests</p>')
    status, out = project.check_places(
        "echo 418",
        f"url = '{site.url}/cv.pdf'\nfind = '{{value}} tests'",
        f"url = '{site.url}/'\nraw = true\nfind = 'content=\"{{value}} tests'",
        f"url = '{site.url}/'\nfind = '{{value}} tests'",
    )
    assert status == 1
    assert f"WRONG      {site.url}/cv.pdf page 1" in out
    assert f"WRONG      {site.url}/ line 1" in out
    assert "2 problems, 1 ok" in out


def test_a_page_that_cannot_be_read_fails_within_the_timeout(project, site):
    def trickle():
        for _ in range(100):
            time.sleep(0.2)
            yield b"418 tests "

    site.pages["/slow"] = (200, {"Content-Type": "text/plain"}, trickle())
    site.pages["/file"] = (302, {"Location": f"file://{project.write('x', '418 tests')}"}, b"")
    site.pages["/gone"] = (404, {"Content-Type": "text/plain"}, b"418 tests")
    started = time.monotonic()
    status, out = project.check_places("echo 418", *(
        f"url = '{site.url}/{path}'\nfind = '{{value}} tests'" for path in ("slow", "file", "gone")))
    assert status == 1
    assert out.count("UNREADABLE") == 3 and "0 ok" in out
    assert time.monotonic() - started < 5


def test_github_profile_text(project, site, monkeypatch):
    monkeypatch.setenv("GITHUB_API_URL", site.url)
    monkeypatch.setenv("GH_TOKEN", "secret")
    site.pages["/repos/octo/octo/readme"] = (302, {"Location": "/moved"}, b"")
    site.pages["/moved"] = (200, {}, b"Hi\nI keep 395 tests green\n")
    site.pages["/users/octo"] = (200, {}, b'{"bio": "418 tests and counting"}')
    status, out = project.check_places(
        "echo 418",
        "github_readme = 'octo'\nfind = '{value} tests'",
        "github_bio = 'octo'\nfind = '{value} tests'",
    )
    assert status == 1
    assert "WRONG      github_readme:octo line 2  '395 tests' should say 418" in out
    assert "ok         github_bio:octo" in out
    sent = {path: headers.get("Authorization") for path, headers in site.seen}
    assert sent == {"/repos/octo/octo/readme": "Bearer secret", "/moved": None, "/users/octo": "Bearer secret"}


def test_a_command_gets_the_github_token_only_when_the_fact_says_so(project, monkeypatch):
    project.write("x.md", "418 tests")
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.setenv(name, "secret")
        for more, printed in (("", ""), ("github_token = false", ""), ("github_token = true", "secret")):
            status, out = project.check_places(
                f'test "${name}" = "{printed}" && echo 418', "file = 'x.md'\nfind = '{value} tests'", more=more)
            assert status == 0, (name, more, out)
            assert ("with the GitHub token" in project.check("--list")[1]) == bool(printed)
        monkeypatch.delenv(name)


def test_a_command_run_from_a_git_hook_cannot_touch_the_commit(project, monkeypatch):
    index = project.write("commit/index.lock", "")
    monkeypatch.setenv("GIT_INDEX_FILE", str(index))
    monkeypatch.setenv("GIT_DIR", str(index.parent))
    project.write("README.md", "1 tests")
    status, out = project.check_places("mkdir other && cd other && git init -q . && touch a && git add a && git ls-files | wc -l",
                                       "file = 'README.md'\nfind = '{value} tests'")
    assert status == 0, out
    assert index.read_bytes() == b"" and [path.name for path in index.parent.iterdir()] == ["index.lock"]


def test_a_failed_measurement_is_never_a_match(project):
    project.write("README.md", "418 tests, 0 tests, None tests\n")
    place = "file = 'README.md'\nregex = '(418) tests'"
    for run, more, reason in (
        ("echo 418; exit 3", "", "exited with status 3"),
        ("no-such-command-here", "", "exited with status 127"),
        ("true", "", "printed nothing"),
        ("echo 418 passed", "", "expected one number"),
        ("echo collected none", "extract = '(\\d+) tests'", "matched nothing"),
        ("echo 418 tests, 12 tests", "extract = '(\\d+) tests'", "different values: 12, 418"),
    ):
        status, out = project.check_places(run, place, more=more)
        assert status == 1, run
        assert "FAILED" in out and reason in out, run
        assert "1 problem, 0 ok" in out, run


def test_a_command_that_leaves_its_group_is_reported(project):
    project.write("README.md", "418 tests\n")
    leave = f"{sys.executable} -c 'import os, time; os.setsid(); time.sleep(3)' & exit 0"
    project.write("facts.toml", f"[settings]\ncommand_timeout = 1\n[[fact]]\nid = 't'\nrun = \"{leave}\"\n"
                                "[[fact.place]]\nfile = 'README.md'\nfind = '{value} tests'\n")
    status, out = project.check()
    assert status == 1 and "took longer than 1 seconds" in out


def test_an_unexpected_error_hides_nothing_else(project, monkeypatch):
    project.write("a.md", "418 tests")
    project.write("b.md", "395 tests")
    decode = read.decode
    monkeypatch.setattr(read, "decode", lambda body, **how: 1 / 0 if body.startswith(b"418") else decode(body, **how))
    places = "".join(f"[[fact.place]]\nfile = '{name}'\nfind = '{{value}} tests'\n" for name in ("a.md", "b.md"))
    project.write("facts.toml", f"[[fact]]\nid = 'nul'\nrun = \"echo \\u0000\"\n{places}"
                                f"[[fact]]\nid = 'tests'\nrun = 'echo 418'\n{places}")
    status, out = project.check()
    assert status == 1
    assert "ERROR      echo \\x00  unexpected ValueError" in out
    assert "ERROR      a.md  unexpected ZeroDivisionError" in out
    assert "WRONG      b.md:1" in out


def test_a_hanging_command_is_stopped_with_its_children(project):
    project.write("README.md", "418 tests\n")
    project.write("facts.toml", "[settings]\ncommand_timeout = 0.5\n[[fact]]\nid = 't'\n"
                                "run = 'echo 418; (sleep 2; touch survived) | cat'\n"
                                "[[fact.place]]\nfile = 'README.md'\nfind = '{value} tests'\n")
    status, out = project.check()
    assert status == 1 and "took longer than 0.5 seconds" in out
    time.sleep(2.2)
    assert not (project.root / "survived").exists()


def test_the_example_project_end_to_end(project, site):
    shutil.copytree(EXAMPLE, project.root, dirs_exist_ok=True)
    build_guide.build(project.root / "guide.txt", project.root / "guide.pdf")
    config = (project.root / "facts.toml").read_text().replace("http://127.0.0.1:8765", site.url)
    project.write("facts.toml", config)
    page = (project.root / "site" / "index.html").read_text()
    site.html("/", page)
    assert project.check() == (0, project_output(site.url))

    with open(project.root / "species.csv", "a") as species:
        species.write("Common swift,air\n")
    status, out = project.check()
    assert status == 1
    assert "4 problems, 3 ok" in out


def project_output(url):
    return f"""\
species = 12
  ok         README.md:5  'field list of 12 species'
  ok         README.md:3  'badge/species-12-blue'
  ok         guide.pdf page 1  'describes 12 species'
  ok         {url}/  '10+ species'
  ok         {url}/ line 6  'content="A field list of 12 species.'
release = 2.3.0
  ok         README.md:5  'Current release: 2.3.0'
  ok         guide.pdf page 1  'field guide, release 2.3.0'

0 problems, 7 ok
"""
