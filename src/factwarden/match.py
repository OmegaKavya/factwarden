"""Find what a text claims about a fact, and refuse to guess.

A value is only trusted when nothing next to it could change what it means. In
"1 418 tests", "Tests: 418k" or "Release 1.4.2-rc1" the obvious value is not the
claimed one, so such text is reported as unclear instead of being compared.

The words the config writes around the value count as understood: "{value}%" is
clear about its percent sign, while "Tests: {value}" followed by one is not.
"""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from factwarden.markdown import as_read
from factwarden.signs import (
    ARROW, CURRENCY, FULL_WIDTH, FULL_WIDTH_CLOSING, FULL_WIDTH_OPENING, KEYCAP, MATH, ORNAMENT, UNSPACED,
)
from factwarden.text import FILLER, spelled

# The patterns below run on text that anybody may have written. Each is built so
# that there is only one way to match a given stretch, with possessive or bounded
# repeats, or a hostile page could keep the search busy for ever.

# White space within a paragraph.
SPACE = r"[^\S\n]"
GAP = rf"(?:{SPACE}++(?:\n{SPACE}*+)?|\n{SPACE}*+)"
WIDE_SPACE = r"[^\S \t\n\r\f\v\x1c-\x1f]"
PAGE_BREAK = r"\s{0,20}(?:\d{1,4}\s{0,20})?\f\s{0,20}"
ORNAMENTS = rf"[{ORNAMENT}]{{1,4}}"
# Letters and digits may be told apart from the known words by a "_", or by the
# "\n" of a script.
WORD_START = rf"(?:(?<![^\W_])|(?<=\\[nrt])|(?<=[{UNSPACED}]))"
WORD_END = rf"(?:(?![^\W_])|(?=[{UNSPACED}]))"

# What may touch a value without changing it, unless a digit or letter follows.
FULL_WIDTH_AFTER = f"[{FULL_WIDTH}{FULL_WIDTH_CLOSING}]"
LOOSE_AFTER = (rf"(?:[,;!?)\]}}\"\u201d\u00bb\u2014]|{FULL_WIDTH_AFTER})(?!\d)|(?!{KEYCAP})[{ORNAMENT}]++(?!\d)|"
               rf"\||[.:](?![\w.])|['`\u2019](?:s\b|(?!\w))|[{CURRENCY}](?!\w)|\\[nrt\"]")
LOOSE_BEFORE = rf"{CURRENCY}(\[{{|\"'`\u201c\u2018\u201e\u00ab\u2014,:={FULL_WIDTH}{FULL_WIDTH_OPENING}{ORNAMENT}"
TOUCHING_AFTER = rf"(?!{LOOSE_AFTER})\S\d?"
TOUCHING_BEFORE = (rf"(?:\d?(?!(?<!\w)#|(?<!~)[~\u2248])[^\s\w{LOOSE_BEFORE}]|\d(?:[^\s\w|]|[{ORNAMENT}]{{1,8}})|"
                   rf"[-+~<>\u00b1{MATH}][{CURRENCY}]|[^\W\d]['`\u2019]|[<>!~+-]=|\\,|(?<!\\)[nrt]|[^\Wnrt])\Z")
SCALE = (r"(?:hundred|thousand|million\w*|millones|milliard\w*|billion|trillion|lakh|lac|crore|dozen|"
         r"tausend|mille|mil|mio|mrd|bn|mn|tn|[kmbgt]|[kmgtp]i?b|(?:kilo|mega|giga|tera)\w*|"
         r"percent|per\s?cent|pct)s?\b|"
         r"[%\u066a\u0609\u060a\u2030\u2031\ufe6a\uff05\u00b0+^\u00b2\u00b3\u00b9\u00bc-\u00be\u2150-\u215e"
         r"\u5343\u4e07\u842c\u5104\u4ebf]")
# What may stand before a number that ends a range, or that is a limit.
MARK = rf"(?:(?-i:[A-Z]{{3}}){GAP}|[a-z]{{0,3}})(?:[-+\u2212~\u2248<>\u2264\u2265\"'`\u201c\u2018{CURRENCY}{ORNAMENT}]{{1,3}}{GAP}?)?"
# What may stand between a value and the sign that changes it.
BESIDE = rf"(?:{GAP}?(?:[+{CURRENCY}]|{ORNAMENTS})|[{UNSPACED}]{{1,4}})?"
# "418 - 500" is a range, and "418 x 10" is not 418. A dash that starts a line is
# a bullet, and an em dash, also when typed as "--", sets off a remark.
SIGN = (rf"(?:(?<!-)-(?![->])|\+/-|\*\*?|\.{{2,3}}|[+/^~\u00b1\u00d7\u00f7\u2012\u2013\u2015\u2026\u2044\u2053\u2212{MATH}"
        r"\u2715\u2716\u2795-\u2797\u301c\uff0b\uff0d\uff0f\uff5e]\ufe0f?)")
# In a script without spaces the word for "to" cannot be told from any other.
TO = (rf"(?:{SPACE}*+{SIGN}{GAP}?|{GAP}(?:to|through|thru|until|till|x){GAP}|{GAP}?[{UNSPACED}]{{1,4}}{GAP}?){MARK}")
# "418 -> 500" says that 500 took the place of 418.
ANY_RANGE_AFTER = rf"{BESIDE}(?:{TO}|{SPACE}*+{ARROW}{GAP}?{MARK})\d"
ANY_RANGE_BEFORE = rf"\d(?:[%km+]|{BESIDE}){TO}\Z"
# The date after "1.4.2 - " is no end of a range.
DATE = r"\d{4}-\d\d-\d\d(?![\w-])"
DASH = rf"{SPACE}*+[-\u2013]{GAP}?"
RANGE_AFTER = rf"(?!{DASH}{DATE}){ANY_RANGE_AFTER}"
RANGE_BEFORE = rf"(?!(?<=\d{{4}}-\d\d-\d)\d{DASH}\Z){ANY_RANGE_BEFORE}"

NUMBER_AFTER = [re.compile(pattern, re.IGNORECASE) for pattern in (
    TOUCHING_AFTER, RANGE_AFTER, rf"{BESIDE}{GAP}?[(\[]?(?:{SCALE})")]
NUMBER_BEFORE = [re.compile(pattern, re.IGNORECASE) for pattern in (
    TOUCHING_BEFORE, RANGE_BEFORE,
    # A spaced ">" is more often a quotation or a path of menus than a limit.
    rf"(?:(?!\u2248)[<\u00b1\u00d7\u00f7{MATH}]|[<>]=){SPACE}+{MARK}\Z",
    rf"\b(?:over|under|above|below|nearly|almost|up{GAP}to|(?:more|less|fewer){GAP}than){GAP}{MARK}\Z",
    rf"\bbetween{GAP}{MARK}\d[\w,.%]*{GAP}and{GAP}{MARK}\Z")]
# "1 418": three digits after a space may be the rest of a larger number. A
# typeset "1,418" can come out of a PDF as "1, 418".
GROUP_AFTER = re.compile(rf"{GAP}\d{{3}}(?!\d)")
GROUP_BEFORE = re.compile(rf"(?<!\d)(?<!\d\.)\d{{1,3}}\\?{GAP}\Z")
PDF_GROUP_AFTER = re.compile(rf"\s?,{GAP}?\d{{3}}(?!\d)")
PDF_GROUP_BEFORE = re.compile(rf"(?<!\d)\d{{1,3}}\s?,{GAP}?\Z")
# Separators as a badge address, LaTeX and HTML spell them.
SPELLED_JOINERS = {"%2c": ",", "{,}": ",", "\\,": " ", "&nbsp;": " ", "&thinsp;": " ", "&#160;": " ", "&#8239;": " "}
SPELLED_JOINER = re.compile("|".join(map(re.escape, SPELLED_JOINERS)), re.IGNORECASE)

# Text goes on after a sign more often than a number does: "MIT,Apache".
# "3.11+" still names 3.11, but "C++" is not C.
TEXT_AFTER = [re.compile(
    r"(?!(?<=\d)\+(?![\w+])|['\u2019]s\b|[\"\u201d\u00bb'`\u2019|](?!\w)|\u2014|[,;:.!?)\]}\"'`\u201d\u2019\u00bb]+(?!\S)|\\[nrt\"]|"
    rf"{FULL_WIDTH_AFTER}|(?!{KEYCAP})[{ORNAMENT}]++(?!\w))\S\d?")]
TEXT_BEFORE = [re.compile(rf"{TOUCHING_BEFORE}|(?:[#{CURRENCY}]|\w[{ORNAMENT}]{{1,8}})\Z")]
# A name may go on with the next word, unless that starts a "key: value" line.
NEXT_WORD = re.compile(rf"(?:{SPACE}+|{SPACE}*\n{SPACE}*(?![\w.-]+\s*[:=]))\w+")
NEXT_NUMBER, NEXT_RELEASE = (re.compile(
    rf"{BESIDE}{GAP}(?:[(\[]?(?:alpha|beta|rc|pre|dev|snapshot|nightly|canary|preview|draft)\w*|{number})|{after}",
    re.IGNORECASE) for number, after in ((r"\d+", ANY_RANGE_AFTER), (rf"(?!{DATE})\d+", RANGE_AFTER)))
WORD_EARLIER = re.compile(rf"\w{GAP}\Z")
NUMBER_EARLIER, RELEASE_EARLIER = (re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"\d{GAP}\Z|{ANY_RANGE_BEFORE}", rf"(?<!\d{{4}}-\d\d-\d)\d{GAP}\Z|{RANGE_BEFORE}"))
RELEASE = re.compile(r"v?\d{1,4}(?:\.\d{1,3})+")
CONTEXT = 200
LINE_SIGNS = set("#/!>;%*-")

PARAGRAPH = re.compile(r"\n\s*\n")
SENTENCE_END = re.compile(r"[.!?;]\s+(?=[A-Z])|[。！？；]")
UNSPACED_RUN = re.compile(f"[{UNSPACED}]+")
DIGIT = re.compile(r"\d")
VERSION = re.compile(r"\d[.,:/_-]\d")
ATTACHED = re.compile(rf"{SCALE}|e|to|x|odd|ish", re.IGNORECASE)
QUALIFIER = re.compile(rf"[{UNSPACED}]+|" r"about|around|over|under|above|below|nearly|almost|some|only|just|now|"
                       r"currently|roughly|approx\w*|circa|ca|exactly|at|least|most|up|to|more|less|fewer|than|all|between|from|"
                       r"and|or|[^\w\s]+|" + SCALE, re.IGNORECASE)
PLACEHOLDER = re.compile(r"tb[acd]|todo|n/a|xx+", re.IGNORECASE)
NOT_YET = re.compile(r"next|latest|unreleased|unknown|none", re.IGNORECASE)

GROUPED = re.compile(
    r"[1-9]\d{0,2}(?:([,_'\u2019 ])\d{3})(?:\1\d{3})*(?:\.\d+)?"
    r"|[1-9]\d?(?:,\d{2})+,\d{3}(?:\.\d+)?"
)
# "1.418" is a fraction to some readers and a thousand to others.
EITHER_WAY = re.compile(r"[1-9]\d{0,2}\.\d{3}")
PLAIN = re.compile(r"(?:0|[1-9]\d*)(?:\.\d+)?|\.\d+")


@dataclass(frozen=True)
class Claim:
    start: int
    shown: str
    value: str
    unclear: str | None = None
    # Reads as ordinary words, not as another value of the fact.
    unlike: bool = False


def number(text):
    """The one number written in text, or None if it can be read two ways."""
    text = "".join(str(unicodedata.digit(char)) if char.isdecimal() else char for char in text)
    text = SPELLED_JOINER.sub(lambda found: SPELLED_JOINERS[found.group().lower()], text)
    text = re.sub(r"\s+", " ", text.strip()).replace("\u2212", "-")
    sign, digits = (text[0], text[1:]) if text[:1] in ("-", "+") else ("", text)
    if EITHER_WAY.fullmatch(digits) or not (PLAIN.fullmatch(digits) or GROUPED.fullmatch(digits)):
        return None
    return Decimal(sign + re.sub(r"[,_'\u2019 ]", "", digits))


def _merged(forms):
    """The claims of all forms of a find. Two that start together are one."""
    claims = {}
    for claim in (claim for form in forms for claim in form):
        if claim.start not in claims or claims[claim.start].unclear or claims[claim.start].unlike:
            claims[claim.start] = claim
    return list(claims.values())


def _forms(place, text):
    """The known words before and after the value, as the config writes them and
    as this text would show them, which differs for a "__version__" in code."""
    if place.find is None:
        return [None]
    find = "{value}".join(place.find)
    shown = as_read(find) if text.markdown else spelled(find)
    return [tuple(form.split("{value}")) for form in dict.fromkeys((find, shown or find))]


def numbers(place, text):
    """Every claim of a number that place finds in text."""
    return _merged(_numbers(find, place.regex, text) for find in _forms(place, text))


def _numbers(find, regex, text):
    in_pdf = text.unit == "page"
    enclosed = bool(find and all(find))

    def claim(match):
        value = match.group(1) or ""
        before, after = NUMBER_BEFORE, NUMBER_AFTER
        # Only a group of at most three digits can have more groups after it,
        # and only one of exactly three can have more before it.
        if re.search(r"(?<!\d)\d{1,3}\Z", value):
            after = [*after, GROUP_AFTER, *([PDF_GROUP_AFTER] if in_pdf else [])]
        if re.match(r"[-+]?\d{3}(?!\d)", value):
            before = [*before, GROUP_BEFORE, *([PDF_GROUP_BEFORE] if in_pdf else [])]
        return _claim(match, text, value, before, after)

    def reads_as_value(words, label, between):
        """Whether these words hold a figure that is not written as one plain
        number, such as "over 418" or "418k". None if they have nothing to do with it."""
        if enclosed and SENTENCE_END.search(between):
            return None
        figure = next((word for word in words if not QUALIFIER.fullmatch(word)), words[0])
        if _is_figure(figure) or PLACEHOLDER.fullmatch(words[0]):
            return True
        if enclosed and len(words) <= 8 and any(map(DIGIT.search, words)):
            return True
        return False if label else None

    # Between two known words even "1 418" can only be one value. Bounded, since
    # what a longer run leaves over touches the value and makes it unclear.
    joiner = rf"(?:[.,'\u2019_{' ' + chr(10) if enclosed else ''}]|{WIDE_SPACE}|(?i:{SPELLED_JOINER.pattern}))"
    value = rf"(?:(?<![^\s(\[\"'=:|])[-+\u2212])?(?:(?<![\w.])\.)?\d(?:\d|{joiner}\d){{0,40}}"
    return _claims(find, regex, value, text, claim, reads_as_value)


def texts(place, text, wanted):
    """Every claim of a text value. The wanted value is looked for whole, so it
    may hold spaces or end in a sign; anything else in its place is stale."""
    return _merged(_texts(find, place.regex, text, wanted) for find in _forms(place, text))


def _texts(find, regex, text, wanted):
    earlier, later = (RELEASE_EARLIER, NEXT_RELEASE) if RELEASE.fullmatch(wanted) else (NUMBER_EARLIER, NEXT_NUMBER)
    before = [*TEXT_BEFORE, earlier if wanted[0].isdigit() else WORD_EARLIER]

    def claim(match):
        value = (match.group(1) or "").strip()
        after = [*TEXT_AFTER, later if value[-1:].isdigit() else NEXT_WORD]
        # A value found by its own letters may still be broken over two lines.
        return _claim(match, text, wanted if find else value, before, after)

    def reads_as_value(words, label, between):
        # A label such as "Release:" can only be followed by the value.
        if label or PLACEHOLDER.fullmatch(words[0]) or NOT_YET.fullmatch(words[0]):
            return True
        if DIGIT.search(wanted):
            shape = VERSION if VERSION.search(wanted) else DIGIT
            dated = words[0][0].isupper() and DIGIT.match("".join(words[1:2]))
            return bool(dated or DIGIT.search(words[0]) or any(map(shape.search, words[:4])))
        return not (wanted[0].isupper() and words[0][0].islower())

    return _claims(find, regex, literal(wanted), text, claim, reads_as_value)


def _starts_word(char):
    return char.isalnum() and not UNSPACED_RUN.match(char)


def _is_figure(word):
    """Whether word is a number with at most a scale or signs around it: "418k"
    and "400-418+" are, "3D", "64-bit" and "v8" are not."""
    runs = re.findall(r"\d+|[^\W\d_]+", word)
    return bool(runs) and runs[0].isdigit() and all(run.isnumeric() or ATTACHED.fullmatch(run) for run in runs)


def _claims(find, regex, value, text, claim, reads_as_value):
    """The claims wherever the known words stand. Each such place is judged by
    itself: it holds a value, or something else that reads_as_value knows."""
    if find is None:
        yield from map(claim, regex.finditer(text.content))
        return
    content = text.flow
    # A heading may write the known words with capitals, and they are not looked
    # for inside other words. The value has to match as it is.
    before, after = (f"(?i:{literal(words)})" if words else "" for words in find)
    before = WORD_START + before if _starts_word(find[0][:1]) else before
    after = after + WORD_END if _starts_word(find[1][-1:]) else after
    # An ornament may stand between the words and the value.
    ahead = f"(?:{ORNAMENTS}{GAP}?)?" if find[0] and not find[0][-1].isalnum() else ""
    behind = f"(?:{GAP}?{ORNAMENTS})?" if find[1][:1].isspace() else ""
    exact = re.compile(f"{before}{ahead}({value}){behind}{after}")
    if before:
        yield from _after_words(find, re.compile(before), re.compile(after), exact, text, claim, reads_as_value)
        return
    right = set()
    for match in exact.finditer(content):
        right.add(match.end())
        yield claim(match)
    start = 0
    for words in re.finditer(after, content) if after else ():
        if words.end() not in right:
            start = max(start, words.start() - 60)
            start = max(start, content.rfind("\n", start, words.start()) + 1)
            for end in SENTENCE_END.finditer(content, start, words.start() + 1):
                start = end.end()
            yield from _other(text, start, words.start(), start, words.end(), find, reads_as_value)
        start = words.end()


def _after_words(find, before, after, exact, text, claim, reads_as_value):
    """The claims after each place where the words before the value stand. What
    one of them says ends at the latest where the next one starts, or it would
    take in the right value after it."""
    content = text.flow
    starts = list(before.finditer(content))
    covered = 0
    for words, following in zip(starts, [*starts[1:], None]):
        if words.start() < covered:
            continue
        match = exact.match(content, words.start())
        if match:
            covered = match.end(1)
            yield claim(match)
            continue
        start = words.end()
        limit = following.start() if following else len(content)
        if after.pattern:
            ends = list(after.finditer(content, start + 1, start + CONTEXT))
            near = [end for end in ends if end.start() <= limit]
            if not near and ends and not exact.search(content, start, ends[0].end()):
                near = ends[:1]
            # "1.4.1." should not be cut at its first dot if a better end follows.
            whole = [end for end in near if not content[end.end():end.end() + 1].isalnum()]
            end = next(iter(whole or near), None)
            if end is None or PARAGRAPH.search(content, start, end.start()):
                continue
            value_end, shown_end = end.start(), end.end()
        else:
            value_end = shown_end = _line_end(content, start, min(limit, start + 60))
        for other in _other(text, start, value_end, words.start(), shown_end, find, reads_as_value):
            covered = start if other.unlike else value_end
            yield other


def _line_end(content, start, limit):
    end = SENTENCE_END.search(content, start, limit)
    limit = end.start() if end else limit
    newline = content.find("\n", start, limit)
    if newline >= 0 and all(map(QUALIFIER.fullmatch, _words(content[start:newline]))):
        # "about" at the end of a line leaves the figure to the next one.
        newline = content.find("\n", newline + 1, limit)
    return limit if newline < 0 else newline


def _other(text, start, end, shown_start, shown_end, find, reads_as_value):
    """The claim of something else than a plain value between start and end."""
    value = text.flow[start:end].strip()
    words = _words(value)
    if not words:
        return
    known = find[0][::-1] if find[0] else find[1]
    if not find[0]:
        words.reverse()
    alike = reads_as_value(words, not known.lstrip()[:1].isalnum(), value)
    # Letters that touch the known words, as in "v{value}" and "very", make another word.
    if alike or alike is False and not known[0].isalnum():
        yield Claim(start, text.content[shown_start:shown_end], value, unlike=not alike)


def _words(text):
    """The words of text without the punctuation around them."""
    words = (word.strip(f"(){{}}[]\"'`.,;:!?\u201c\u201d\u2018\u2019{FULL_WIDTH}{FULL_WIDTH_OPENING}{FULL_WIDTH_CLOSING}")
             for word in UNSPACED_RUN.sub(r" \g<0> ", text).split())
    return [word for word in words if word]


def _claim(match, text, value, before_checks, after_checks):
    """The claim at match, with whatever changes the value and is not covered by
    the match itself noted as unclear."""
    if match.group(1) is None:
        return Claim(match.start(), match.group(0), "")
    content = text.flow
    start, end = match.span(1)
    shown_start, shown_end = match.span()
    touching = None
    for check in before_checks:
        found = check.search(content, max(0, start - CONTEXT), start)
        if found and found.start() < match.start():
            touching = found.group()
            shown_start = min(shown_start, found.start())
    for check in after_checks:
        found = check.match(content, end, end + CONTEXT)
        if found and found.end() > match.end():
            touching = found.group()
            shown_end = max(shown_end, found.end())
    return Claim(start, text.content[shown_start:shown_end], value, touching)


def literal(text):
    """A pattern for text that survives line breaks: a PDF wraps wherever it
    likes, and may hyphenate a word there."""
    parts = re.split(r"(\s+)", text)
    pattern = ""
    for place, part in enumerate(parts):
        if not part.isspace():
            pattern += _word(part)
            continue
        previous, following = parts[place - 1], parts[place + 1]
        # Without the check a search would start again at each of a million spaces.
        pattern += "" if previous else r"(?<!\s)"
        if "\n" in part:
            pattern += r"\s+"
        elif previous and following and {previous[-1], following[0]} <= LINE_SIGNS:
            # "> >", where the second sign may read as space too.
            pattern += rf"{SPACE}{{1,3}}?"
        elif "|" in (previous[-1:], following[:1]):
            # The cells of a table may be padded or not.
            pattern += f"{GAP}?"
        else:
            # Next to the value a page number could as well be part of it.
            pattern += rf"(?:{PAGE_BREAK if previous and following else GAP}|{GAP})"
    return pattern


def _word(text):
    line_break = rf"(?:{SPACE}{{0,20}}[\n\r]\s{{0,20}}|{PAGE_BREAK})"
    pattern = ""
    for char, following in zip(text, text[1:] + " "):
        # Where it opens a line it may have been taken for the sign of a comment.
        pattern += f"[{re.escape(char)}{FILLER}]" if char in LINE_SIGNS else re.escape(char)
        if following.isalpha() and (char == "-" or char.isalpha()):
            pattern += rf"(?:{line_break})?" if char == "-" else rf"(?:-{line_break})?"
    return pattern
