"""Reading a live page the way a visitor's browser would, or not at all."""
import gzip
import time
import tracemalloc
import zlib

import pytest

from factwarden import read
from factwarden.page import PageError, unpack


def check(project, site, find="{value} tests"):
    status, out = project.check_places("echo 418", f"url = '{site.url}/'\nfind = '{find}'")
    return status, out.splitlines()[1]


def test_only_visible_text_counts(project, site):
    for page, find in (
        ("<noscript><p>418 tests</p></noscript>", "{value} tests"),
        ("<div hidden><p>418 tests</p></div>", "{value} tests"),
        ("<div style='display: none'>418 tests</div>", "{value} tests"),
        ("<template>418 tests</template><!-- 418 tests -->", "{value} tests"),
        # Hiding must end where the browser ends it, or it would swallow a stale claim.
        ("418 tests<p hidden>x<b>y<p>395 tests", "{value} tests"),
        ("418 tests<ul><li hidden>x<li>395 tests</ul>", "{value} tests"),
        ("418 tests<table><tr hidden><td>x<tr><td>395 tests</table>", "{value} tests"),
        ("418 tests<table><tbody hidden><tr><td>x<tbody><tr><td>395 tests</table>", "{value} tests"),
        ("418 tests<table><thead hidden><tr><td>x<tfoot><tr><td>395 tests</table>", "{value} tests"),
        ("418 tests<table><tr><td hidden>x<thead><tr><td>395 tests</table>", "{value} tests"),
        ("418 tests<table><caption hidden>x<tr><td>395 tests</table>", "{value} tests"),
        ("418 tests<button hidden>x<button>395 tests</button>", "{value} tests"),
        ("418 tests<a hidden>x<a>395 tests</a>", "{value} tests"),
        # A raised digit is no part of the number, and still changes what it says.
        ("418<sup>1</sup> tests", "{value} tests"),
        ("Tests: 418 <sup>2</sup>", "Tests: {value}"),
        ("1<ins>418</ins> tests", "{value} tests"),
        ("<x-n>1,</x-n><x-n>418</x-n> tests", "{value} tests"),
        ("1<br>418 tests", "{value} tests"),
        ("Tests: 418<span>k</span>", "Tests: {value}"),
    ):
        site.html("/", page)
        status, _ = check(project, site, find)
        assert status == 1, page
    site.html("/", "<table><tr><td>3</td><td>4<b>18</b></td><td>tests</td></tr></table>")
    assert check(project, site, "{value} | tests")[0] == 0


def test_charsets(project, site):
    text = "<p>T\u00e9sts\u2026: 418 pr\u00eats"
    for charset, body in (
        ("; charset=idna", text.encode()),
        ("; charset=unicode_escape", text.encode()),
        ("; charset=no-such-charset", b"<meta charset=latin-1>" + text.encode("cp1252")),
        ("", b"<meta charset='windows-1252'>" + text.encode("cp1252")),
        ("", b"<meta http-equiv=content-type content='text/html; charset=utf-16'>" + text.encode()),
        ("; charset=latin-1", ("\ufeff" + text).encode("utf-16-le")),
        ("; charset=latin-1", ("\ufeff" + text).encode()),
    ):
        site.pages["/"] = (200, {"Content-Type": f"text/html{charset}"}, body)
        status, line = check(project, site, "T\u00e9sts\u2026: {value} pr\u00eats")
        assert status == 0, (charset, body, line)


def test_compressed_answers(project, site, monkeypatch):
    page = b"<p>418 tests</p>"
    bare = zlib.compressobj(wbits=-15)
    monkeypatch.setattr(read, "MAX_BYTES", 10_000)
    for encoding, body, expected in (
        ("gzip", gzip.compress(page), "ok"),
        ("gzip", gzip.compress(page[:8]) + gzip.compress(page[8:]), "ok"),
        ("deflate", zlib.compress(page), "ok"),
        ("deflate", bare.compress(page) + bare.flush(), "ok"),
        ("gzip", gzip.compress(page)[:-6], "cut short"),
        ("gzip", page, "cannot unpack"),
        ("gzip", gzip.compress(page + bytes(5_000_000)), "larger than 10,000 bytes once unpacked"),
        ("br", page, "'br' compression, which is not supported"),
    ):
        site.pages["/"] = (200, {"Content-Type": "text/html", "Content-Encoding": encoding}, body)
        status, line = check(project, site)
        assert status == (0 if expected == "ok" else 1), (encoding, line)
        assert expected in line, (encoding, line)


def test_unpacking_stops_at_the_limit():
    bomb = gzip.compress(bytes(50_000_000))
    tracemalloc.start()
    with pytest.raises(PageError):
        unpack(bomb, "gzip", 10_000)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 2_000_000


def test_a_partial_answer_is_not_a_page(project, site):
    for status, headers, body in (
        (200, {"Content-Length": "5000"}, b"418 tests"),
        (200, {"Transfer-Encoding": "chunked"}, b"9\r\n418 tests\r\n"),
        (206, {}, b"418 tests"),
    ):
        site.pages["/"] = (status, {"Content-Type": "text/plain"} | headers, body)
        got, line = check(project, site)
        assert got == 1 and "UNREADABLE" in line, (headers, line)


def test_a_page_built_to_be_slow_is_read_in_time(project, site):
    # Python's own parser takes minutes for tags that never end, unless they are cut.
    for tail in ("<a ", "<a b='", "<!--", "<b x=\">"):
        site.html("/", "<p>418 tests</p>" + tail * 40_000)
        assert check(project, site)[0] == 0, tail
    site.html("/", "<div>" * 200_000 + "<p hidden>x" + "<svg><g/>" * 20_000 + "</p>")
    line = check(project, site)[1]
    assert "NOT FOUND" in line or "UNREADABLE" in line


def test_slow_redirects_share_one_timeout(project, site):
    def hop(number):
        def answer():
            time.sleep(0.6)
            return 302, {"Location": f"/{number + 1}"}, b""
        return answer

    site.pages = {"/" + (str(number) if number else ""): hop(number) for number in range(6)}
    site.pages["/6"] = (200, {"Content-Type": "text/plain"}, b"418 tests")
    started = time.monotonic()
    status, line = check(project, site)
    assert status == 1 and "no full answer within 1 seconds" in line
    assert time.monotonic() - started < 2


def test_the_body_of_a_redirect_is_not_read(project, site):
    sent = []

    def endless():
        for _ in range(3000):
            sent.append(1)
            yield bytes(100_000)

    site.pages["/"] = lambda: (302, {"Location": "/new"}, endless())
    site.pages["/new"] = (200, {"Content-Type": "text/plain"}, b"418 tests")
    assert check(project, site)[0] == 0
    assert len(sent) < 300


def test_the_token_is_not_sent_unencrypted(project, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("GITHUB_API_URL", "http://api.invalid")
    status, out = project.check_places("echo 418", "github_readme = 'octo'\nfind = '{value} tests'")
    assert status == 1 and "the token was not sent" in out
