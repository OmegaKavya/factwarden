"""Read Markdown as the page it becomes."""
import re

from markdown_it import MarkdownIt
from markdown_it.token import Token

from factwarden.page import LINE_TAG, visible_text

# The end of a path, or of the path in an address.
MARKDOWN_NAME = re.compile(r"\.(?:md|markdown|mdown|mkd)(?=\Z|[?#])", re.IGNORECASE)
FOOTNOTE = re.compile(r"\[\^[^\]\s]+\]")
# Tags that GitHub shows as text instead of obeying them.
SHOWN_TAG = re.compile(r"<(?=/?(?:title|textarea|style|xmp|iframe|noembed|noframes|script|plaintext)(?:[\s/>]|\Z))",
                       re.IGNORECASE)

_parser = MarkdownIt("commonmark", {"strikethrough_single_tilde": True, "maxNesting": 100})
_parser.enable(["table", "strikethrough"])
# A target is searched as it is written, not percent-encoded.
_parser.normalizeLink = lambda url: url


def markdown_text(source, unit=None):
    """The words of a Markdown document. The targets, titles and image texts that
    a reader does not see follow it, each as a block of its own, since a badge
    states its fact there."""
    tokens, known = [], {}
    for token in _parser.parse(source, known):
        if token.map and token.type in ("inline", "fence", "code_block", "html_block"):
            line = token.map[0] + (2 if token.type == "fence" else 1)
            tokens.append(Token("html_block", "", 0, content=f'<{LINE_TAG} n="{line}">'))
        _tidy(token.children or [token], known.get("references", {}))
        tokens.append(token)
    return visible_text(_parser.renderer.render(tokens, _parser.options, {}), unit, markdown=True)


def _tidy(tokens, references):
    """Take out footnote marks, and make text of the tags that are shown as text."""
    for previous, token in zip([None, *tokens], tokens):
        if token.type in ("html_block", "html_inline"):
            token.content = SHOWN_TAG.sub("&lt;", token.content)
        elif token.type == "text":
            token.content = FOOTNOTE.sub("", token.content)
            # A note that is only an address turns its marks into links.
            if token.content[:1] == "^" and previous and previous.type == "link_open" and token.content.upper() in references:
                token.content = ""


def as_read(find):
    """The words of a find as they read in a Markdown document, or None if
    nothing but the value is left of them."""
    read = visible_text(_parser.render(find)).content.strip()
    return read if read.count("{value}") == 1 and read != "{value}" or find == "{value}" else None
