"""Literal indexes with source offsets. Never match generated output."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from .models import Term, key

WORDS = re.compile(r"\w+(?:['’]\w+)*")
COMMON = set(
    "a the in to i you he she it they this that we at with on is are and or for from as of by an was will be have can no go there here coffee cream art book blue draw open may mark rose bill john james michael david sarah peter george mary summer monday london school before after every their these those then them would should people because".split()
)


def normalize(text, spacing, punctuation):
    chars = []
    offsets = [0]
    for m in re.finditer(r".(?:[\u0300-\u036f])*", text, re.S):
        token = key(m[0])
        if (spacing and token in (" ", "\t")) or (punctuation and token in ",;:-–— "):
            if chars and chars[-1] == " ":
                offsets[-1] = m.end()
                continue
            token = " "
        chars.extend(token)
        offsets.extend([None] * (len(token) - 1) + [m.end()])
    return "".join(chars), offsets


def boundary(text, a, b):
    def word(ch):
        return ch.isalnum() or ch == "_" or unicodedata.category(ch).startswith("M")

    if (a and word(text[a - 1])) or (b < len(text) and word(text[b])):
        return False
    if a >= 2 and text[a - 1] in "'’-" and word(text[a - 2]):
        return False
    if b + 1 < len(text) and text[b] in "'’-" and word(text[b + 1]):
        return bool(re.match(r"['’][sS]\b", text[b:]))
    return True


def eligible(t, left, right, profile):
    if t.profile and profile != t.profile:
        return False
    if not t.qualified:
        return True
    prev = WORDS.findall(key(left))[-t.radius :]
    post = WORDS.findall(key(right))[: t.radius]
    before, after = WORDS.findall(key(t.before)), WORDS.findall(key(t.after))
    if t.before and (not before or prev[-len(before) :] != before):
        return False
    if t.after and (not after or post[: len(after)] != after):
        return False
    around = set(prev + post)
    if t.nearby and not around.intersection(WORDS.findall(key(t.nearby))):
        return False
    if t.exclude and (not around or around.intersection(WORDS.findall(key(t.exclude)))):
        return False
    return True


def one_edit(a, b):
    if a == b:
        return False
    if len(a) > len(b):
        a, b = b, a
    for i, c in enumerate(a):
        if b[i] != c:
            return a[i + int(len(a) == len(b)) :] == b[i + 1 :]
    return len(a) + 1 == len(b)


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    term: Term
    reason: str
    auto: bool


@dataclass
class Outcome:
    text: str
    hits: list
    trace: list


class Engine:
    def __init__(self, books, terms, approximate=False):
        self.books = books
        self.groups = {}
        self.fuzzy = defaultdict(dict)
        self.approximate = approximate
        for t in terms:
            self.update(t)

    def update(self, t, remove=False):
        if t.mode == "Disabled":
            return
        options = t.spacing, t.punctuation
        index, sizes = self.groups.setdefault(options, ({}, defaultdict(set)))
        for f in t.alternatives:
            k = normalize(f, *options)[0]
            if remove:
                bucket = index.get(k, {})
                bucket.pop((t.id, f), None)
                if not bucket:
                    index.pop(k, None)
            else:
                index.setdefault(k, {})[t.id, f] = t
                sizes[k[0]].add(len(k))
        w = key(t.preferred)
        if self.approximate and 6 <= len(w) <= 32 and w.isalpha():
            group = self.fuzzy[w[:3], len(w)]
            if remove:
                group.pop(t.id, None)
            else:
                group[t.id] = t

    def match(
        self,
        text,
        *,
        profile="Clean Dictation",
        previous="",
        following="",
        books=None,
        cut=0,
        preview=False,
    ):
        """cut is the size of an immutable left segment unless a match straddles it."""
        trace = []
        hits = []
        candidates = []

        def add(t, a, b, exact, fuzzy=False):
            if b <= cut or (books is not None and t.book not in books):
                return
            book = self.books[t.book]
            if not book.enabled:
                return
            ok = eligible(t, previous[-512:] + text[:a], text[b:] + following[:128], profile)
            if preview:
                trace.append(
                    f"{book.name} · {text[a:b]} → {t.preferred} · "
                    + ("eligible" if ok else "context missing")
                )
            if ok:
                rank = (not fuzzy, book.priority, t.qualified, b - a, exact, t.sensitive)
                candidates.append((rank, a, b, t, fuzzy))

        for options, (index, sizes) in self.groups.items():
            norm, offsets = normalize(text, *options)
            for i, c in enumerate(norm):
                a = offsets[i]
                if a is None:
                    continue
                for n in sizes.get(c, ()):
                    if i + n >= len(offsets):
                        continue
                    b = offsets[i + n]
                    if b is None or b <= cut:
                        continue
                    for (_, f), t in index.get(norm[i : i + n], {}).items():
                        if t.whole and not boundary(text, a, b):
                            continue
                        exact = text[a:b] == f
                        if t.sensitive and not exact:

                            def surface(x):
                                x = unicodedata.normalize("NFC", x)
                                if t.punctuation:
                                    return re.sub("[,;:–— -]+", " ", x)
                                return re.sub(r"[ \t]+", " ", x) if t.spacing else x

                            if surface(text[a:b]) != surface(f):
                                continue
                        add(t, a, b, exact)
        if self.approximate:
            for m in WORDS.finditer(text):
                w = key(m[0])
                if not (
                    6 <= len(w) <= 32
                    and w.isalpha()
                    and m[0][0].isupper()
                    and w not in COMMON
                    and boundary(text, *m.span())
                ):
                    continue
                for n in range(len(w) - 1, len(w) + 2):
                    group = self.fuzzy.get((w[:3], n), {})
                    if len(group) > 64:
                        continue
                    for t in group.values():
                        if one_edit(w, key(t.preferred)):
                            add(t, *m.span(), False, True)
        occupied = set()
        candidates.sort(key=lambda x: x[0], reverse=True)
        while candidates:
            rank, a, b, t, fuzzy = candidates[0]
            tied = []
            rest = []
            for row in candidates:
                if row[1] < b and row[2] > a:
                    if row[0] == rank:
                        tied.append(row)
                else:
                    rest.append(row)
            candidates = rest
            if occupied.intersection(range(a, b)):
                continue
            conflict = len({(x, y, u.preferred) for _, x, y, u, _ in tied}) > 1
            for _, x, y, u, _ in sorted(tied, key=lambda r: (r[3].mode != "Suggest", r[3].id)):
                occupied.update(range(x, y))
                if text[x:y] == u.preferred and not conflict:
                    break
                why = (
                    "conflict"
                    if conflict
                    else "one edit"
                    if fuzzy
                    else "literal"
                    if rank[-2]
                    else "normalized"
                )
                hits.append(
                    Hit(x, y, u, why, not conflict and not fuzzy and u.mode in ("Auto", "Context"))
                )
                if not conflict:
                    break
        out = text
        hits.sort(key=lambda h: h.start, reverse=True)
        for h in hits:
            if h.auto:
                out = out[: h.start] + h.term.preferred + out[h.end :]
        return Outcome(out, hits, trace)


def diagnostics(terms):
    """Linear catalog audit, independent of activation and sample text."""
    forms = defaultdict(list)
    graph = defaultdict(set)
    for t in terms:
        for f in t.alternatives:
            k = key(f)
            forms[k].append(t)
            if k != key(t.preferred):
                graph[k].add(key(t.preferred))
    # Iterative depth-first search also handles cycles longer than two terms
    # without exhausting Python's recursion limit on large imports.
    done = set()
    circular = set()
    for root in graph:
        if root in done:
            continue
        visiting = {root}
        stack = [(root, iter(graph[root]))]
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                done.add(node)
                visiting.remove(node)
                stack.pop()
            elif child in visiting:
                circular.add(child)
            elif child in graph and child not in done:
                visiting.add(child)
                stack.append((child, iter(graph[child])))
    for k, group in forms.items():
        if len(group) > 1:
            yield k, "duplicate" if len({t.preferred for t in group}) == 1 else "conflict or shadow"
        if k in COMMON:
            yield k, "common word"
        if k in circular:
            yield k, "circular"
        elif any(dst in graph for dst in graph.get(k, ())):
            yield k, "cascade"
