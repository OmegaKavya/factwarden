"""Which characters around a value belong to it, and which only stand beside it.

These are parts of regular expressions. The classes come without their brackets.
"""

# Chinese, Japanese, Thai and their neighbours write no space between words, and
# Korean ties endings to a number. There a letter next to another says nothing
# about where a word starts.
UNSPACED = (
    r"\u0e00-\u0eff\u1000-\u109f\u1100-\u11ff\u1780-\u17ef\u3005-\u3007\u3040-\u309f\u30a1-\u30fa\u30fc-\u30ff"
    r"\u3130-\u318f\u31f0-\u31ff"
    r"\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff")
# Pictures and ornaments. Arrows, and the signs of arithmetic drawn as pictures,
# are left out because they mean something.
ORNAMENT = (
    r"\u00b7\u2022\u2023\u2043\u2219\u231a\u231b\u23ed-\u23fa\u25a0-\u25b1\u25b6-\u25bb\u25c0-\u2714\u2717-\u2775"
    r"\u27b0\u27bf\u30fb\u2b1b-\u2bff\ufe0e\ufe0f\U0001f000-\U0001f0ff\U0001f110-\U0001f51e\U0001f520-\U0001f539"
    r"\U0001f53e-\U0001f7ef\U0001f7f1-\U0001faff")
CURRENCY = "$€£¥₹"
MATH = r"\u2200-\u2218\u221a-\u22ff\u2a00-\u2aff"
KEYCAP = r"\ufe0f?\u20e3"
ARROW = r"(?:[-=]+>|[\u2190-\u21ff\u2794\u2798-\u27af\u27f0-\u27ff\u2900-\u297f\u2b00-\u2b11]\ufe0f?)"
FULL_WIDTH = "、。！，：；？"
FULL_WIDTH_CLOSING = "〉》」』】）"
FULL_WIDTH_OPENING = "〈《「『【（"
