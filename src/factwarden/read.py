"""Get the text of a place: a file, a PDF, a live page or GitHub profile text.

Whatever is fetched is only ever searched. It is never executed.
"""
import io
import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from pypdf import PdfReader

from factwarden.markdown import MARKDOWN_NAME, markdown_text
from factwarden.page import PageError, decode, unpack, visible_text
from factwarden.text import Text, clean, verbatim

MAX_BYTES = 30_000_000
PAGE_BREAK = "\f"
HTML = re.compile(r"\.x?html?$", re.IGNORECASE)
# Typeset PDFs draw letter pairs such as "fi" as one character.
LIGATURE = re.compile("[\ufb00-\ufb06]")


class ReadError(Exception):
    pass


class Reader:
    """Reads places, keeping each file, PDF and page for the length of one run."""

    def __init__(self, root, fetch_timeout):
        self.root = root
        self.fetch_timeout = fetch_timeout
        self._kept = {}

    def read(self, place):
        key = (place.kind, place.target, place.raw)
        if key not in self._kept:
            try:
                self._kept[key] = getattr(self, f"_{place.kind}")(place)
            except ReadError as error:
                self._kept[key] = error
        kept = self._kept[key]
        if isinstance(kept, ReadError):
            raise kept
        return kept

    def _file(self, place):
        is_html = bool(HTML.search(place.target))
        source = decode(self._bytes(place.target), is_html=is_html)
        if place.raw or not is_html and not MARKDOWN_NAME.search(place.target):
            return verbatim(source, "line")
        return (visible_text if is_html else markdown_text)(source, "line")

    def _pdf(self, place):
        return pdf_text(self._bytes(place.target))

    def _url(self, place):
        def convert(body, content_type, charset):
            if body.startswith(b"%PDF-"):
                return pdf_text(body)
            is_html = "html" in content_type
            text = decode(body, charset, is_html)
            if is_html and not place.raw:
                return visible_text(text)
            is_markdown = not is_html and ("markdown" in content_type or MARKDOWN_NAME.search(place.target))
            return (markdown_text if is_markdown and not place.raw else verbatim)(text, "fetched line")
        return self._fetch(place.target, convert)

    def _github_readme(self, place):
        repo = place.target if "/" in place.target else f"{place.target}/{place.target}"
        read = verbatim if place.raw else markdown_text
        return self._github(f"/repos/{repo}/readme", "application/vnd.github.raw+json",
                            lambda body, *_: read(body.decode("utf-8", errors="replace"), "fetched line"))

    def _github_bio(self, place):
        body = self._github(f"/users/{place.target}", "application/vnd.github+json", lambda body, *_: body)
        try:
            return verbatim(json.loads(body)["bio"] or "")
        except (ValueError, LookupError, TypeError):
            raise ReadError("GitHub answered with something other than a user") from None

    def _bytes(self, target):
        try:
            return (self.root / target).read_bytes()
        except FileNotFoundError:
            raise ReadError("the file does not exist") from None
        except OSError as error:
            raise ReadError(f"cannot read the file: {error.strerror}") from None

    def _github(self, path, accept, convert):
        base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        address = urlsplit(base)
        if token and address.scheme != "https" and address.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ReadError("GITHUB_API_URL is not an https address, so the token was not sent")
        return self._fetch(base + path, convert, accept, token)

    def _fetch(self, url, convert, accept="*/*", token=None):
        """What convert makes of the body, content type and charset of the answer."""
        request = urllib.request.Request(url, headers={
            "Accept": accept, "User-Agent": "factwarden", "Cache-Control": "no-cache",
        })
        if token:
            # Kept out of any redirect, which may lead to another host.
            request.add_unredirected_header("Authorization", f"Bearer {token}")
        late = ReadError(f"no full answer within {self.fetch_timeout:g} seconds")
        result = []
        # The socket timeout restarts with every piece of the answer and every
        # redirect, and some pages are slow to take apart, so all of it runs
        # beside a clock of its own.
        fetching = threading.Thread(target=lambda: result.append(self._exchange(request, late, convert)),
                                    daemon=True)
        fetching.start()
        fetching.join(self.fetch_timeout)
        if not result:
            raise late
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    def _exchange(self, request, late, convert):
        """The converted answer, or the error."""
        deadline = time.monotonic() + self.fetch_timeout
        body = bytearray()
        try:
            with _opener().open(request, timeout=self.fetch_timeout) as response:
                if response.status != 200:
                    return ReadError(f"the server answered {response.status}")
                while chunk := response.read1(65536):
                    body += chunk
                    if len(body) > MAX_BYTES:
                        return ReadError(f"larger than {MAX_BYTES:,} bytes")
                    if time.monotonic() > deadline:
                        return late
                headers = response.headers
                # Reading in pieces does not notice a connection lost half way.
                if response.length:
                    return ReadError(f"the answer is cut short, with {response.length:,} bytes missing")
                body = unpack(bytes(body), headers.get("Content-Encoding", ""), MAX_BYTES)
                content_type, charset = headers.get_content_type(), headers.get_content_charset()
            return convert(body, content_type, charset)
        except urllib.error.HTTPError as error:
            return ReadError(f"the server answered {error.code}")
        except TimeoutError:
            return late
        except urllib.error.URLError as error:
            return late if isinstance(error.reason, TimeoutError) else ReadError(f"cannot fetch: {error.reason}")
        except ReadError as error:
            return error
        except PageError as error:
            return ReadError(str(error))
        except Exception as error:
            return ReadError(f"cannot read the answer: {type(error).__name__}: {error}")


class _Redirect(urllib.request.HTTPRedirectHandler):
    """Follows a redirect without its body, which Python would read to the end, however long."""

    def redirect_request(self, request, answer, *details):
        answer.close()
        return super().redirect_request(request, answer, *details)


def _opener():
    """An opener that speaks http and https only, on redirects too."""
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.ProxyHandler, urllib.request.UnknownHandler,
        urllib.request.HTTPHandler, urllib.request.HTTPSHandler,
        urllib.request.HTTPDefaultErrorHandler, _Redirect,
        urllib.request.HTTPErrorProcessor,
    ):
        opener.add_handler(handler())
    return opener


def pdf_text(data):
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    # A damaged file can fail anywhere inside the parser, with many error types.
    try:
        pages = [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]
    except Exception as error:
        raise ReadError(f"cannot read the PDF: {error}") from None
    if not "".join(pages).strip():
        raise ReadError("the PDF holds no text; a scanned page cannot be checked")
    return Text(clean(LIGATURE.sub(lambda found: unicodedata.normalize("NFKC", found.group()),
                                   PAGE_BREAK.join(pages))), "page")
