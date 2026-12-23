import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from factwarden.cli import main

EXAMPLE = Path(__file__).parent.parent / "examples" / "birdlist"
_spec = importlib.util.spec_from_file_location("build_guide", EXAMPLE / "build_guide.py")
build_guide = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_guide)


class Project:
    def __init__(self, root, capsys):
        self.root = root
        self._capsys = capsys

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def pdf(self, name, text):
        source = self.write(name.replace(".pdf", ".txt"), text)
        build_guide.build(source, self.root / name)
        return self.root / name

    def check(self, *arguments):
        """Run the tool. Return its exit status and everything it printed."""
        status = main([str(self.root / "facts.toml"), *arguments])
        printed = self._capsys.readouterr()
        return status, printed.out + printed.err

    def check_places(self, run, *places, more=""):
        blocks = "".join(f"\n[[fact.place]]\n{place}\n" for place in places)
        self.write("facts.toml", f"[settings]\nfetch_timeout = 1\ncommand_timeout = 5\n"
                                 f"[[fact]]\nid = 'tests'\nrun = '''{run}'''\n{more}\n{blocks}")
        return self.check()


@pytest.fixture
def project(tmp_path, capsys):
    return Project(tmp_path.resolve(), capsys)


class Site:
    """A local web server. pages maps a path to (status, headers, body), or to a
    function that returns them."""

    def __init__(self):
        self.pages = {}
        self.seen = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                site.seen.append((self.path, dict(self.headers)))
                page = site.pages.get(self.path, (404, {}, b""))
                status, headers, body = page() if callable(page) else page
                try:
                    self.send_response(status)
                    for name, value in headers.items():
                        self.send_header(name, value)
                    self.end_headers()
                    for piece in [body] if isinstance(body, bytes) else body:
                        self.wfile.write(piece)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *arguments):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def html(self, path, body):
        self.pages[path] = (200, {"Content-Type": "text/html; charset=utf-8"}, body.encode())


@pytest.fixture
def site(monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    site = Site()
    yield site
    site.server.shutdown()
    site.server.server_close()
