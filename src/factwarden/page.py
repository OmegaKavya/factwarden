"""Turn the bytes of a page into the text a visitor sees."""
import codecs
import re
import zlib
from collections import Counter, defaultdict
from html.parser import HTMLParser

from factwarden.text import Text, clean

BYTE_ORDER_MARKS = (
    (codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"),
)
# Python also has codecs, such as idna, that no page can be written in.
CHARSETS = re.compile(r"utf-(8|16|32)(-[lb]e)?|cp\d+|iso8859-\d+|koi8-\w|gb\w+|big5\w*|euc_\w+|shift_jis\w*|"
                      r"iso2022_\w+|mac-\w+|tis-620|johab")
META = re.compile(rb"<meta[^>]{1,500}?charset\s*=\s*[\"']?\s*([\w.:-]+)", re.IGNORECASE)


class PageError(Exception):
    pass


def unpack(body, encoding, limit):
    """Undo gzip or deflate, stopping as soon as the result passes limit."""
    for name in reversed([part.strip().lower() for part in encoding.split(",") if part.strip()]):
        if name == "identity":
            continue
        if name in ("gzip", "x-gzip"):
            body = _inflate(body, 31, limit)
        elif name == "deflate":
            # Named after zlib's format, but some servers send bare deflate.
            zlib_header = len(body) > 1 and body[0] & 15 == 8 and (body[0] << 8 | body[1]) % 31 == 0
            body = _inflate(body, 15 if zlib_header else -15, limit)
        else:
            raise PageError(f"the server used {name!r} compression, which is not supported")
    return body


def _inflate(body, window, limit):
    unpacked = b""
    try:
        while True:
            stream = zlib.decompressobj(window)
            unpacked += stream.decompress(body, limit - len(unpacked) + 1)
            if len(unpacked) > limit:
                raise PageError(f"larger than {limit:,} bytes once unpacked")
            if not stream.eof:
                raise PageError("the compressed answer is cut short")
            body = stream.unused_data
            if not body:
                return unpacked
    except zlib.error as error:
        raise PageError(f"cannot unpack the answer: {error}") from None


def decode(body, charset=None, is_html=False):
    """Decode as a browser would: a byte order mark decides, then the server,
    then the page itself. Unknown names are passed over."""
    for mark, name in BYTE_ORDER_MARKS:
        if body.startswith(mark):
            return body[len(mark):].decode(name, errors="replace")
    found = META.search(body[:4096]) if is_html else None
    in_page = found.group(1).decode("ascii", "ignore") if found else None
    if in_page and in_page.lower().startswith(("utf-16", "utf-32")):
        # The label was readable as ASCII, so it cannot be true.
        in_page = None
    for name in (charset, in_page):
        try:
            known = codecs.lookup(name).name if name else ""
        except (LookupError, ValueError):
            continue
        if known in ("ascii", "iso8859-1"):
            known = "cp1252"
        if CHARSETS.fullmatch(known):
            return body.decode(known, errors="replace")
    return body.decode("utf-8", errors="replace")


HIDDEN = {"script", "style", "template", "noscript", "noframes", "noembed", "iframe", "canvas", "audio",
          "video", "datalist"}
STRUCK = {"del", "s", "strike"}
STRUCK_TAG = re.compile(r"\n|<(/?)(del|strike|s)(?=[\s/>])", re.IGNORECASE)
BLOCK = set("""
    address article aside blockquote body button caption center dd details dialog dir div dl dt fieldset
    figcaption figure footer form frameset h1 h2 h3 h4 h5 h6 head header hgroup hr html img input legend li
    main menu nav object ol optgroup option p pre search section select summary svg table tbody td text
    textarea tfoot th thead title tr ul
""".split()) | HIDDEN
# Tells the source line of what follows, in HTML made from Markdown.
LINE_TAG = "source-line"
VOID = set("area base br col embed hr img input link meta param source track wbr".split()) | {LINE_TAG}
CELLS = {"td", "th"}
TABLE_PARTS = {"caption", "col", "colgroup", "thead", "tbody", "tfoot"}
# Tags that nothing outside them can close.
WALLS = {"caption", "object", "table", "td", "template", "th"}
TABLE_WALLS = {"table", "template"}
# Tags that may be left open: which later tags end them, and which open tags
# around the later one keep it from reaching them.
CLOSED_BY = {
    "p": (BLOCK - HIDDEN - {"button", "img", "input", "object", "option", "select", "svg", "text", "textarea"},
          WALLS | {"button"}),
    "li": ({"li"}, {"ol", "ul", "menu", "template"}),
    "dt": ({"dt", "dd"}, {"dl", "template"}),
    "dd": ({"dt", "dd"}, {"dl", "template"}),
    "option": ({"option", "optgroup"}, {"select", "template"}),
    "optgroup": ({"optgroup"}, {"select", "template"}),
    **{name: ({"tr"} | CELLS | TABLE_PARTS, TABLE_WALLS) for name in ("td", "th", "caption", "colgroup")},
    "tr": ({"tr"} | TABLE_PARTS, TABLE_WALLS),
    **{name: (TABLE_PARTS, TABLE_WALLS) for name in ("thead", "tbody", "tfoot")},
    **{name: ({name}, WALLS) for name in ("a", "button")},
}
# Ending one of these leaves the blocks opened inside it open.
FORMATTING = set("a b big code em font i nobr s small strike strong tt u".split())
HIDING_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.IGNORECASE)
# Stands where struck text was, so that nothing joins across it.
GONE = "\ufffc"


def _closed_strikes(source):
    """The line and column of each tag that strikes text out and is closed later.
    One that somebody forgot to close would take the rest of the page with it."""
    closed, still_open, line, line_start = set(), defaultdict(list), 1, 0
    for tag in STRUCK_TAG.finditer(source):
        if tag[2] is None:
            line, line_start = line + 1, tag.end()
        elif not tag[1]:
            still_open[tag[2].lower()].append((line, tag.start() - line_start))
        elif still_open[tag[2].lower()]:
            closed.add(still_open[tag[2].lower()].pop())
    return closed


class _VisibleText(HTMLParser):
    def __init__(self, markdown, strikes):
        super().__init__(convert_charrefs=True)
        self.markdown, self.strikes = markdown, strikes
        self.parts, self.length, self.origins = [], 0, [(0, 1)]
        self.lines_before = 0
        self.asides = []
        self.open, self.names, self.hiding = [], Counter(), 0
        self.last, self.raised, self.from_source = "", False, False

    def _add(self, text):
        self.parts.append(text)
        self.length += len(text)
        self.last = text.rstrip()[-1:] or self.last

    def _next_line(self, from_source):
        """End the line once, where the source ends it beside a <br> as well."""
        if not self.parts or self.parts[-1][-1:] != "\n" or not (from_source or self.from_source):
            self._add("\n")
        self.from_source = from_source

    def _space(self):
        if self.parts and not self.parts[-1][-1:].isspace():
            self._add(" ")

    def _in_cell(self):
        return self.names["td"] + self.names["th"] > 0

    def _line(self):
        return self.getpos()[0] + self.lines_before

    def handle_starttag(self, tag, attrs):
        if tag == LINE_TAG:
            self.lines_before = int(dict(attrs)["n"]) - self.getpos()[0]
            return
        for name, (enders, walls) in CLOSED_BY.items():
            if tag in enders and self.names[name]:
                self._end(name, walls)
        attrs = dict(attrs)
        hides = tag in STRUCK and self.getpos() in self.strikes
        if not self.markdown:
            # Where Markdown is shown, nothing else hides: such tags and attributes are taken out.
            hides = (hides or tag in HIDDEN or "hidden" in attrs or HIDING_STYLE.search(attrs.get("style") or "")
                     or (tag == "dialog" and "open" not in attrs))
        self._separate(tag)
        if not self.hiding:
            if tag in CELLS:
                self._add(" " if self.last == "|" else "| ")
            if tag in STRUCK and hides:
                self._add(GONE)
            if self.markdown and not hides:
                self.asides += [(self._line(), attrs[name]) for name in ("href", "src", "srcset", "alt", "title")
                                if attrs.get(name)]
        if tag not in VOID:
            self.open.append((tag, bool(hides)))
            self.names[tag] += 1
            self.hiding += bool(hides)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        # HTML ignores the slash; only drawings honour it.
        if tag not in VOID and (self.names["svg"] or self.names["math"]):
            self._close(len(self.open) - 1)

    def handle_endtag(self, tag):
        if self.names[tag]:
            self._end(tag, WALLS if tag in FORMATTING else () if tag == "template" else BLOCK if tag not in BLOCK
                      else TABLE_WALLS if tag in {"table", "tr"} | CELLS | TABLE_PARTS else WALLS)
        self._separate(tag)

    def _end(self, tag, walls):
        """Close the innermost tag of that name, unless a wall stands before it."""
        for depth in range(len(self.open) - 1, -1, -1):
            name = self.open[depth][0]
            if name == tag:
                if tag in FORMATTING and any(inner in BLOCK for inner, _ in self.open[depth + 1:]):
                    self._forget(self.open.pop(depth))
                else:
                    self._close(depth)
                return
            if name in walls:
                return

    def _close(self, depth):
        """Close the tag at depth, and those opened inside it."""
        while len(self.open) > depth:
            if self.open[-1][0] in CELLS and not self.hiding:
                self._space()
                self._add("|")
            self._forget(self.open.pop())

    def _forget(self, entry):
        self.names[entry[0]] -= 1
        self.hiding -= entry[1]

    def handle_data(self, data):
        if self.hiding:
            return
        line = self._line()
        self.origins.append((self.length, line))
        kept = self.names["pre"] or self.names["textarea"]
        data = clean(data)
        if self.names["table"] and data.isspace() and not (kept or self._in_cell() or self.names["caption"]):
            return
        if self.raised and data.strip():
            # A digit raised or lowered after another is no part of its number.
            if self.last.isdigit() and data.lstrip()[0].isdigit():
                self._add("^")
            self.raised = False
        end = 0
        for space in re.finditer(r"\n" if kept else r"(?<![ \t\r\f])[ \t\r\f]*\n[ \t\n\r\f]*", data):
            if data[end:space.start()]:
                self._add(data[end:space.start()] if kept else re.sub(r"[ \t\r\f]+", " ", data[end:space.start()]))
            if kept:
                self._add("\n")
            elif self._in_cell():
                self._space()
            else:
                self._next_line(True)
            line += space.group().count("\n")
            self.origins.append((self.length, line))
            end = space.end()
        if data[end:]:
            self._add(data[end:] if kept else re.sub(r"[ \t\r\f]+", " ", data[end:]))

    def _separate(self, tag):
        if self.hiding:
            return
        if tag not in CELLS and self._in_cell():
            # The cells of a row are one line, whatever stands in them.
            if tag == "br" or tag in BLOCK:
                self._space()
        elif tag == "br":
            self._next_line(False)
        elif tag in BLOCK:
            if tag not in CELLS:
                self._add("\n\n")
                self.last = ""
        elif tag in ("sup", "sub"):
            self.raised = True

    def finish(self, unit):
        self.close()
        self._close(0)
        for line, aside in self.asides:
            self._add("\n\n")
            self.origins.append((self.length, line))
            self._add(clean(aside))
        # Where struck text stood apart from other words, nothing is left of it.
        text = re.sub(rf"(?<!\S){GONE}+(?!\S)", lambda gone: " " * len(gone.group()), "".join(self.parts))
        return Text(text, unit, tuple(self.origins), self.markdown)


def visible_text(source, unit=None, markdown=False):
    """The words of a page. Inline tags join what they divide, as on screen;
    blocks are set apart by an empty line, and the cells of a row by '|'."""
    # A browser drops a tag that is still open at the end. Python's parser would
    # look for its end again from every later "<".
    whole = source.rfind(">") + 1
    rest = re.split(r"<(?=[A-Za-z/!?])", source[whole:], maxsplit=1)[0]
    source = (source[:whole] + rest).replace(GONE, "")
    parser = _VisibleText(markdown, _closed_strikes(source))
    parser.feed(source)
    return parser.finish(unit)
