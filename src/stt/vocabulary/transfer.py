"""Allowlisted portable settings and transactional import planning."""

import csv
import json
from dataclasses import asdict, dataclass, replace
from io import StringIO

from stt.cleanup.models import PROFILES, profile
from stt.documents.storage import atomic
from stt.settings import DEFAULTS, RANGES

from .models import PERSONAL, Book, Term, check, key, now, uid

GROUPS = {
    "Editor": ("font", "size", "margin", "wrap", "confirm"),
    "Shortcuts": ("shortcuts", "learn_key"),
    "Dictation and cleanup": ("profile", "disabled_rules", "custom"),
    "Vocabulary options": ("vocab_profiles", "approximate", "learn_limit"),
}
CUSTOM = {
    "Filler words": ("fillers",),
    "Typography": ("double", "single", "apostrophe", "dots", "dash"),
    "Spoken commands": ("prefix", "editing", "require_prefix", "literal", "activation", "disabled"),
}


def settings(values, groups):
    data = {
        k: values[k] for g, keys in GROUPS.items() if g in groups for k in keys if k != "custom"
    }
    policy = json.loads(profile("Custom", values["custom"]).dump())
    subset = {k: policy[k] for g, keys in CUSTOM.items() if g in groups for k in keys}
    if "Dictation and cleanup" in groups:
        subset.update(rules=policy["rules"], review=policy["review"])
    if subset:
        data["custom"] = subset
    return data


def merge_settings(values, data):
    allowed = {k for group in GROUPS.values() for k in group}
    check(type(data) is dict and data.keys() <= allowed)
    out = dict(data)
    for k, v in data.items():
        if k == "custom":
            base = json.loads(profile("Custom", values[k]).dump())
            check(type(v) is dict and v.keys() <= base.keys())
            base.update(v)
            out[k] = profile("Custom", json.dumps(base)).dump()
            check(
                json.dumps(json.loads(out[k]), sort_keys=True) == json.dumps(base, sort_keys=True)
            )
        else:
            check(type(v) is type(DEFAULTS[k]))
            if k in RANGES:
                check(RANGES[k][0] <= v <= RANGES[k][1])
            if isinstance(v, str):
                check(len(v) <= 512 and v.isprintable())
            if k == "profile":
                check(v in PROFILES)
            if k == "vocab_profiles":
                check(set(v.split("|")) <= {*PROFILES, ""})
            if k == "learn_key":
                check(v in SHORTCUTS)
    return out


SHORTCUTS = ("Ctrl+Shift+L", "Ctrl+Alt+L", "Ctrl+Alt+V", "")


def escape(s):
    return "'" + s if s.lstrip().startswith(("=", "@", "+", "-", "'")) else s


def dump(path, books, terms, prefs=None):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(["STT1 Preferred", "Forms JSON", "Category", "Notes"])
        for t in terms:
            writer.writerow(
                map(
                    escape,
                    (t.preferred, json.dumps(t.forms, ensure_ascii=False), t.category, t.notes),
                )
            )
        text = buf.getvalue()
    elif suffix == ".txt":
        text = "".join(t.preferred + "\n" for t in terms)
    else:
        text = json.dumps(
            dict(
                version=1,
                books=[asdict(b) for b in books],
                terms=[t.record() for t in terms],
                settings=prefs or {},
            ),
            ensure_ascii=False,
        )
    with atomic(path) as f:
        f.write(text.encode())


@dataclass
class Bundle:
    books: list
    terms: list
    preferences: dict
    invalid: list


def load(path, book=PERSONAL):
    check(path.stat().st_size <= 256 * 1024**2)
    text = path.read_text("utf-8-sig")
    suffix = path.suffix.lower()
    if suffix not in (".txt", ".csv"):
        obj = json.loads(text)
        check(
            type(obj) is dict
            and obj.keys() == {"version", "books", "terms", "settings"}
            and type(obj["version"]) is int
            and obj["version"] == 1
        )
        check(all(type(obj[k]) is list for k in ("books", "terms")))
        books = []
        for row in obj["books"]:
            check(type(row) is dict and row.keys() == {"id", "name", "enabled", "priority"})
            b = Book(**row)
            b.validate()
            books.append(b)
        ids = {b.id for b in books}
        check(len(ids) == len(books) == len({key(b.name) for b in books}))
        terms = [Term.load(r) for r in obj["terms"]]
        check(len({t.id for t in terms}) == len(terms) and all(t.book in ids for t in terms))
        merge_settings(DEFAULTS, obj["settings"])
        return Bundle(books, terms, obj["settings"], [])
    rows = (
        csv.reader(StringIO(text), strict=True)
        if suffix == ".csv"
        else ([x] for x in text.splitlines())
    )
    native = False
    terms = []
    invalid = []
    for i, row in enumerate(rows, 1):
        if not row:
            continue
        if i == 1 and row[0] == "STT1 Preferred":
            native = True
            continue
        try:
            if native:
                name, forms, cat, notes = [x.removeprefix("'") for x in row]
                forms = json.loads(forms)
                check(type(forms) is list)
            else:
                name, *forms = row
                cat, notes = "General", ""
            t = Term(name, tuple(forms), book, category=cat, notes=notes, origin="Import")
            t.validate()
            terms.append(t)
        except (ValueError, TypeError):
            invalid.append(i)
    return Bundle([], terms, {}, invalid)


def plan(bundle, books, terms, policy="Keep", target=None):
    """Produce proposed writes without changing either catalog."""
    check(not bundle.invalid and policy in ("Keep", "Merge", "Replace"))
    newbooks = (
        [] if target else [b for b in bundle.books if b.id not in books or policy == "Replace"]
    )
    # JSON may deliberately contain two IDs for one spelling in different contexts.
    # Resolve incoming JSON identities against the pre-import snapshot only.
    byname = {(t.book, key(t.preferred)): t for t in terms.values()}
    forms = {(t.book, key(f)): t.preferred for t in terms.values() for f in t.alternatives}
    writes = {}
    report = []
    seen = set()
    for t in bundle.terms:
        if target:
            t = replace(t, id=uid(), book=target.id)
        pair = t.book, key(t.preferred)
        old = terms.get(t.id) or byname.get(pair)
        state = "Existing" if old else "New"
        if any(forms.get((t.book, key(f)), t.preferred) != t.preferred for f in t.alternatives):
            state += " · conflict"
        if pair in seen:
            state += " · duplicate"
        seen.add(pair)
        report.append((state, t))
        if old:
            if policy == "Keep":
                continue
            if policy == "Merge":
                base = writes.get(old.id, old)
                if base.preferred != t.preferred:
                    continue
                all_forms = {
                    (f if base.sensitive else key(f)): f
                    for f in (*t.alternatives, *base.alternatives)
                }
                t = replace(base, forms=tuple(all_forms.values()), modified=now())
            else:
                t = replace(t, id=old.id)
        t.validate()
        writes[t.id] = t
        if not bundle.books or target:
            byname[pair] = t
        for f in t.alternatives:
            forms[t.book, key(f)] = t.preferred
    return ([target] if target else newbooks), list(writes.values()), report
