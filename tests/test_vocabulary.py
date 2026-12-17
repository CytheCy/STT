import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from stt.cleanup.models import profile
from stt.gui.phrases import span
from stt.gui.vocabulary import Correction, Discovery, Import, Manager
from stt.settings import DEFAULTS
from stt.vocabulary import transfer
from stt.vocabulary.extraction import extract
from stt.vocabulary.matching import Engine, diagnostics
from stt.vocabulary.models import PERSONAL, Book, Term
from stt.vocabulary.repository import Repository


def auto(target, *forms, **kw):
    return Term(target, forms, mode="Auto", **kw)


def engine(*terms, approx=False):
    return Engine({PERSONAL: Book(id=PERSONAL)}, terms, approx)


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "test.db")


def test_repository(repo, tmp_path):
    books, terms, folders = repo.catalog()
    assert list(books) == [PERSONAL] and terms == folders == {}
    b = Book("Universe", enabled=False)
    t = auto("New", "old", book=b.id)
    repo.save([b], [t], folders={b.id: "/tmp/project"})
    assert repo.catalog()[1][t.id] == t and not repo.catalog(True)[1]
    with pytest.raises(sqlite3.IntegrityError):
        repo.save([replace(b, name="Lost")], [replace(t, book="unavailable")])
    assert repo.catalog()[0][b.id] == b
    with pytest.raises(ValueError):
        repo.save(drop_books=[PERSONAL])
    repo.backup(tmp_path / "copy")
    repo.save(drop_books=[b.id])
    assert not repo.catalog()[1] and not repo.catalog()[2]
    assert Repository(tmp_path / "copy").catalog()[1] == {t.id: t}


def test_migrate(repo):
    t = auto("Qt")
    repo.save(terms=[t])
    with repo.connection(True) as db:
        db.execute("drop table learning")
        db.execute("drop table folders")
        db.execute("pragma user_version=1")
    assert Repository(repo.path).catalog()[1][t.id] == t
    with repo.connection(True) as db:
        db.execute("pragma user_version=99")
    with pytest.raises(ValueError):
        Repository(repo.path)


def test_corrupt(tmp_path):
    p = tmp_path / "bad"
    p.write_bytes(b"not sqlite")
    with pytest.raises(sqlite3.DatabaseError):
        Repository(p)
    assert p.read_bytes() == b"not sqlite"


def test_concurrent(repo):
    t = auto("One")
    repo.save(terms=[t])
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(repo.count, [[(t.id, "uses")]] * 10))
    repo.save(terms=[replace(t, notes="changed")])
    assert repo.catalog()[1][t.id].uses == 10


@pytest.mark.parametrize(
    "text,target",
    [
        ("tray are bee", "Tray RB"),
        ("I saw Trey R B, too", "I saw Tray RB, too"),
        ("🌞 TREY  R B’s", "🌞 Tray RB’s"),
        ("tray are bees", "tray are bees"),
        ("Ann's art", "ANN's ART"),
        ("annual artificial sample", "annual artificial sample"),
        ("don't", "don't"),
        ("won’t", "won’t"),
        ("pre-art", "pre-art"),
        ("artifacts", "artifacts"),
        ("CAFE\u0301", "Café"),
        ("Straße", "Road"),
        ("ß", "ß"),
        ("Sam. Sampler", "SAM. Sampler"),
        ("draw, lee", "Drawlly"),
        ("draw-lee", "Drawlly"),
        ("draw. lee", "draw. lee"),
        ("New YOrk", "New YOrk"),
        ("New York", "NY"),
        ("x_Ann", "x_Ann"),
        ("Q   T", "Q   T"),
        ("Q T", "Qt"),
        ("pie side six!", "PySide6!"),
    ],
)
def test_match(text, target):
    e = engine(
        auto("Tray RB", "tray are bee", "Trey R B"),
        auto("ANN", "Ann"),
        auto("ART", "art"),
        auto("SAM", "Sam"),
        auto("NO", "don", "won"),
        auto("Café", "café"),
        auto("Road", "strasse"),
        auto("letter", "s"),
        auto("Drawlly", "draw lee", punctuation=True),
        auto("NY", "New York", sensitive=True),
        auto("Qt", "Q T", spacing=False),
        auto("PySide6", "pie side six"),
    )
    assert e.match(text).text == target


def test_priority():
    a = auto("Thrive", "thrive")
    b = auto("Long", "thrive AI")
    c = auto("Second", "thrive AI")
    assert engine(a, b).match("thrive AI").text == "Long"
    r = engine(a, b, c).match("thrive AI")
    assert (
        r.text == "thrive AI" and len(r.hits) == 2 and all(h.reason == "conflict" for h in r.hits)
    )
    books = {PERSONAL: Book(id=PERSONAL), "p": Book("Project", "p", 5)}
    e = Engine(books, [a, b, replace(c, book="p")])
    assert e.match("thrive AI").text == "Second"
    assert e.match("thrive AI", books={PERSONAL}).text == "Long"
    assert (
        engine(a, auto("Specific", "thrive", before="We")).match("We thrive").text == "We Specific"
    )


def test_loops():
    terms = [auto("A", "B"), auto("B", "A"), auto("C", "B")]
    assert {msg for _, msg in diagnostics(terms)} >= {"circular", "conflict or shadow"}
    assert engine(*terms[:2]).match("B A B").text == "A B A"
    assert engine(auto("Y", "X"), auto("Z", "Y")).match("X").text == "Y"


@pytest.mark.parametrize(
    "text,yes",
    [
        ("With Captain cream today", True),
        ("Captain cream today", False),
        ("With cream today", False),
        ("With Captain cream", False),
        ("With Captain cream today coffee", False),
        ("With Captain cream today and coffee", True),
        ("With our Captain cream today", False),
    ],
)
def test_context(text, yes):
    t = Term(
        "Crem",
        ("cream",),
        before="Captain",
        after="today",
        nearby="With",
        exclude="coffee",
        radius=2,
        profile="Fiction",
        mode="Context",
    )
    assert ("Crem" in engine(t).match(text, profile="Fiction").text) == yes
    assert engine(t).match(text).text == text


def test_approx():
    t = auto("Drawlly", "draw lee")
    r = engine(t, approx=True).match("Drawley")
    assert r.text == "Drawley" and r.hits[0].reason == "one edit" and not r.hits[0].auto
    assert not engine(t).match("Drawley").hits
    assert not engine(t, approx=True).match("drawley").hits


def test_incremental():
    e = engine(*(auto(f"Foo{i}", f"bar {i}") for i in range(10000)))
    t = auto("Special", "bar 9999")
    assert e.match("bar 9999").text == "Foo9999"
    e.update(t)
    assert e.match("bar 9999").text == "bar 9999"
    e.update(t, True)
    assert e.match("bar 9999").text == "Foo9999"


def test_learning(repo):
    assert repo.learn("draw lee", "Drawlly") == (1, "pending")
    repo.learn("draw lee", "Drawlly", "never")
    assert repo.learn("draw lee", "Drawlly") == (1, "never")
    repo.learn(state="clear")
    assert not repo.history()
    with pytest.raises(ValueError):
        repo.learn("a " * 40, "s")


def test_transfer(repo, tmp_path):
    t = auto("Blue_Book", "blue book", "blue b", notes="’👌", accepted=4)
    b = Book("Novel", priority=10)
    p = profile()
    p.prefix = "Wake"
    p.fillers = {"eh": "Auto"}
    p.dash = True
    p.disabled = ["undo that"]
    prefs = {
        **DEFAULTS,
        "custom": p.dump(),
        "profile": "Fiction",
        "size": 22,
        "mic": "secret",
        "threads": 7,
        "recent": "private",
    }
    data = transfer.settings(prefs, [*transfer.GROUPS, *transfer.CUSTOM])
    file = tmp_path / "out.json"
    transfer.dump(file, [Book(id=PERSONAL), b], [t, replace(t, id="copy", book=b.id)], data)
    assert all(x not in file.read_text() for x in ("secret", "threads", "private"))
    bundle = transfer.load(file)
    values = transfer.merge_settings(DEFAULTS, bundle.preferences)
    assert values["custom"] == p.dump() and values["size"] == 22
    books, terms, _ = transfer.plan(bundle, *repo.catalog()[:2])
    repo.save(books, terms, stats=True)
    assert repo.catalog()[1][t.id] == t and repo.catalog()[0][b.id] == b
    assert transfer.plan(bundle, *repo.catalog()[:2])[1] == []
    bundle.terms = [replace(t, forms=("more",))]
    assert "more" in transfer.plan(bundle, *repo.catalog()[:2], "Merge")[1][0].forms
    assert transfer.plan(bundle, *repo.catalog()[:2], "Replace")[1] == bundle.terms


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "null",
        "[]",
        '{"version":2}',
        json.dumps(dict(version=1, terms=[], books=[], settings={"mic": "x"})),
        json.dumps(dict(version=1, terms=[{}], books=[], settings={})),
    ],
)
def test_bad_files(tmp_path, text):
    path = tmp_path / "bad.json"
    path.write_text(text)
    with pytest.raises(ValueError):
        transfer.load(path)


def test_csv(tmp_path):
    path = tmp_path / "terms.csv"
    t = Term("=name", ("hi, world", "there"), notes="'ok", category="@something")
    transfer.dump(path, [], [t])
    assert "'=name" in path.read_text() and "'@something" in path.read_text()
    other = transfer.load(path).terms[0]
    assert (other.preferred, other.forms, other.notes) == (t.preferred, t.forms, t.notes)
    path = tmp_path / "terms.txt"
    path.write_text("Café\n" + "x" * 200)
    bundle = transfer.load(path)
    assert bundle.invalid == [2]
    with pytest.raises(ValueError):
        transfer.plan(bundle, {}, {})


def test_extraction(tmp_path):
    for i in range(2):
        (tmp_path / f"{i}.md").write_text(
            "# Heading\nHe saw Orin Vale near SkyHook and QLX.\n\n```\nCodeOnly\n```\nhttps://EXAMPLE.ORG\n"
        )
    cancel = Event()
    data = {c.name: c for c in extract([tmp_path], cancel, lambda *x: None)}
    assert data["Orin Vale"].documents == 2 and data["SkyHook"].count == 2
    assert not {"CodeOnly", "EXAMPLE", "Heading", "He"} & data.keys()
    cancel.set()
    assert not extract([tmp_path], cancel, lambda *x: None)


@pytest.fixture
def speech(window):
    s = window.speech
    s.anchor = window.edit.textCursor()
    s.session_profile = "Clean Dictation"
    return s


def say(s, text):
    e = s.phrases.last
    msg = dict(session="one", segment=e.result.metadata["segment"] + 1 if e else 0, text=text)
    s.phrases.commit(msg)
    return msg["cleanup"]


def test_cross(window, speech):
    window.vocabulary.save(terms=[auto("Tray RB", "tray are bee")])
    say(speech, "I spoke to Tray")
    r = say(speech, "are bee this morning.")
    assert window.docs.content() == "I spoke to Tray RB this morning."
    assert r.metadata["previous_segment"] == 0
    window.edit.undo()
    assert window.docs.content() == "I spoke to Tray"
    window.edit.redo()
    assert window.docs.content() == "I spoke to Tray RB this morning."


def test_manual(window, speech):
    window.vocabulary.save(terms=[auto("Tray RB", "tray are bee")])
    say(speech, "I spoke to Tray")
    e = speech.phrases.last
    span(window.edit.document(), 1, 1).insertText("!")
    say(speech, "are bee")
    assert window.docs.content() == "I! spoke to Tray are bee"
    assert not speech.phrases.restore(e)


def test_review(window, speech):
    v = window.vocabulary
    v.save(
        terms=[
            auto("PySide6", "pie side six"),
            Term("Qt6", ("q t six",)),
            auto("OpenAI", "open ai"),
        ]
    )
    r = say(speech, "Use pie side six with q t six from open ai.")
    assert window.docs.content() == "Use PySide6 with q t six from OpenAI."
    e = speech.phrases.last
    window.review()
    review = window.review_window
    review.changes.setCurrentRow(len(r.applied))
    review.vocab_action.setCurrentText("Accept")
    review.vocab()
    assert "Qt6" in window.docs.content()
    for i, c in enumerate(r.applied):
        if c.term_id:
            assert speech.phrases.restore(e, i)
    assert window.docs.content() == "Use pie side six with Qt6 from open ai."
    window.edit.undo()
    assert not speech.phrases.restore(e)


def test_commands(window, speech):
    window.vocabulary.save(
        terms=[auto("Computer delete last paragraph", "trigger"), auto("Danger", "hello")]
    )
    assert not say(speech, "trigger").operations
    assert window.docs.content() == "Computer delete last paragraph"
    assert say(speech, "Computer literal hello").text.strip() == "hello"
    assert say(speech, "hello period").text.strip() == "Danger."
    assert "Danger" not in say(speech, "# hello").text
    speech.session_profile = "Verbatim"
    speech.policy = profile("Verbatim")
    assert say(speech, "hello").text.strip() == "hello"
    window.prefs.set("vocab_profiles", "Verbatim")
    assert say(speech, "hello").text.strip() == "Danger"


def test_teach(qtbot, window, speech):
    v = window.vocabulary
    say(speech, "I saw draw lee")
    window.edit.setTextCursor(span(window.edit.document(), 6, 14))
    qtbot.keyClicks(window.edit, "Drawlly")
    assert window.docs.content() == "I saw Drawlly"
    assert v.pending and v.pending[0] == "draw lee"
    assert not v.repo.history()

    def approve():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, Correction)
        assert dialog.preferred.text() == "Drawlly" and dialog.source.text() == "draw lee"
        dialog.mode.setCurrentText("Auto")
        dialog.accept()

    QTimer.singleShot(50, approve)
    qtbot.keyClick(window.edit, Qt.Key_L, Qt.ControlModifier | Qt.ShiftModifier)
    assert say(speech, "draw lee").text.strip() == "Drawlly"


def test_pending(qtbot, window, speech):
    window.prefs.set("learning", True)
    v = window.vocabulary
    for _ in range(3):
        say(speech, "I saw draw lee")
        end = speech.anchor.position()
        window.edit.setTextCursor(span(window.edit.document(), end - 8, end))
        qtbot.keyClicks(window.edit, "Drawlly")
        v.finish()
    qtbot.waitUntil(lambda: len(v.repo.history()) == 1 and v.repo.history()[0][2] == 3)
    assert not v.terms
    window.edit.selectAll()
    qtbot.keyClicks(window.edit, "new")
    v.finish()
    assert not v.pending


def test_manager(window, qtbot, tmp_path):
    v = window.vocabulary
    t = auto("Blue_Book", "blue book")
    v.save(terms=[t])
    dialog = Manager(v)
    qtbot.addWidget(dialog)
    dialog.resize(660, 480)
    dialog.show()
    dialog.search.setText("zzz")
    dialog.filter_rows()
    assert dialog.table.rows.rowCount() == 0
    dialog.sample.setPlainText("blue book")
    dialog.test()
    assert dialog.result.toPlainText().startswith("Blue_Book") and not window.docs.content()
    dialog.approx.click()
    assert v.prefs.get("approximate")
    other = Import(dialog, transfer.Bundle([], [replace(t, preferred="Test")], {}, []), {}, False)
    other.policy.setCurrentIndex(2)
    other.table.selectRow(0)
    other.accept()
    assert other.proposal[1][0].preferred == "Test"
    assert dialog.backup(False)
    assert transfer.load(v.repo.path.with_name("previous.json")).terms == [t]
    assert not Discovery(dialog, []).table.rows.rowCount()


def test_folder(window, speech, tmp_path):
    v = window.vocabulary
    b = Book("Folder")
    v.save(books=[b], terms=[auto("ABC", "test", book=b.id)], folders={b.id: str(tmp_path)})
    assert say(speech, "test").text == "Test"
    window.docs.path = tmp_path / "x.md"
    assert say(speech, "test").text.strip() == "ABC"
    v.save(books=[replace(b, enabled=False)])
    assert say(speech, "test").text.strip() == "test"
    assert window.docs.content() == "Test ABC test"


def test_discover_workflow(window, qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    path = tmp_path / "novel.md"
    path.write_text("Visit Veldrin tomorrow. Goodbye Veldrin today.")
    m = Manager(window.vocabulary)
    qtbot.addWidget(m)
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *args: ([str(path)], ""))

    def approve(dialog):
        assert not window.vocabulary.terms
        dialog.table.selectRow(0)
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(Discovery, "exec", approve)
    m.discover(False)
    (t,) = window.vocabulary.terms.values()
    assert t.preferred == "Veldrin" and not t.forms and t.mode == "Suggest"


def test_menu(window, qtbot, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QPushButton

    v = window.vocabulary
    m = Manager(v)
    qtbot.addWidget(m)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("Universe", True))
    button = next(w for w in m.findChildren(QPushButton) if w.text() == "Dictionary")
    button.menu().actions()[0].trigger()
    assert len(v.books) == 2
    assert v.books[m.book.currentData()].name == "Universe"
    assert v.save(terms=[auto("Qt6", "q t six")])
    m.book.setCurrentIndex(0)
    m.refresh()
    m.table.selectRow(0)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Universe", True))
    m.bulk("Copy")
    assert len(v.terms) == 2
    m.table.selectRow(0)
    m.bulk("Disabled")
    assert len([t for t in v.terms.values() if t.mode == "Disabled"]) == 1
    v.menu(v.button.menu())
    v.button.menu().actions()[-1].trigger()
    assert sum(b.enabled for b in v.books.values()) == 1


def test_profile_dialog(window, qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    v = window.vocabulary
    m = Manager(v)
    qtbot.addWidget(m)
    b = Book("Ship", priority=9, enabled=False)
    t = auto("Airlock", "air lock", book=b.id)
    path = tmp_path / "transport.json"
    transfer.dump(path, [b], [t], {"size": 24})
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))

    def approve(dialog):
        dialog.settings.setChecked(True)
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(Import, "exec", approve)
    m.import_file(True)
    assert v.prefs.get("size") == 24 and v.books[b.id] == b and v.terms[t.id] == t
    monkeypatch.setattr("stt.gui.vocabulary.confirm", lambda *args: True)
    m.import_file(True, True)
    assert v.prefs.get("size") == DEFAULTS["size"] and not v.terms


def test_disabled_and_malformed_terms(repo):
    for t in [
        auto("", "abc"),
        auto("abc", "a", "A"),
        Term("No", mode="Context"),
        Term("No", radius=-5),
        Term("No", notes="\x00"),
    ]:
        with pytest.raises(ValueError):
            repo.save(terms=[t])
    assert not repo.catalog()[1]
    assert not engine(Term("No", ("test",), mode="Disabled")).match("test").hits


def test_review_conflict(window, speech):
    v = window.vocabulary
    v.save(terms=[auto("Choice", "test"), auto("Another", "test")])
    r = say(speech, "test")
    assert r.text == "Test"
    e = speech.phrases.last
    a, b = r.suggestions
    assert v.review(e, a, "Reject")
    assert v.review(e, b, "Accept")
    assert window.docs.content() == b.after
    assert not v.review(e, a, "Accept")


def test_no_learn_paste(window, speech, qtbot):
    from PySide6.QtCore import QMimeData

    v = window.vocabulary
    v.prefs.set("learning", True)
    say(speech, "draw lee")
    window.edit.selectAll()
    data = QMimeData()
    data.setText("Drawlly")
    window.edit.insertFromMimeData(data)
    assert not v.pending
    window.edit.selectAll()
    qtbot.keyClicks(window.edit, "Drawing")
    v.finish()
    assert not v.pending and not v.repo.history()


def test_safe_selection(window, speech, monkeypatch):
    v = window.vocabulary
    say(speech, "draw lee")
    window.edit.selectAll()

    def approve(dialog):
        assert dialog.source.text() == "draw lee"
        dialog.preferred.setText("Drawlly")
        dialog.mode.setCurrentText("Auto")
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(Correction, "exec", approve)
    assert v.remember()
    assert window.docs.content() == "Drawlly"
    window.edit.undo()
    assert window.docs.content() == "Draw lee"


def test_profile_same_spelling_multiple_contexts(repo, tmp_path):
    a = auto("Cy", "sigh", before="Officer")
    b = auto("Cy", "si", before="Ensign")
    file = tmp_path / "profile.json"
    transfer.dump(file, [Book(id=PERSONAL)], [a, b])
    books, terms, _ = transfer.plan(transfer.load(file), *repo.catalog()[:2])
    repo.save(books, terms)
    assert set(repo.catalog()[1]) == {a.id, b.id}


def test_diagnostics_and_ties():
    rules = [auto("A", "B"), auto("B", "C"), auto("C", "A")]
    assert any(problem == "circular" for _, problem in diagnostics(rules))
    t = auto("A", "b")
    for pair in [(t, replace(t, id="b", mode="Suggest")), (replace(t, id="a", mode="Suggest"), t)]:
        assert engine(*pair).match("b").text == "b"
    with pytest.raises(ValueError):
        auto("wrong", "draw, lee", "draw lee", punctuation=True).validate()


def test_reject_stale_suggestion(window, speech):
    v = window.vocabulary
    v.save(terms=[Term("Qt", ("queue tee",))])
    r = say(speech, "Try queue tee")
    e = speech.phrases.last
    span(window.edit.document(), 5, 6).insertText("x")
    assert not v.review(e, r.suggestions[0], "Accept")
    assert window.docs.content() == "Try qxeue tee"


def test_session_and_activation_guards(window, speech):
    v = window.vocabulary
    v.save(terms=[auto("Name", "alias term")])
    say(speech, "First alias")
    v.save(books=[replace(v.books[PERSONAL], priority=3)])
    say(speech, "term")
    say(speech, "second alias")
    speech.phrases.commit(dict(segment=3, session="two", text="term"))
    assert window.docs.content() == "First alias term second alias term"


def test_before_and_after_without_recursion(window, speech):
    window.vocabulary.save(
        terms=[auto("Computer", "alias"), auto("Nested", "Computer scratch that")]
    )
    say(speech, "alias")
    say(speech, "scratch that")
    assert window.docs.content() == "Computer scratch that"


def test_frozen_corpus(monkeypatch):
    from hashlib import sha256
    from pathlib import Path

    base = Path(__file__).resolve().parents[1] / "benchmarks"
    monkeypatch.syspath_prepend(str(base))
    from vocabulary_eval import evaluate

    assert (
        sha256((base / "vocabulary_cases.jsonl").read_bytes()).hexdigest()
        == "fe329ff3e66ba5d233ac34b6d2276131f79d6584197a7999594dcf410b205a9c"
    )
    held = evaluate("held")
    assert held["expected"] == held["correct"] == 132 and held["false"] == 0
    assert held["protected"] == held["protected_ok"] == 19
