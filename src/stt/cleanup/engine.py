"""Single-pass English cleanup. Never replace characters outside the supplied span."""

import re
from functools import lru_cache

from .commands import parse
from .models import Policy, Result

MARKUP = re.compile(r"(?m)^(?: {4}|\t|[#>|]|[-+*] |\d+\. )|[`*]|\]\(|  \n|~~")
TECH = re.compile(
    r"(?:https?://|www\.|\w+@|(?:^|\s)(?:[A-Za-z]:)?[\\/]|\b\w+[\\/]\w|\b\w+\.(?:org|net|com|io|md|py|txt|cpp|html|dev)\b)",
    re.I,
)
ABBR = re.compile(r"\b(?:(?:[a-z]\.)+|(?:mr|mrs|ms|dr|prof|sr|jr|etc|vs)\.)$", re.I)

PROTECTED = {
    "that",
    "had",
    "is",
    "very",
    "no",
    "go",
    "so",
    "can",
    "do",
    "more",
    "far",
    "long",
    "really",
    "before",
}
REPEAT = re.compile(r"\b(\w+(?: +\w+){0,3}) +\1\b", re.I)


def open_quote(s):
    return (
        s.rfind("“") > s.rfind("”")
        or s.count('"') % 2
        or s.rfind("‘") > s.rfind("’")
        or bool(re.search(r"(?:^|\s)'(?!cause\b)(?:[^']|'(?=\w))*$", s, re.I))
    )


def boundary(text, previous, following):
    def gap(x, y):
        return bool(
            x
            and y
            and not x.isspace()
            and not y.isspace()
            and x not in "([{“‘—-"
            and y not in ".,?!;:)]}’”—-…"
        )

    if not text:
        return "", 0
    a, b = previous[-1:], following[:1]
    lead = (
        gap(a, text[0])
        and not (a in ('"', "'") and open_quote(previous))
        and not (text.startswith(('"', "'")) and open_quote(previous))
    )
    tail = gap(text[-1], b) and not (b in ('"', "'") and open_quote(previous + text))
    return (" " if lead else "") + text + (" " if tail else ""), int(tail)


def punct(s, prev, following):
    if s[:1] in (".", ",", "!", "?", ":", ";") and prev.endswith(s[0]) and not s.startswith(".."):
        s = s[1:].lstrip(" ")
    if (
        s[-1:] in (".", ",", "!", "?", ":", ";")
        and following.startswith(s[-1])
        and not s.endswith("..")
    ):
        s = s[:-1]
    s = re.sub(r" +([.,!?;:)\]”]|’(?!\w))", r"\1", s)
    s = re.sub(r"(?<=\w) *[’'] +(?=(?:s|t|ll|ve|d|re|m)\b)", lambda m: m[0].strip(), s, flags=re.I)
    s = re.sub(r"([(\[“‘]) +", r"\1", s)
    s = re.sub(r"(?<=\w) +['’] *(?=(?:s|t|ll|ve|d|re|m)\b)", lambda m: m[0].strip(), s, flags=re.I)
    s = re.sub(r'(^|[ (])"([^"\n]+)"', lambda m: m[1] + '"' + m[2].strip(" ") + '"', s)
    s = re.sub(r"([,;!?])(?=[A-Za-z])", r"\1 ", s)
    s = re.sub(r"([A-Za-z])\((?=[A-Za-z])", r"\1 (", s)
    s = re.sub(r"\)(?=[A-Za-z])", ") ", s)
    return re.sub(r"\b([A-Za-z]{2,})\.(?=[A-Z][a-z])", r"\1. ", s)


def capitalize(s, prev, spoken=False):
    def fix(m):
        w = m[0]
        if re.match(r"(?:i\.e|e\.g|a\.m|p\.m)\.", s[m.start() :], re.I):
            return w
        if w == "i":
            return "I"
        if not w.isalpha() or not w.islower():
            return w
        before = (prev[-80:] + s[max(0, m.start() - 80) : m.start()]).rstrip(" \t")
        if before.endswith(("“", "‘", "(", "[", '"')):
            if spoken and before.endswith(("“", "‘")):
                return w[0].upper() + w[1:]
            before = before[:-1].rstrip(" ")
        if (
            not before
            or before.endswith("\n")
            or (
                before.endswith((".", "?", "!"))
                and not ABBR.search(before)
                and not before.endswith("...")
            )
        ):
            return w[0].upper() + w[1:]
        return w

    return re.sub(r"\w+", fix, s)


def typography(s, p, prev):
    for style, op, cl, straight in [(p.double, "“", "”", '"'), (p.single, "‘", "’", "'")]:

        def quote(m):
            i = m.start()
            a = (prev[-1:] + s[:i])[-1:]
            b = s[i + 1 : i + 2]
            if straight == "'" and (
                a.isalnum()
                and b.isalnum()
                or s[i + 1 : i + 6].lower() == "cause"
                or a.lower() == "s"
                and not open_quote(prev + s[:i])
            ):
                return {"Straight": "'", "Curly": "’"}.get(p.apostrophe, m[0])
            if style == "Straight":
                return straight
            if style == "Curly":
                return op if not a or a.isspace() or a in "([{“—" else cl
            return m[0]

        s = re.sub(f"[{op}{cl}{straight}]", quote, s)
    if p.dots == "Ellipsis":
        s = re.sub(r"(?<!\.)\.\.\.(?!\.)", "…", s)
    elif p.dots == "Three periods":
        s = s.replace("…", "...")
    if p.dash:
        s = re.sub(r"(?<!-)--(?!-)", "—", s)
    return s


@lru_cache(16)
def filler_pattern(words):
    return re.compile(
        r"(?<![\w’'-])(?:"
        + "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
        + r")(?![\w’'-])",
        re.I,
    )


def fillers(r, p):
    choices = {k.lower(): v for k, v in p.fillers.items() if v != "Off"}
    if not choices or p.rules["filler"] == "Off":
        return
    # Work backwards so earlier token offsets survive later deletions.
    for m in reversed(list(filler_pattern(tuple(choices)).finditer(r.text))):
        a, b = r.text[: m.start()], r.text[m.end() :]
        if re.match(r" +(is|means|sound|word|was|stands for)\b", b, re.I) and not a:
            continue
        if re.search(
            r"\b(?:the|word|say|said|called|letter|spell|type|wrote) $", a, re.I
        ) and re.match(r" +(sound|word|means|is)\b", b, re.I):
            continue
        if m[0].lower() == "uh" and re.match(r" +oh\b", b, re.I):
            continue
        mode = choices.get(m[0].lower(), "Suggest")
        if p.rules["filler"] == "Suggest":
            mode = "Suggest"
        a = a.rstrip(" ")
        b = b.lstrip(" ")
        if a and b.strip() in (".", "?", "!", "..."):
            r.change("filler", a.rstrip(", ") + b, mode, "Trailing hesitation: " + m[0])
            continue
        if a.endswith(",") and (not b or b.startswith((",", "...", "…")) or re.search(r"\w,$", a)):
            a = a[:-1]
        b = re.sub(r"^(?:,|\.{3}|…|\.(?= |$))? *", "", b)
        if not b:
            a = a.rstrip(", ")
        sep = " " if a and b and b[0] not in "!?.,;:\n" and not a.endswith("\n") else ""
        r.change("filler", a + sep + b, mode, "Configured filler: " + m[0])


def repeats(r, p, prev):
    if p.rules["repeat"] != "Off":
        mode = p.rules["repeat"]
        # A long separation is weak evidence of a restart. Do not use ASR
        # timing to discard an intentional second occurrence.
        words = r.metadata.get("words", ())
        if any(
            a[0].lower() == b[0].lower() == "the" and b[1] - a[1] > 0.8
            for a, b in zip(words, words[1:])
        ):
            mode = "Suggest"
        r.change(
            "repeat",
            re.sub(r"\b([Tt]he)(?: +the)+(?= +[A-Za-z])", r"\1", r.text),
            mode,
        )
    if p.rules["echo"] == "Off":
        return
    for m in REPEAT.finditer(r.text):
        if m[1].lower() not in PROTECTED and m[1].lower() != "the":
            r.change("echo", r.text[: m.start()] + m[1] + r.text[m.end() :], "Suggest")
    # Never delete across the insertion boundary. Forced cuts belong to reconcile().
    if not r.metadata.get("overlap") and r.metadata.get("gap", 0) <= 2 and prev and r.text:
        for n in range(4, 0, -1):
            words = r.text.split()[:n]
            if (
                len(words) == n
                and prev.lower().split()[-n:] == [w.lower() for w in words]
                and all(w.isalpha() for w in words)
                and words[0].lower() not in PROTECTED
            ):
                r.warnings.append("Possible repetition across phrases: " + " ".join(words))
                r.change("echo", re.sub(r"^(?:\S+\s*){" + str(n) + "}", "", r.text), "Suggest")
                break


def process(text, policy=None, *, previous="", following="", metadata=None, pending=""):
    p = policy or Policy()
    prev = previous[-512:]
    r = Result(text, text, metadata or {})
    quoted = open_quote(prev)
    protected = MARKUP.search(text) or TECH.search(text) or prev.count("`") % 2
    if not protected and not parse(r, p, pending, quoted):
        if p.rules["space"] != "Off":
            r.change("space", re.sub(" +", " ", r.text.strip(" ")), p.rules["space"])
        if not quoted and not re.search(r"""["“”‘]|(?:^|\s)'\w+.*'""", r.text):
            fillers(r, p)
            repeats(r, p, prev)
        if p.rules["punct"] != "Off":
            r.change("punct", punct(r.text, prev, following), p.rules["punct"])
        if p.rules["case"] != "Off":
            r.change(
                "case",
                capitalize(r.text, prev, any(x.startswith("open ") for x in r.commands)),
                p.rules["case"],
            )
        if (
            p.rules["question"] != "Off"
            and re.match(
                r"^(?:where|why|when|what|how|who|can|could|do|did|is|are|will) \w", r.text, re.I
            )
            and re.search(r"\w\.?$", r.text)
        ):
            r.change("question", r.text.removesuffix(".") + "?", "Suggest")
        if p.rules["type"] != "Off":
            r.change("type", typography(r.text, p, prev), p.rules["type"])
    if (
        r.commands
        and p.rules["punct"] == "Auto"
        and r.text[:1] in (".", "!", "?", ",")
        and prev.endswith((".", "!", "?", ","))
        and not r.text.startswith("..")
        and "literal" not in r.commands
    ):
        r.warnings.append("Conflicting boundary punctuation. Existing punctuation kept.")
        r.change("punct", r.text[1:].lstrip(" "), reason=r.warnings[-1])
    addition, r.suffix = boundary(r.text, prev, following)
    if "apostrophe" in r.commands and r.text in ("'", "’"):
        addition, r.suffix = r.text, 0
    r.change("join", addition)
    return r
