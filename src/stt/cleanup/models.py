"""Portable policy and per-phrase diagnostics. Locations are Python string offsets."""

import json
import re
from dataclasses import asdict, dataclass, field

CLEAN = "Clean Dictation"
PROFILES = (CLEAN, "Verbatim", "Fiction", "Custom")
MODES = ("Off", "Suggest", "Auto")
ACTIVATION = ("Disabled", "Explicit prefix", "Natural")
STYLES = ("Preserve", "Straight", "Curly")


@dataclass(frozen=True)
class Rule:
    name: str
    category: str
    description: str
    default: str = "Auto"


RULES = {
    "space": Rule("Whitespace", "Spacing", "Trim and collapse accidental horizontal spaces."),
    "filler": Rule("Fillers", "Speech", "Remove configured isolated hesitation expressions."),
    "repeat": Rule("Repetition", "Speech", "Collapse a doubled article before a word."),
    "echo": Rule(
        "Ambiguous repeats", "Speech", "Possible repeated word or short phrase.", "Suggest"
    ),
    "punct": Rule("Punctuation", "Spacing", "Repair punctuation spacing and boundary duplicates."),
    "case": Rule("Capitalization", "Case", "Capitalize sentence starts and first-person I."),
    "question": Rule(
        "Possible questions", "Punctuation", "Question wording suggests a question mark.", "Suggest"
    ),
    "type": Rule(
        "Typography", "Style", "Use selected quote, apostrophe, dash and ellipsis styles.", "Off"
    ),
    "format": Rule("Formatting commands", "Commands", "Apply a spoken formatting instruction."),
    "join": Rule("Join", "Boundary", "Separate adjacent text at the insertion point."),
}

BASIC = "um umm ummm uh uhh uhhh erm errr".split()
OPTIONAL = "like|you know|I mean|basically|actually|literally|well|so|kind of|sort of|right|okay|anyway|I guess|I suppose|you see".split(
    "|"
)


def expressions():
    return {**dict.fromkeys(BASIC, "Auto"), **dict.fromkeys(OPTIONAL, "Suggest")}


@dataclass
class Policy:
    rules: dict = field(default_factory=lambda: {key: r.default for key, r in RULES.items()})
    fillers: dict = field(default_factory=expressions)
    activation: str = "Natural"
    prefix: str = "Computer"
    editing: bool = True
    require_prefix: bool = True
    literal: bool = True
    disabled: list = field(default_factory=list)
    double: str = "Preserve"
    single: str = "Preserve"
    apostrophe: str = "Preserve"
    dots: str = "Preserve"
    dash: bool = False
    review: bool = True

    def dump(self):
        return json.dumps(asdict(self), ensure_ascii=False)


def valid_phrase(s):
    return (
        isinstance(s, str) and 0 < len(s) <= 64 and bool(re.fullmatch(r"[\w’'-]+(?: [\w’'-]+)*", s))
    )


def profile(name=CLEAN, custom=""):
    p = Policy()
    if name == "Verbatim":
        p.rules = dict.fromkeys(RULES, "Off")
        p.rules["join"] = "Auto"
        p.activation = "Disabled"
    elif name == "Fiction":
        p.activation = "Explicit prefix"
        for key in ("repeat", "echo", "filler", "question"):
            p.rules[key] = "Off"
    elif name == "Custom" and custom:
        try:
            data = json.loads(custom)
            if not isinstance(data, dict):
                raise ValueError
            for k, v in data.items():
                if isinstance(getattr(p, k, None), bool) and type(v) is bool:
                    setattr(p, k, v)
            for key, choices in dict(
                activation=ACTIVATION,
                double=STYLES,
                single=STYLES,
                apostrophe=STYLES,
                dots=("Preserve", "Three periods", "Ellipsis"),
            ).items():
                if data.get(key) in choices:
                    setattr(p, key, data[key])
            if valid_phrase(data.get("prefix")):
                p.prefix = data["prefix"]
            for k, v in data.get("rules", {}).items():
                if k in RULES and v in MODES:
                    p.rules[k] = v
            if "fillers" in data:
                p.fillers = {
                    k: v
                    for k, v in list(data["fillers"].items())[:256]
                    if valid_phrase(k) and v in MODES
                }
            p.disabled = [x for x in data.get("disabled", []) if isinstance(x, str)]
        except (ValueError, TypeError, AttributeError):
            return profile("Verbatim")
    return p


@dataclass(frozen=True)
class Change:
    rule: str
    start: int
    before: str
    after: str
    reason: str
    term_id: str = ""


@dataclass
class Result:
    original: str
    text: str
    metadata: dict
    applied: list[Change] = field(default_factory=list)
    suggestions: list[Change] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    operations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pending: str = ""
    suffix: int = 0

    def change(self, key, new, mode="Auto", reason=""):
        old = self.text
        if mode == "Off" or new == old:
            return
        start = 0
        while start < min(len(old), len(new)) and old[start] == new[start]:
            start += 1
        end = 0
        while end < min(len(old), len(new)) - start and old[-1 - end] == new[-1 - end]:
            end += 1
        c = Change(
            key,
            start,
            old[start : len(old) - end],
            new[start : len(new) - end],
            reason or RULES[key].description,
        )
        if mode == "Auto":
            self.applied.append(c)
            self.text = new
        else:
            self.suggestions.append(c)
