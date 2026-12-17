"""Closed vocabulary. Editor operations must occupy a complete utterance."""

import re
from functools import lru_cache

FORMATS = {
    "period": ".",
    "full stop": ".",
    "comma": ",",
    "question mark": "?",
    "exclamation point": "!",
    "exclamation mark": "!",
    "colon": ":",
    "semicolon": ";",
    "apostrophe": "'",
    "hyphen": "-",
    "dash": "—",
    "em dash": "—",
    "ellipsis": "...",
    "open quote": "“",
    "close quote": "”",
    "open quotation marks": "“",
    "close quotation marks": "”",
    "open single quote": "‘",
    "close single quote": "’",
    "open parenthesis": "(",
    "close parenthesis": ")",
    "open parentheses": "(",
    "close parentheses": ")",
    "open bracket": "[",
    "close bracket": "]",
    "new line": "\n",
    "next line": "\n",
    "new paragraph": "\n\n",
    "next paragraph": "\n\n",
    "blank line": "\n\n",
    "capitalize next word": "",
    "all caps next word": "",
}
EDIT = (
    "scratch that",
    "undo that",
    "redo that",
    "delete last word",
    "delete last sentence",
    "delete last paragraph",
    "select last word",
    "select last sentence",
    "select last paragraph",
    "copy everything",
    "pause dictation",
    "stop dictation",
)


@lru_cache(16)
def patterns(prefix):
    wake = re.escape(prefix) + r"[,.:]?\s+"
    options = "|".join(sorted(FORMATS, key=len, reverse=True))
    return (
        re.compile(r"(?<![\w'’-])(" + wake + ")?(" + options + r")(?![\w'’-])", re.I),
        re.compile(wake, re.I),
    )


def natural(name, left, right):
    a = left.rstrip(" ,.:;!?").lower()
    b = right.strip(" ,.:;!?")
    if not a and not b:
        return True
    if re.search(
        r"\b(the|a|an|this|that|his|her|our|your|my|its|their|waiting|time|long|short|brief|trial|grace|late|early|extended|historical|school|geological|incubation|gestation|probationary|transitional|monthly|special|critical|fixed|same|whole|silent|initial|final|next|training|first|pay|free|certain|different|single|words?|say|type|called|with|to|about|of|use|on|in|each|every|another|last|first|second|and|or|for|as|is)\Z",
        a,
    ):
        return False
    if re.match(
        r"(is|was|has|means|ends?|contains?|of|in|on|for|to|from|after|before|between|during|can|and|or|are)\b",
        b,
        re.I,
    ):
        return False
    if name in ("period", "full stop", "question mark", "exclamation point", "exclamation mark"):
        return bool(a) and (
            not b
            or b.lower().startswith(
                ("new ", "next ", "close ", "open ", "he ", "she ", "i ", "they ", "we ", "it ")
            )
        )
    if name == "comma":
        return bool(a and (b or not right.strip()))
    if name.startswith(("open ", "close ", "new ", "next ", "blank ", "all caps ", "capitalize ")):
        return True
    return False


def parse(r, p, pending="", quoted=False):
    """Return True for a literal span or a standalone editing request."""
    if p.activation == "Disabled":
        return False
    pattern, wake = patterns(p.prefix)
    text = r.text.strip()
    prefix = wake.match(text)
    body = text[prefix.end() :] if prefix else text
    if prefix and p.literal and (lit := re.fullmatch(r"literal[, ]+(.+?)[.]?", body, re.I | re.S)):
        r.commands.append("literal")
        r.change("format", lit[1], "Auto", "Keep literal words without processing.")
        return True
    name = body.removesuffix(".").removesuffix("!").lower()
    if (
        name in EDIT
        and not quoted
        and p.editing
        and name not in p.disabled
        and (prefix or (p.activation == "Natural" and not p.require_prefix))
    ):
        r.operations.append(name)
        r.commands.append(name)
        r.text = ""
        return True
    # A command named inside quoted prose is a reference, even with a prefix.
    if p.rules["format"] == "Off" or any(x in text for x in ('"', "“", "”", "‘")):
        return False
    out = ""
    i = 0

    def emit(part):
        nonlocal out, pending
        if pending and (m := re.search(r"\w+", part)):
            word = m[0]
            part = (
                part[: m.start()]
                + (word.upper() if pending.startswith("all") else word[0].upper() + word[1:])
                + part[m.end() :]
            )
            r.commands.append(pending)
            pending = ""
        out += part

    for m in pattern.finditer(text):
        name = m[2].lower()
        if name in p.disabled or m.start() < i:
            continue
        if not m[1] and (
            p.activation != "Natural"
            or (quoted and not (name.startswith("close ") or "close quote" in text.lower()))
            or not natural(name, text[: m.start()], text[m.end() :])
        ):
            continue
        emit(text[i : m.start()])
        token = FORMATS[name]
        if token:
            r.commands.append(name)
        else:
            pending = name
        i = m.end()
        if token and token not in ("”", "’", ")", "]"):
            out = out.rstrip(" ")
            if (
                token[0] in ".,!?;:"
                and out[-1:] in (".", ",", "!", "?", ":", ";")
                and not out.endswith("...")
            ):
                out = out[:-1]
            if (
                token in ("“", "‘", "(", "[")
                and out
                and not out[-1].isspace()
                and out[-1] not in "([{“‘"
            ):
                out += " "
        elif token:
            out = out.rstrip(" ")
        if token and (token not in ")]”’" or out.endswith((".", "?", "!"))):
            while i < len(text) and text[i] in ".,;:!?":
                i += 1
        if token in ("“", "‘", "(", "[", "-", "—", "'", "\n", "\n\n"):
            while i < len(text) and text[i] == " ":
                i += 1
        out += token
    emit(text[i:])
    if pending:
        r.commands.append(pending)
    if r.commands:
        r.change("format", out.strip(" "), p.rules["format"], ", ".join(r.commands))
        if p.rules["format"] == "Auto":
            r.pending = pending
    return False
