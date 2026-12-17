"""Qt ownership of the active vocabulary and consent-bound correction capture."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QTextCursor
from PySide6.QtWidgets import QMenu, QMessageBox, QPlainTextEdit

from stt.cleanup.engine import MARKUP, TECH
from stt.cleanup.models import Change
from stt.integration.local import data_dir
from stt.vocabulary.matching import Engine, boundary
from stt.vocabulary.models import now
from stt.vocabulary.repository import Repository

from .jobs import run
from .phrases import read, width, write


class Editor(QPlainTextEdit):
    """Only ordinary typed replacements of verified selections can become hints."""

    vocabulary = None

    def keyPressEvent(self, event):
        v = self.vocabulary
        if not v:
            return super().keyPressEvent(event)
        chars = event.text()
        if (
            not chars
            or not chars.isprintable()
            or event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier)
            or event.matches(QKeySequence.Paste)
        ):
            if event.key() != Qt.Key_Shift:
                v.finish()
            return super().keyPressEvent(event)
        cursor = self.textCursor()
        src = v.source(cursor) if cursor.hasSelection() else None
        if src or (v.pending and cursor.position() != v.pending[2]):
            v.finish()
        prior = v.pending
        super().keyPressEvent(event)
        if not src and not prior:
            return
        start = self.textCursor().position() - width(chars) if src else prior[1]
        end = self.textCursor().position()
        if 0 <= start < end <= start + 64:
            target = read(self.document(), start, end)
            if target == ((prior[3] if prior and not src else "") + chars):
                v.pending = (src or prior[0], start, end, target)
                v.idle.start()


def build(repo, approximate, active):
    books, terms, folders = repo.catalog(active)
    return books, terms, folders, Engine(books, terms.values(), approximate)


class Vocabulary:
    def __init__(self, win, button):
        self.win = win
        self.prefs = win.prefs
        self.repo = None
        self.engine = None
        self.books = {}
        self.terms = {}
        self.folders = {}
        self.pool = ThreadPoolExecutor(1)
        self.jobs = []
        self.timer = QTimer(win, interval=150)
        self.timer.timeout.connect(self.poll)
        self.idle = QTimer(win, interval=1500, singleShot=True)
        self.idle.timeout.connect(self.finish)
        self.pending = self.recent = None
        self.generation = 0
        self.button = button
        menu = QMenu(button)
        button.setMenu(menu)
        button.setPopupMode(button.ToolButtonPopupMode.MenuButtonPopup)
        menu.aboutToShow.connect(lambda: self.menu(menu))
        self.remember_action = QAction("Remember This Correction…", win)
        self.remember_action.triggered.connect(lambda: self.remember())
        win.addAction(self.remember_action)
        win.edit.vocabulary = self
        win.edit.setContextMenuPolicy(Qt.CustomContextMenu)
        win.edit.customContextMenuRequested.connect(self.context_menu)
        win.edit.document().contentsChange.connect(self.invalidate)
        from .cleanup_settings import action

        self.offer = action("Review repeated correction…", lambda: self.manage(2))
        self.offer.hide()
        win.statusBar().addPermanentWidget(self.offer)
        self.action_key()
        self.open()

    def open(self):
        try:
            self.repo = run(
                self.win, "Opening vocabulary", Repository, data_dir() / "vocabulary.sqlite3"
            )
            self.reload()
        except Exception:
            self.repo = None
            self.win.notice("Vocabulary unavailable. Check the local database or restore a backup.")

    def action_key(self):
        self.remember_action.setShortcut(self.prefs.get("learn_key"))

    def invalidate(self, *_):
        self.pending = self.recent = None

    def source(self, c):
        a, b = c.selectionStart(), c.selectionEnd()
        if not 0 < b - a <= 64:
            return
        p = self.win.speech.phrases
        if not p.owner.policy.review:
            return
        for e in reversed(p.history):
            if e.start <= a < b <= e.end and p.safe(e) and not e.result.commands:
                offset = len(read(p.doc, e.start, a))
                value = c.selectedText()
                if not boundary(e.result.text, offset, offset + len(value)):
                    return
                if e.decided:
                    return
                for change in e.result.applied:
                    if not change.term_id or value != change.after:
                        continue
                    position = change.start + sum(
                        len(x.after) - len(x.before)
                        for x in e.result.applied
                        if x.term_id and x.start < change.start
                    )
                    if e.start + width(e.result.text[:position]) == a:
                        value = change.before
                        break
                if not re.fullmatch(r"[\w’'-]+(?: [\w’'-]+){0,4}", value):
                    return
                # Map a selected surface form only when its raw source is unique.
                matches = re.findall(
                    r"(?<![\w'-])" + re.escape(value) + r"(?![\w'-])", e.result.original, re.I
                )
                if len(matches) == 1 and len(matches[0]) <= 64:
                    return matches[0]

    def finish(self):
        if not self.pending:
            return
        source, a, b, target = self.pending
        self.recent = self.pending
        self.pending = None
        if (
            self.prefs.get("learning")
            and self.repo
            and source != target
            and re.fullmatch(r"[\w’'-]{2,64}", target)
        ):
            self.enqueue(self.repo.learn, source, target)

    def enqueue(self, fn, *args):
        if len(self.jobs) >= 128:
            self.win.notice("Vocabulary statistics queue full. Some counts were skipped.")
            return
        self.jobs.append(self.pool.submit(fn, *args))
        self.timer.start()

    def poll(self):
        while self.jobs and self.jobs[0].done():
            try:
                result = self.jobs.pop(0).result()
                if result and result == (self.prefs.get("learn_limit"), "pending"):
                    self.offer.show()
            except Exception:
                self.win.notice("Could not save vocabulary statistics.")
        if not self.jobs:
            self.timer.stop()

    def close(self):
        self.idle.stop()
        self.finish()
        self.pool.shutdown()
        self.poll()

    def reload(self, active=True):
        if not self.repo:
            return
        self.books, self.terms, self.folders, self.engine = run(
            self.win, "Indexing vocabulary", build, self.repo, self.prefs.get("approximate"), active
        )
        self.full = not active or all(b.enabled for b in self.books.values())
        self.generation += 1
        self.button.setToolTip(
            f"Vocabulary · {sum(b.enabled for b in self.books.values())} enabled · Ctrl+Shift+V"
        )

    def save(self, **kwargs):
        try:
            run(self.win, "Saving vocabulary", lambda: self.repo.save(**kwargs))
            if set(kwargs) == {"terms"} and len(kwargs["terms"]) <= 100:
                for term in kwargs["terms"]:
                    if old := self.terms.get(term.id):
                        self.engine.update(old, remove=True)
                    self.terms[term.id] = term
                    self.engine.update(term)
                self.generation += 1
            elif (
                set(kwargs) == {"books"}
                and self.full
                and all(b.id in self.books for b in kwargs["books"])
            ):
                for b in kwargs["books"]:
                    self.books[b.id] = b
                self.generation += 1
                self.button.setToolTip(
                    f"Vocabulary · {sum(b.enabled for b in self.books.values())} enabled · Ctrl+Shift+V"
                )
            else:
                self.reload(False)
            return True
        except Exception:
            QMessageBox.warning(
                self.win, "Vocabulary", "Save failed. Check names, fields and available storage."
            )
            return False

    def menu(self, menu):
        menu.clear()
        menu.addAction("Manage vocabulary…", lambda: self.manage())
        menu.addAction(self.remember_action)
        menu.addSeparator()
        for b in self.books.values():
            a = menu.addAction(b.name.replace("&", "&&"))
            a.setCheckable(True)
            a.setChecked(b.enabled)
            a.triggered.connect(lambda on, b=b: self.save(books=[replace(b, enabled=on)]))

    def context_menu(self, pos):
        menu = self.win.edit.createStandardContextMenu()
        menu.addSeparator()
        menu.addAction(self.remember_action)
        menu.addAction("Manage vocabulary…", lambda: self.manage())
        menu.exec(self.win.edit.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def manage(self, tab=0):
        from .vocabulary import Manager

        if not self.repo:
            self.open()
        if not self.repo:
            return
        try:
            self.reload(False)
        except Exception:
            self.win.notice(
                "Cannot read the vocabulary database. Check or recover it before editing."
            )
            return
        dialog = Manager(self)
        dialog.tabs.setCurrentIndex(tab)
        self.offer.hide()
        dialog.exec()
        dialog.deleteLater()
        if any(not b.enabled for b in self.books.values()):
            self.reload()

    def remember(self, source=None, target="", term=None):
        from .vocabulary import Correction

        if not self.repo:
            self.win.notice("Vocabulary storage unavailable.")
            return False
        c = self.win.edit.textCursor()
        fix = False
        if source is None:
            if c.hasSelection():
                source = self.source(c)
                fix = bool(source)
                if not source:
                    target = c.selectedText()[:160]
            elif self.pending or self.recent:
                source, _, _, target = self.pending or self.recent
                self.pending = self.recent = None
        rev = self.win.edit.document().revision()
        dialog = Correction(self, term, source or "", target)
        ok = dialog.exec()
        apply_selection = dialog.apply.isChecked()
        dialog.deleteLater()
        if ok and self.save(terms=[dialog.value]):
            if (
                fix
                and apply_selection
                and self.win.edit.document().revision() == rev
                and self.source(c) == source
            ):
                write(c, dialog.value.preferred)
            return True
        return False

    def active(self):
        doc = self.win.docs.path
        return {
            i
            for i, b in self.books.items()
            if b.enabled
            and (not self.folders.get(i) or doc and Path(self.folders[i]) in doc.parents)
        }

    def apply(self, phrases, r, anchor, previous, following):
        d = phrases.owner
        profile = getattr(d, "session_profile", self.prefs.get("profile"))
        if (
            not self.engine
            or not self.engine.groups
            or profile not in self.prefs.get("vocab_profiles").split("|")
            or not r.text
            or "literal" in r.commands
            or r.operations
            or MARKUP.search(r.original)
            or TECH.search(r.original)
            or previous.count("`") % 2
        ):
            return
        e = phrases.last
        prefix = ""
        meta = r.metadata
        meta["vocabulary_generation"] = self.generation
        if (
            e
            and not r.commands
            and not e.result.commands
            and not e.result.metadata.get("vocabulary")
            and e.result.metadata.get("vocabulary_generation") == self.generation
            and e.result.metadata.get("session") == meta.get("session")
            and e.result.metadata["segment"] + 1 == meta["segment"]
            and not e.result.suffix
            and e.revision == phrases.doc.revision()
            and e.end == anchor.position()
            and not anchor.hasSelection()
            and phrases.safe(e)
        ):
            prefix = e.result.text[-256:]
        text = prefix + r.text
        cut = len(prefix)
        outcome = self.engine.match(
            text,
            profile=profile,
            previous=previous[: len(previous) - cut],
            following=following,
            books=self.active(),
            cut=cut,
        )
        if not outcome.hits:
            return
        begin = min(cut, min(h.start for h in outcome.hits))
        if begin < cut:
            tail = prefix[begin:]
            anchor.setPosition(e.end - width(tail), QTextCursor.KeepAnchor)
            meta["previous_segment"] = e.result.metadata["segment"]
            meta["raw"] = (
                e.result.metadata.get("raw", e.result.original) + " " + meta.get("raw", r.original)
            )
            r.original = tail + " " + r.original
            r.applied = [replace(c, start=c.start + len(tail)) for c in r.applied]
            r.suggestions = [replace(c, start=c.start + len(tail)) for c in r.suggestions]
            r.text = tail + r.text
        meta["vocabulary"] = True
        events = []
        for h in outcome.hits:
            t = h.term
            why = f"{self.books[t.book].name} · {h.reason} · {t.mode} · context " + (
                "satisfied" if t.qualified else "unrestricted"
            )
            c = Change("vocabulary", h.start - begin, text[h.start : h.end], t.preferred, why, t.id)
            if h.auto:
                r.applied.append(c)
                events.append((t.id, "uses"))
            else:
                r.suggestions.append(c)
        r.text = outcome.text[begin:]
        if events:
            self.enqueue(self.repo.count, events)

    def review(self, e, c, action):
        if action == "Remember":
            return (
                self.remember(c.before, c.after)
                if c and c.term_id
                else self.remember(e.result.original)
            )
        if not c or not c.term_id:
            return False
        t = self.terms.get(c.term_id)
        if action == "Reject":
            if c not in e.result.suggestions or c in e.decided:
                return False
            e.decided[c] = False
            self.enqueue(self.repo.count, [(c.term_id, "rejected")])
            return True
        if action == "Accept":
            if not t or t.preferred != c.after:
                return False
            return self.win.speech.phrases.adjust(e, c, True)
        if not t:
            return False
        if action == "Edit / move":
            return self.remember(term=t)
        return self.save(terms=[replace(t, mode=action, modified=now())])
