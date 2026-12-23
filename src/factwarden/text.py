"""The text of a place as its reader sees it, and where each part came from.

Everything that is not text is dealt with before any searching: Markdown and HTML
are taken apart by their own rules, and what is searched holds no markup. Any
other text is searched as it stands.
"""
import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass
from itertools import groupby

# Characters that take no room on screen.
INVISIBLE = re.compile("[\u200b-\u200f\u2060-\u2064\ufeff]|\u00ad(?![^\\S\n]*[\r\n\f])")
# A soft hyphen at the end of a line shows, and other hyphens look like this one.
HYPHENS = re.compile("[\u00ad\u2010\u2011]")
# A script or data file may spell a character as an escape.
ESCAPE = re.compile(r"\\(?:u\{([0-9a-fA-F]{1,6})\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))")
# A sign that opens a line of a comment or a quotation. A "*" does so only inside
# "/* */"; anywhere else it is a bullet.
LINE_SIGN = re.compile(r"^[^\S\n]*+(#+|//+!?|--+|;+|%+|>(?:[^\S\n]?>)*+|/?\*+)(?=\s|\Z)", re.MULTILINE)
# White space to every pattern, and on no keyboard.
FILLER = "\x1f"
MARKS_IN_A_ROW = 30
# Accents are neither word characters nor space.
MAYBE_ACCENTS = re.compile(rf"[^\w\s\x00-\x7f]{{{MARKS_IN_A_ROW + 1},}}")


@dataclass(frozen=True)
class Text:
    """What to search. unit says how a place in it is named: by line in a file or
    a fetched text, by page in a PDF. origins pairs offsets with source lines.

    flow is the content with the comment or quote signs that only carry on the
    line before turned into space, so that a sentence runs across them."""
    content: str
    unit: str | None = None
    origins: tuple[tuple[int, int], ...] = ()
    markdown: bool = False

    def __post_init__(self):
        if not self.origins:
            ends = re.finditer("\f" if self.unit == "page" else "\n", self.content)
            object.__setattr__(self, "origins", ((0, 1), *((end.end(), number) for number, end in enumerate(ends, 2))))
        object.__setattr__(self, "_offsets", [offset for offset, _ in self.origins])
        object.__setattr__(self, "flow", _joined(self.content))

    def position(self, offset):
        if self.unit is None:
            return ""
        number = self.origins[bisect_right(self._offsets, offset) - 1][1]
        return {"line": f":{number}", "fetched line": f" line {number}", "page": f" page {number}"}[self.unit]


def clean(text):
    """The text with each character in one form only, so that what looks the same
    is the same."""
    if text.isascii():
        return text
    text = MAYBE_ACCENTS.sub(_fewer_accents, text)
    return unicodedata.normalize("NFC", HYPHENS.sub("-", INVISIBLE.sub("", text)))


def _fewer_accents(found):
    # Putting a long run of accents in order takes time by its length squared.
    return "".join(char for is_accent, run in groupby(found.group(), lambda char: unicodedata.combining(char) > 0)
                   for char in (list(run)[:MARKS_IN_A_ROW] if is_accent else run))


def _joined(content):
    """The content with repeated line signs replaced, at the same length."""
    parts, end, previous, in_comment = [], 0, None, False
    for sign in LINE_SIGN.finditer(content):
        follows = previous is not None and content.find("\n", previous.end()) + 1 == sign.start()
        starred = sign[1].startswith("*")
        in_comment = follows and in_comment if starred else sign[1].startswith("/*")
        if in_comment if starred else follows and sign[1] == previous[1]:
            parts += [content[end:sign.start(1)], re.sub(r"\S", FILLER, sign[1])]
            end = sign.end(1)
        previous = sign
    return "".join(parts) + content[end:]


def spelled(text):
    """The text with escapes such as "\\u00e9" written as the characters they stand for."""
    def spell(found):
        code = int(next(filter(None, found.groups())), 16)
        return chr(code) if 0x20 <= code < 0xD800 else found.group()
    return clean(ESCAPE.sub(spell, text))


def verbatim(text, unit=None):
    """Text without markup, or markup that is to be searched as it is written."""
    return Text(spelled(text), unit)
