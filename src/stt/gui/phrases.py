"""Qt-only application of structured results. Ranges use UTF-16 document positions."""

import re
from collections import deque
from dataclasses import dataclass, field
from time import perf_counter

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from stt.cleanup.commands import FORMATS
from stt.cleanup.engine import ABBR, boundary, process
from stt.cleanup.models import Result, profile


def width(s):
    return len(s.encode("utf-16-le", errors="surrogatepass")) // 2


def span(doc, a, b):
    c = QTextCursor(doc)
    c.setPosition(a)
    c.setPosition(b, QTextCursor.KeepAnchor)
    return c


def read(doc, a, b):
    return span(doc, a, b).selectedText().replace("\u2029", "\n")


def context(c):
    d = c.document()
    pos = c.position()
    return read(d, max(0, pos - 512), pos), read(d, pos, min(d.characterCount() - 1, pos + 128))


def write(c, text, suffix=0):
    c.beginEditBlock()
    if text:
        c.insertText(text)
    else:
        c.removeSelectedText()
    if suffix:
        c.setPosition(c.position() - suffix)
    c.endEditBlock()


@dataclass(eq=False)
class Entry:
    result: Result
    start: int
    end: int
    revision: int
    valid: bool = True
    decided: dict = field(default_factory=dict)

    def reversal(self, index):
        # Translate this change through later disjoint replacements.
        changes = self.result.applied
        c = changes[index]
        i = c.start
        for later in changes[index + 1 :]:
            if later.start + len(later.before) <= i:
                i += len(later.after) - len(later.before)
            elif later.start < i + len(c.after):
                return None
        text = self.result.text
        if text[i : i + len(c.after)] != c.after:
            return None
        return text[:i] + c.before + text[i + len(c.after) :]


class Phrases:
    def __init__(self, owner):
        self.owner = owner
        self.doc = owner.edit.document()
        self.history = deque(maxlen=100)
        self.doc.contentsChange.connect(self.track)
        self.reset()

    def reset(self):
        self.history.clear()
        self.last = None
        self.pending = ""
        self.undo_revision = self.redo_revision = None

    def track(self, pos, removed, added):
        for e in self.history:
            if pos + removed <= e.start and pos < e.start:
                e.start += added - removed
                e.end += added - removed
            elif pos < e.end and pos + removed > e.start or pos == e.start:
                e.valid = False

    def safe(self, e):
        return (
            e is not None
            and e.valid
            and e in self.history
            and (e.start < e.end or self.doc.revision() == e.revision)
            and read(self.doc, e.start, e.end) == e.result.text
        )

    def adjust(self, e, change, accept):
        if not self.safe(e) or change in e.decided:
            return False
        r = e.result
        if change not in (r.suggestions if accept else r.applied):
            return False
        old, new = (change.before, change.after) if accept else (change.after, change.before)
        i = change.start
        for other in r.applied + r.suggestions:
            if not other.term_id or other == change:
                continue
            if other.start < i + len(change.before) and other.start + len(other.before) > i:
                if e.decided.get(other):
                    return False
            elif other.start < i and e.decided.get(other, other in r.applied):
                i += len(other.after) - len(other.before)
        if r.text[i : i + len(old)] != old:
            return False
        start = e.start + width(r.text[:i])
        write(span(self.doc, start, start + width(old)), new)
        r.text = r.text[:i] + new + r.text[i + len(old) :]
        e.end = e.start + width(r.text)
        e.revision = self.doc.revision()
        e.valid = True
        e.decided[change] = accept
        v = self.owner.vocabulary
        v.enqueue(v.repo.count, [(change.term_id, "accepted" if accept else "rejected")])
        return True

    def restore(self, e, index=None):
        if not self.safe(e):
            return False
        if index is not None and e.result.applied[index].term_id:
            return self.adjust(e, e.result.applied[index], False)
        if index is not None and e.decided:
            return False
        c = span(self.doc, e.start, e.end)
        if index is None:
            left = read(self.doc, max(0, e.start - 512), e.start)
            right = read(self.doc, e.end, min(self.doc.characterCount() - 1, e.end + 128))
            text, _ = boundary(e.result.original, left, right)
        else:
            text = e.reversal(index)
            if text is None:
                return False
        write(c, text)
        e.valid = False
        return True

    def commit(self, msg):
        d = self.owner
        anchor = d.anchor
        prev, after = context(anchor)
        meta = {
            k: msg[k]
            for k in ("segment", "session", "start", "end", "words", "raw", "overlap")
            if k in msg
        }
        if self.last and "end" in self.last.result.metadata and "start" in meta:
            meta["gap"] = meta["start"] - self.last.result.metadata["end"]
        raw = msg["text"]
        p = d.policy
        timed = "delivered_at" in msg
        if timed:
            start_time = perf_counter()
        result = process(
            raw, p, previous=prev, following=after, metadata=meta, pending=self.pending
        )
        e = self.last
        # Complete a split explicit formatting command only. Never synthesize
        # editing commands from two recognition results.
        if (
            e
            and not e.result.commands
            and e.revision == self.doc.revision()
            and e.end == anchor.position()
            and self.safe(e)
        ):
            combo = e.result.original.rstrip("., ") + " " + raw
            if combo.lower().rstrip(".") in (p.prefix.lower() + " " + name for name in FORMATS):
                left = read(self.doc, max(0, e.start - 512), e.start)
                merged = process(combo, p, previous=left, following=after, metadata=meta)
                if merged.commands:
                    anchor.setPosition(e.start, QTextCursor.KeepAnchor)
                    result = merged
        if timed:
            before_vocabulary = perf_counter()
            msg["cleanup_time"] = before_vocabulary - start_time
        if vocabulary := getattr(d, "vocabulary", None):
            vocabulary.apply(self, result, anchor, prev, after)
        if timed:
            msg["vocabulary_time"] = perf_counter() - before_vocabulary
        self.pending = result.pending
        msg["cleanup"] = result
        msg["inserted"] = result.text
        if result.operations:
            if d.edit.isReadOnly() or not self.operation(result.operations[0]):
                result.warnings.append("No safe target. Document unchanged.")
                d.notice.emit(result.warnings[-1])
            if p.review:
                self.history.append(
                    Entry(
                        result,
                        anchor.position(),
                        anchor.position(),
                        self.doc.revision(),
                        valid=False,
                    )
                )
            return
        start = anchor.selectionStart()
        if result.text or anchor.hasSelection():
            if timed:
                before_insert = perf_counter()
            write(anchor, result.text, result.suffix)
            if timed:
                msg["insertion"] = perf_counter() - before_insert
            self.undo_revision = self.doc.revision()
        entry = Entry(result, start, start + width(result.text), self.doc.revision())
        if not p.review:
            self.history.clear()
            # Retain only the range and minimum state for safe spoken edits.
            entry.result = Result(
                raw if len(raw) < 100 else "",
                result.text,
                {"segment": msg["segment"]},
                commands=result.commands,
                suffix=result.suffix,
            )
        self.history.append(entry)
        if result.text:
            self.last = entry

    def operation(self, name):
        d = self.owner
        doc = self.doc
        if name == "pause dictation":
            d.rec.pause()
        elif name == "stop dictation":
            d.stop()
        elif name == "copy everything":
            QApplication.clipboard().setText(doc.toRawText().replace("\u2029", "\n"))
        elif name == "undo that":
            if self.undo_revision != doc.revision() or not doc.isUndoAvailable():
                return False
            d.edit.undo()
            self.redo_revision = doc.revision()
        elif name == "redo that":
            if self.redo_revision != doc.revision() or not doc.isRedoAvailable():
                return False
            d.edit.redo()
            self.undo_revision = doc.revision()
        else:
            e = self.last
            if not self.safe(e) or d.anchor.position() != e.end - e.result.suffix:
                return False
            start, end = e.start, e.end
            if name != "scratch that":
                # Only traverse contiguous, verified dictated ranges. Stop at
                # an intervening edit, a lost review record or a paragraph.
                text = e.result.text
                if not text.strip() or text.endswith("\n"):
                    return False
                if not name.endswith("word"):
                    for earlier in reversed(self.history):
                        if earlier is e or not earlier.result.text:
                            continue
                        if (
                            "\n" in text.rstrip()
                            or len(text) > 4096
                            or earlier.end != start
                            or not self.safe(earlier)
                        ):
                            break
                        text = earlier.result.text + text
                        start = earlier.start
                text = text.rstrip()
                if not text:
                    return False
                if name.endswith("word"):
                    m = re.search(r"(\w+(?:['’-]\w+)*)[^\w\s]*$", text)
                    if not m:
                        return False
                    if name.startswith("select"):
                        end = start + width(text[: m.end(1)])
                        start += width(text[: m.start()])
                    else:
                        start += width(text[: m.start()].rstrip(" "))
                else:
                    # A partial sentence/paragraph at a manual boundary is unsafe.
                    left = read(doc, max(0, start - 512), start)
                    if name.endswith("sentence"):
                        cuts = [
                            m.end()
                            for m in re.finditer(r'[.!?][”"]?\s+', text)
                            if not ABBR.search(text[: m.end()].rstrip())
                        ]
                        if (
                            not cuts
                            and left.strip()
                            and not left.rstrip().endswith((".", "!", "?"))
                            and not left.endswith("\n")
                        ):
                            return False
                        if not cuts and ABBR.search(left.rstrip()):
                            return False
                        i = max(cuts[-1] if cuts else 0, text.rfind("\n") + 1)
                        if name.startswith("delete"):
                            i = len(text[:i].rstrip(" "))
                    else:
                        i = text.rfind("\n") + 1
                        if not i and left and not left.endswith("\n"):
                            return False
                    start += width(text[:i])
            c = span(doc, start, end)
            if name.startswith("select"):
                d.edit.setTextCursor(c)
            else:
                write(c, "")
                self.undo_revision = doc.revision()
                self.last = None
        return True

    def disable(self, key):
        p = self.owner.policy
        if key == "join":
            return
        p.rules[key] = "Off"
        prefs = self.owner.prefs
        if self.owner.session_profile == "Custom":
            custom = selected(prefs, "Custom")
            custom.rules[key] = "Off"
            prefs.set("custom", custom.dump())
        else:
            # Do not overwrite a separate custom profile.
            prefs.set(
                "disabled_rules",
                ",".join(sorted(set(prefs.get("disabled_rules").split(",")) | {key})),
            )


def selected(prefs, name=None):
    name = name or prefs.get("profile")
    p = profile(name, prefs.get("custom"))
    if name != "Custom":
        for key in prefs.get("disabled_rules").split(","):
            if key in p.rules:
                p.rules[key] = "Off"
    return p
