"""Local vocabulary dialogs. Table rows are data, never persistent widgets."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from itertools import islice
from pathlib import Path
from threading import Event

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stt.cleanup.models import PROFILES
from stt.vocabulary import transfer
from stt.vocabulary.extraction import extract
from stt.vocabulary.matching import Engine, diagnostics
from stt.vocabulary.models import MODES, PERSONAL, Book, Term, key, now, uid

from .cleanup_settings import action, combo, note
from .jobs import run


def capture_controls(v, layout):
    if v.win.speech.session:
        stop = action("Stop dictation", v.win.speech.stop)
        v.win.speech.finished.connect(stop.hide)
        layout.addWidget(stop)


def size(dialog, w=760, h=540):
    dialog.resize(QSize(w, h).boundedTo(dialog.screen().availableGeometry().size()))


def page(tabs, name):
    w = QWidget()
    tabs.addTab(w, name)
    return QVBoxLayout(w)


def line(layout, *widgets):
    row = QHBoxLayout()
    for w in widgets:
        row.addWidget(w)
    layout.addLayout(row)
    return row


def scroll(layout):
    area = QScrollArea()
    area.setWidgetResizable(True)
    w = QWidget()
    area.setWidget(w)
    layout.addWidget(area)
    form = QFormLayout(w)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.WrapLongRows)
    return form


def buttons(dialog, layout, label="Save"):
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.button(QDialogButtonBox.Ok).setText(label)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    layout.addWidget(box)


def choose_books(v, current=PERSONAL, all_books=False):
    box = QComboBox()
    box.setAccessibleName("Dictionary")
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(12)
    if all_books:
        box.addItem("All dictionaries", None)
    for b in v.books.values():
        box.addItem(b.name, b.id)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


def check(label, on):
    w = QCheckBox(label)
    w.setChecked(on)
    return w


def number(value, low=1, high=32):
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    return box


def popup(label, actions):
    button = QPushButton(label)
    menu = QMenu(button)
    for title, fn in actions.items():
        menu.addAction(title, fn)
    button.setMenu(menu)
    return button


def confirm(parent, text):
    return (
        QMessageBox.question(
            parent,
            "Confirm changes",
            text,
            QMessageBox.Yes | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        == QMessageBox.Yes
    )


def preview(engine, text, profile, active):
    out = engine.match(text[:4096], books=active, profile=profile, preview=True)
    return "\n".join(
        [
            out.text,
            "",
            *out.trace,
            *[
                f"{'Apply' if h.auto else 'Suggest'} · {h.reason} → {h.term.preferred}"
                for h in out.hits
            ],
        ]
    )


class Correction(QDialog):
    def __init__(self, v, term=None, source="", target=""):
        super().__init__(v.win)
        self.v = v
        self.term = t = term or Term(target, origin="Correction" if source else "Manual")
        self.setWindowTitle("Edit vocabulary" if term else "Remember This Correction")
        size(self, 540, 570)
        layout = QVBoxLayout(self)
        capture_controls(v, layout)
        self.source = QLineEdit(source or (t.forms[0] if t.forms else ""))
        self.preferred = QLineEdit(t.preferred)
        self.preferred.setPlaceholderText("Preferred spelling")
        self.book = choose_books(v, t.book)
        self.mode = combo(MODES)
        self.mode.setCurrentText(t.mode)
        self.apply = check("Correct the current selection too", True)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        form = scroll(page(tabs, "Correction"))
        form.addRow("Recognized as", self.source)
        form.addRow("Preferred text", self.preferred)
        form.addRow("Dictionary", self.book)
        form.addRow("Behavior", self.mode)
        note(
            form,
            "Suggest keeps the original. Choose Auto for approved replacements or Context to require restrictions.",
        )
        self.forms = QPlainTextEdit("\n".join(t.forms[1:]))
        self.forms.setPlaceholderText("One per line")
        self.forms.setMaximumHeight(96)
        form.addRow("Additional forms", self.forms)
        self.sample = QLineEdit(self.source.text() or t.preferred)
        form.addRow(action("Test entry", self.test), self.sample)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(95)
        form.addRow(self.output)
        self.apply.setVisible(
            bool(source and not target and not term and v.win.edit.textCursor().hasSelection())
        )
        form.insertRow(4, self.apply)
        form = scroll(page(tabs, "Matching and context"))
        self.fields = {}
        for name, label in (
            ("sensitive", "Case sensitive"),
            ("whole", "Whole words"),
            ("spacing", "Normalize spaces"),
            ("punctuation", "Allow comma, dash or semicolon separators"),
        ):
            self.fields[name] = w = check(label, getattr(t, name))
            form.addRow(w)
        for name, label in (
            ("before", "Preceding phrase"),
            ("after", "Following phrase"),
            ("nearby", "Any nearby word"),
            ("exclude", "Exclude nearby words"),
            ("category", "Category"),
            ("notes", "Notes"),
        ):
            self.fields[name] = w = QLineEdit(getattr(t, name))
            form.addRow(label, w)
        self.radius = number(t.radius)
        form.addRow("Range in words", self.radius)
        self.profile = combo(["All profiles", *PROFILES])
        self.profile.setCurrentText(t.profile)
        form.addRow("Profile", self.profile)
        note(form, "Use spaces between nearby words. Restrictions also apply to suggestions.")
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons(self, layout)
        if source:
            self.preferred.setFocus()

    def collect(self):
        forms = tuple(
            f.strip()
            for f in [self.source.text(), *self.forms.toPlainText().splitlines()]
            if f.strip()
        )
        t = replace(
            self.term,
            preferred=self.preferred.text().strip(),
            forms=forms,
            mode=self.mode.currentText(),
            book=self.book.currentData(),
            radius=self.radius.value(),
            profile=self.profile.currentText() if self.profile.currentIndex() else "",
            modified=now(),
            **{
                k: w.isChecked() if isinstance(w, QCheckBox) else w.text()
                for k, w in self.fields.items()
            },
        )
        try:
            t.validate()
        except ValueError:
            self.error.setText(
                "Check preferred text, duplicate forms, lengths and required context."
            )
            return
        self.error.clear()
        return t

    def test(self):
        if t := self.collect():
            engine = Engine(
                {t.book: replace(self.v.books[t.book], enabled=True)},
                [t],
                self.v.prefs.get("approximate"),
            )
            self.output.setPlainText(
                preview(
                    engine, self.sample.text(), t.profile or self.v.prefs.get("profile"), {t.book}
                )
            )

    def accept(self):
        if t := self.collect():
            self.value = t
            super().accept()


class Rows(QAbstractTableModel):
    def __init__(self, view, headers):
        super().__init__(view)
        self.headers = headers
        self.rows = []
        self.order = None

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def data(self, index, role=Qt.DisplayRole):
        if role in (Qt.DisplayRole, Qt.ToolTipRole) and index.isValid():
            return self.rows[index.row()][index.column()]

    def headerData(self, i, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return self.headers[i] if orientation == Qt.Horizontal else i + 1

    def sort(self, column, order):
        self.order = (column, order)
        self.load(self.rows)

    def load(self, rows):
        self.beginResetModel()
        self.rows = rows
        if self.order:
            column, order = self.order
            self.rows.sort(key=lambda r: r[column], reverse=order == Qt.DescendingOrder)
        self.endResetModel()


class Table(QTableView):
    def __init__(self, headers):
        super().__init__()
        self.setAccessibleName(headers[0])
        self.rows = Rows(self, headers)
        self.setModel(self.rows)
        self.setSelectionBehavior(QTableView.SelectRows)
        self.setSelectionMode(QTableView.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.verticalHeader().hide()
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.AscendingOrder)
        self.horizontalHeader().setDefaultSectionSize(135)
        self.setColumnWidth(0, 175)

    def selected(self):
        return [self.rows.rows[i.row()][-1] for i in self.selectionModel().selectedRows()]


def catalog_rows(books, terms):
    return [
        (
            t.preferred,
            ", ".join(t.alternatives),
            books[t.book].name,
            t.mode,
            t.category,
            t.uses,
            t.last,
            t.accepted,
            t.rejected,
            key(" ".join([t.preferred, *t.forms, t.category, t.notes])),
            t,
        )
        for t in terms.values()
    ]


class Manager(QDialog):
    def __init__(self, v):
        super().__init__(v.win)
        self.v = v
        self.setWindowTitle("Vocabulary — STT")
        size(self, 900, 590)
        layout = QVBoxLayout(self)
        capture_controls(v, layout)
        self.tabs = tabs = QTabWidget()
        layout.addWidget(tabs)
        main = page(tabs, "Dictionaries")
        self.book = choose_books(v, None, True)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search vocabulary")
        self.search.setPlaceholderText("Search terms, forms, notes or categories")
        self.filter = combo(["All behaviors", *MODES])
        self.filter.setAccessibleName("Filter behavior")
        self.table = Table(
            [
                "Preferred text",
                "Recognized forms",
                "Dictionary",
                "Behavior",
                "Category",
                "Uses",
                "Last used",
                "Accepted",
                "Rejected",
            ]
        )
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        line(
            main,
            self.book,
            popup(
                "Dictionary",
                {
                    k: lambda k=k: self.dictionary(k)
                    for k in (
                        "New",
                        "Rename",
                        "Duplicate",
                        "Enable / disable",
                        "Set priority",
                        "Restrict to folder",
                        "Remove folder restriction",
                        "Delete",
                    )
                },
            ),
            action("Check conflicts", self.audit),
        )
        line(main, self.search, self.filter)
        main.addWidget(self.table)
        main.addWidget(self.info)
        line(
            main,
            action("Add…", self.add),
            action("Edit…", self.edit),
            popup(
                "Selected",
                {
                    k: lambda k=k: self.bulk(k)
                    for k in ("Duplicate", "Copy", "Move", "Disabled", "Suggest", "Auto", "Delete")
                },
            ),
            popup(
                "Discover",
                {
                    "Choose files…": lambda: self.discover(False),
                    "Choose folder…": lambda: self.discover(True),
                },
            ),
        )
        self.table.doubleClicked.connect(lambda: self.edit())
        self.delay = QTimer(self, interval=140, singleShot=True)
        self.delay.timeout.connect(self.filter_rows)
        self.search.textChanged.connect(lambda: self.delay.start())
        self.book.currentIndexChanged.connect(self.filter_rows)
        self.filter.currentIndexChanged.connect(self.filter_rows)
        test = page(tabs, "Test")
        self.sample = QPlainTextEdit()
        self.sample.setPlaceholderText("Recognized text · first 4,096 characters")
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        test.addWidget(self.sample)
        line(test, action("Test active dictionaries", self.test))
        test.addWidget(self.result)
        learn = page(tabs, "Learning")
        self.learning = check("Offer repeated typed corrections", v.prefs.get("learning"))
        self.limit = number(v.prefs.get("learn_limit"), 2, 20)
        line(learn, self.learning, QLabel("Threshold"), self.limit)
        self.learn_table = Table(["Recognized", "Preferred", "Count", "Decision"])
        learn.addWidget(self.learn_table)
        line(
            learn,
            action("Remember…", lambda: self.decide("accepted")),
            popup(
                "Decision",
                {
                    "Ignore": lambda: self.decide("ignored"),
                    "Reject": lambda: self.decide("rejected"),
                    "Never suggest": lambda: self.decide("never"),
                },
            ),
            action("Clear history", lambda: self.decide("clear")),
        )
        self.learning.toggled.connect(lambda x: v.prefs.set("learning", x))
        self.limit.valueChanged.connect(lambda x: v.prefs.set("learn_limit", x))
        form = scroll(page(tabs, "Options"))
        note(
            form, "Enable vocabulary independently for each profile. Changes affect future results."
        )
        self.options = {}
        for p in PROFILES:
            self.options[p] = w = check(p, p in v.prefs.get("vocab_profiles").split("|"))
            form.addRow(w)
            w.clicked.connect(self.options_changed)
        self.approx = check("Offer similar spellings in review", v.prefs.get("approximate"))
        form.addRow(self.approx)
        self.approx.clicked.connect(self.options_changed)
        self.shortcut = combo(transfer.SHORTCUTS)
        self.shortcut.setCurrentText(v.prefs.get("learn_key"))
        self.shortcut.activated.connect(self.options_changed)
        form.addRow("Remember shortcut", self.shortcut)
        form = scroll(page(tabs, "Transfer"))
        note(
            form,
            "Dictionary export uses the current dictionary filter. JSON preserves rules and identifiers. CSV and text imports start in Suggest mode.",
        )
        form.addRow(
            action("Import dictionaries…", self.import_file),
            action("Export dictionaries…", self.export),
        )
        note(
            form,
            "Portable profiles include selected preferences and dictionaries. Keep exported files private. Imports replace only reviewed settings.",
        )
        form.addRow(
            action("Import User Profile…", lambda: self.import_file(True)),
            action("Export User Profile…", lambda: self.export(True)),
        )
        form.addRow(
            action("Backup Current Profile", self.backup),
            action("Restore Previous Profile…", lambda: self.import_file(True, True)),
        )
        layout.addWidget(action("Close", self.accept))
        self.refresh()

    def options_changed(self):
        v = self.v
        v.prefs.set("learn_key", self.shortcut.currentText())
        v.action_key()
        v.prefs.set("vocab_profiles", "|".join(k for k, w in self.options.items() if w.isChecked()))
        v.prefs.set("approximate", self.approx.isChecked())
        v.reload(False)

    def refresh(self):
        v = self.v
        self.rows = run(self, "Preparing entries", catalog_rows, v.books, v.terms)
        i = self.book.currentData()
        self.book.blockSignals(True)
        self.book.clear()
        self.book.addItem("All dictionaries", None)
        for b in v.books.values():
            self.book.addItem(("✓ " if b.enabled else "○ ") + b.name, b.id)
        self.book.setCurrentIndex(max(0, self.book.findData(i)))
        self.book.blockSignals(False)
        self.filter_rows()
        self.learn_table.rows.load([(*r, r) for r in run(self, "Reading history", v.repo.history)])

    def filter_rows(self):
        b = self.book.currentData()
        q = key(self.search.text())
        mode = self.filter.currentText() if self.filter.currentIndex() else None
        rows = [
            r
            for r in self.rows
            if (not b or r[-1].book == b) and (not mode or r[3] == mode) and q in r[-2]
        ]
        self.table.rows.load(rows)
        self.info.setText(
            f"{len(rows):,} "
            + ("entry" if len(rows) == 1 else "entries")
            + (
                f"   ·   Priority {self.v.books[b].priority}   ·   "
                + (self.v.folders.get(b) or "All folders")
                if b
                else ""
            )
        )

    def test(self):
        v = self.v
        name = v.prefs.get("profile")
        if name not in v.prefs.get("vocab_profiles").split("|"):
            self.result.setPlainText("Vocabulary is off for " + name)
            return
        self.result.setPlainText(preview(v.engine, self.sample.toPlainText(), name, v.active()))

    def audit(self):
        findings = run(
            self,
            "Checking conflicts",
            lambda: list(islice(diagnostics(self.v.terms.values()), 501)),
        )
        dialog = QDialog(self)
        dialog.setWindowTitle("Potential conflicts · first 500")
        size(dialog, 520, 420)
        layout = QVBoxLayout(dialog)
        output = QPlainTextEdit(
            "\n".join(f"{s} · {k}" for s, k in findings[:500]) or "No conflicts found."
        )
        output.setReadOnly(True)
        layout.addWidget(output)
        dialog.exec()

    def dictionary(self, op):
        i = self.book.currentData()
        b = self.v.books.get(i)
        if not b and op != "New":
            self.info.setText("Choose one dictionary first.")
            return
        if op == "Delete":
            if i == PERSONAL:
                self.info.setText("Personal is permanent.")
                return
            if not confirm(
                self, "Delete this dictionary and its entries after backing up?"
            ) or not self.backup(False):
                return
            self.v.save(drop_books=[i])
        elif op in ("Restrict to folder", "Remove folder restriction"):
            path = ""
            if op == "Restrict to folder":
                path = QFileDialog.getExistingDirectory(self, "Choose project folder")
                if not path:
                    return
            self.v.save(folders={i: path})
        else:
            terms = []
            if op == "Set priority":
                n, ok = QInputDialog.getInt(
                    self, "Dictionary", "Higher numbers win", b.priority, -1000, 1000
                )
                if not ok:
                    return
                b = replace(b, priority=n)
            elif op == "Enable / disable":
                b = replace(b, enabled=not b.enabled)
            else:
                name, ok = QInputDialog.getText(self, op, "Dictionary name")
                if not ok or not name.strip():
                    return
                if op == "New":
                    b = Book(name)
                elif op == "Duplicate":
                    b = replace(b, id=uid(), name=name, enabled=False)
                    terms = [
                        replace(t, id=uid(), book=b.id)
                        for t in self.v.terms.values()
                        if t.book == i
                    ]
                else:
                    b = replace(b, name=name)
            self.v.save(books=[b], terms=terms)
            i = b.id
        self.refresh()
        self.book.setCurrentIndex(max(0, self.book.findData(i)))

    def add(self):
        dialog = Correction(self.v)
        dialog.book.setCurrentIndex(dialog.book.findData(self.book.currentData() or PERSONAL))
        if dialog.exec() and self.v.save(terms=[dialog.value]):
            self.refresh()
        dialog.deleteLater()

    def edit(self):
        items = self.table.selected()
        if len(items) == 1 and self.v.remember(term=items[0]):
            self.refresh()

    def bulk(self, op):
        items = self.table.selected()
        if not items:
            return
        changes = {}
        if op in ("Move", "Copy"):
            name, ok = QInputDialog.getItem(
                self, op, "Destination", [b.name for b in self.v.books.values()], editable=False
            )
            if not ok:
                return
            changes["book"] = next(b.id for b in self.v.books.values() if b.name == name)
        if op in MODES:
            changes["mode"] = op
        if op in ("Delete", "Auto") and not confirm(
            self, f"{op} · Apply to {len(items)} selected entries?"
        ):
            return
        if not self.backup(False):
            return
        if op == "Delete":
            self.v.save(drop=[t.id for t in items])
        else:
            self.v.save(
                terms=[
                    replace(
                        t,
                        **changes,
                        id=uid() if op in ("Duplicate", "Copy") else t.id,
                        modified=now(),
                    )
                    for t in items
                ]
            )
        self.refresh()

    def decide(self, state):
        if state == "clear":
            if not confirm(self, "Remove all correction history including exclusions?"):
                return
            run(self, "Clearing", self.v.repo.learn, "", "", state)
        else:
            for source, target, *_ in self.learn_table.selected():
                if state == "accepted" and not self.v.remember(source, target):
                    continue
                run(self, "Saving decision", self.v.repo.learn, source, target, state)
        self.refresh()

    def discover(self, folder):
        paths = (
            [QFileDialog.getExistingDirectory(self, "Choose folder to scan")]
            if folder
            else QFileDialog.getOpenFileNames(
                self, "Choose documents", "", "Documents (*.txt *.md *.markdown)"
            )[0]
        )
        if not paths or not paths[0]:
            return
        progress = QProgressDialog("Finding terms…", "Cancel", 0, 0, self)
        progress.setWindowModality(Qt.WindowModal)
        cancel = Event()
        state = [0, 0]

        def update(n, total):
            state[:] = [n, total]

        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(extract, paths, cancel, update)
            timer = QTimer(progress, interval=60)

            def tick():
                if future.done():
                    progress.accept()
                elif state[1]:
                    progress.setMaximum(state[1] + 1)
                    progress.setValue(state[0])

            timer.timeout.connect(tick)
            timer.start()
            progress.exec()
            timer.stop()
            cancel.set()
            progress.deleteLater()
            if not future.done() or progress.wasCanceled():
                return
            try:
                candidates = future.result()
            except (OSError, UnicodeError):
                QMessageBox.warning(self, "Extraction", "Cannot read the selected UTF-8 documents.")
                return
        dialog = Discovery(self, candidates)
        if dialog.exec():
            self.refresh()
        dialog.deleteLater()

    def prefs(self):
        return {k: self.v.prefs.get(k) for keys in transfer.GROUPS.values() for k in keys}

    def backup(self, notify=True):
        prefs = transfer.settings(self.prefs(), [*transfer.GROUPS, *transfer.CUSTOM])
        try:
            run(
                self,
                "Backing up",
                transfer.dump,
                self.v.repo.path.with_name("previous.json"),
                self.v.books.values(),
                self.v.terms.values(),
                prefs,
            )
            if notify:
                QMessageBox.information(
                    self, "Backup", "Previous profile saved in the local STT data directory."
                )
            return True
        except OSError:
            QMessageBox.warning(self, "Backup", "Cannot write local backup.")
            return False

    def export(self, profile=False):
        books = list(self.v.books.values())
        data = {}
        if profile:
            dialog = QDialog(self)
            dialog.setWindowTitle("Export User Profile")
            layout = QVBoxLayout(dialog)
            form = scroll(layout)
            options = {g: check(g, True) for g in (*transfer.GROUPS, *transfer.CUSTOM)}
            for box in options.values():
                form.addRow(box)
            choices = {b.id: check(b.name, True) for b in books}
            for box in choices.values():
                form.addRow(box)
            buttons(dialog, layout, "Choose file…")
            if not dialog.exec():
                return
            books = [b for b in books if choices[b.id].isChecked()]
            data = transfer.settings(self.prefs(), [g for g, w in options.items() if w.isChecked()])
        elif self.book.currentData():
            books = [self.v.books[self.book.currentData()]]
        name, fmt = QFileDialog.getSaveFileName(
            self,
            "Export",
            "",
            "JSON (*.json)" + ("" if profile else ";;CSV (*.csv);;Word list (*.txt)"),
        )
        if not name:
            return
        suffix = fmt.split("*")[-1].rstrip(")")
        path = Path(name)
        if path.suffix.lower() != suffix:
            path = Path(name + suffix)
            if path.exists() and not confirm(self, "Replace existing export?"):
                return
        ids = {b.id for b in books}
        terms = self.v.terms
        try:
            run(
                self,
                "Exporting",
                transfer.dump,
                path,
                books,
                (t for t in terms.values() if t.book in ids),
                data,
            )
        except OSError:
            QMessageBox.warning(self, "Export", "Cannot write the selected file.")

    def import_file(self, profile=False, restore=False):
        if restore:
            path = self.v.repo.path.with_name("previous.json")
        else:
            name = QFileDialog.getOpenFileName(
                self,
                "Preview import",
                "",
                "JSON (*.json)" if profile else "Dictionaries (*.json *.csv *.txt)",
            )[0]
            if not name:
                return
            path = Path(name)
        try:
            bundle = run(
                self, "Checking file", transfer.load, path, self.book.currentData() or PERSONAL
            )
            if bundle.invalid:
                QMessageBox.warning(
                    self,
                    "Import",
                    "Invalid rows. Nothing imported.\n" + ", ".join(map(str, bundle.invalid[:30])),
                )
                return
            values = transfer.merge_settings(self.prefs(), bundle.preferences) if profile else {}
            if restore and not any(b.id == PERSONAL for b in bundle.books):
                raise ValueError
            dialog = Import(self, bundle, values, restore)
            if not dialog.exec():
                return
            books, terms, values = dialog.proposal
            if not restore and not self.backup(False):
                return
            if self.v.save(books=books, terms=terms, stats=True, reset=restore):
                from PySide6.QtCore import QSettings

                for k, val in values.items():
                    self.v.prefs.set(k, val)
                self.v.prefs.sync()
                if self.v.prefs.user.status() != QSettings.NoError:
                    QMessageBox.warning(
                        self,
                        "Profile",
                        "Dictionaries saved but preferences could not be synced. Check local storage.",
                    )
                self.v.action_key()
                self.v.win.apply()
                if "approximate" in values:
                    self.v.reload(False)
                self.refresh()
                if values:
                    self.accept()
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
            transfer.csv.Error,
            OverflowError,
        ):
            QMessageBox.warning(
                self, "Import", "Missing, malformed or unsupported file. Nothing imported."
            )


class Import(QDialog):
    def __init__(self, m, bundle, values, restore):
        super().__init__(m)
        self.setWindowTitle("Preview import")
        self.m = m
        self.restore = restore
        self.bundle = bundle
        self.values = values
        size(self)
        layout = QVBoxLayout(self)
        self.policy = combo(["Keep existing", "Merge forms", "Replace selected", "New dictionary"])
        self.name = QLineEdit()
        self.name.setPlaceholderText("New dictionary name")
        if not restore:
            line(layout, self.policy, self.name)
        self.table = Table(
            ["Status", "Incoming term", "Behavior", "Dictionary", "Recognized forms"]
        )
        layout.addWidget(self.table)
        self.book_options = check(
            "Use incoming dictionary names, priorities and enabled states",
            restore or (not m.v.terms and list(m.v.books) == [PERSONAL]),
        )
        if bundle.books:
            self.book_options.setEnabled(not restore)
            layout.addWidget(self.book_options)
            self.book_options.setToolTip(
                "\n".join(
                    f"{b.name} · {b.priority} · {'enabled' if b.enabled else 'disabled'}"
                    for b in bundle.books
                )
            )
        self.settings = check("Replace listed preferences", restore)
        self.settings.setEnabled(not restore)
        if values:
            layout.addWidget(self.settings)
            import json

            from stt.cleanup.models import profile

            details = QPlainTextEdit()
            details.setReadOnly(True)
            current = m.prefs()

            def show(k, val):
                return json.loads(profile("Custom", val).dump()) if k == "custom" else val

            details.setPlainText(
                "\n".join(
                    f"{k} · {show(k, current[k])} → {show(k, val)}" for k, val in values.items()
                )
            )
            details.setMaximumHeight(96)
            layout.addWidget(details)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.policy.currentIndexChanged.connect(self.preview)
        buttons(self, layout, "Restore entire profile" if restore else "Import")
        self.preview()

    def preview(self):
        v = self.m.v
        self.name.setEnabled(self.policy.currentIndex() == 3)
        books = {**v.books, **{b.id: b for b in self.bundle.books}}
        _, _, rows = run(self, "Checking conflicts", transfer.plan, self.bundle, v.books, v.terms)
        self.table.rows.load(
            [
                (state, t.preferred, t.mode, books[t.book].name, ", ".join(t.alternatives), t)
                for state, t in rows
            ]
        )
        self.summary.setText(
            f"{len(rows)} rows · {len(self.bundle.books)} incoming dictionaries. "
            + (
                "All current dictionaries will be replaced."
                if self.restore
                else (
                    "Keep existing rows. Add new entries.",
                    "Merge alternatives for the same preferred spelling. Add new entries.",
                    "Replace selected existing rows and add new entries.",
                    "Copy into one new disabled dictionary. Skip duplicates.",
                )[self.policy.currentIndex()]
            )
        )

    def accept(self):
        v = self.m.v
        if self.restore:
            if not confirm(self, "Replace all dictionaries with the previous profile?"):
                return
            self.proposal = self.bundle.books, self.bundle.terms, self.values
        else:
            policy = self.policy.currentText().split()[0]
            target = None
            bundle = self.bundle
            if policy == "New":
                if not self.name.text().strip():
                    return
                target = Book(self.name.text().strip(), enabled=False)
                policy = "Keep"
            if policy == "Replace":
                selected = {t.id for t in self.table.selected()}
                bundle = replace(
                    bundle,
                    terms=[
                        r[-1]
                        for r in self.table.rows.rows
                        if r[0].startswith("New") or r[-1].id in selected
                    ],
                )
            try:
                books, terms, _ = run(
                    self, "Planning import", transfer.plan, bundle, v.books, v.terms, policy, target
                )
            except ValueError:
                self.summary.setText(
                    "Cannot combine these forms. Check duplicate forms or the 32-form limit."
                )
                return
            books = [b for b in books if b.id not in v.books]
            if self.book_options.isChecked() and not target:
                books.extend(b for b in bundle.books if b.id in v.books)
            self.proposal = books, terms, self.values if self.settings.isChecked() else {}
        super().accept()


class Discovery(QDialog):
    def __init__(self, m, candidates):
        super().__init__(m)
        self.setWindowTitle("Review discovered terms")
        size(self)
        self.m = m
        self.candidates = candidates
        self.members = {key(t.preferred) for t in m.v.terms.values()}
        self.edits = {}
        layout = QVBoxLayout(self)
        self.table = Table(["Candidate", "Occurrences", "Documents", "Category", "Existing"])
        self.book = choose_books(m.v, m.book.currentData() or PERSONAL)
        self.freq = number(2, 2, 100000)
        self.docs = number(1, 1, 100000)
        self.category = combo(["All categories", *sorted({c.category for c in candidates})])
        self.caps = check("Uppercase initial", False)
        self.new = check("New only", True)
        line(
            layout, QLabel("Min. count"), self.freq, QLabel("Min. files"), self.docs, self.category
        )
        line(layout, self.caps, self.new, self.book)
        layout.addWidget(self.table)
        line(
            layout,
            action("Edit candidate…", self.edit),
            action("Reject selected", self.reject_selected),
        )
        buttons(self, layout, "Add selected")
        for w in (self.freq, self.docs):
            w.valueChanged.connect(self.refresh)
        self.category.currentIndexChanged.connect(self.refresh)
        self.caps.clicked.connect(self.refresh)
        self.new.clicked.connect(self.refresh)
        self.refresh()

    def refresh(self):
        rows = []
        for c in self.candidates:
            t = self.edits.get(c)
            name = t.preferred if t else c.name
            exists = key(name) in self.members
            if (
                c.count < self.freq.value()
                or c.documents < self.docs.value()
                or self.new.isChecked()
                and exists
            ):
                continue
            if (
                self.category.currentIndex()
                and self.category.currentText() != c.category
                or self.caps.isChecked()
                and not name[0].isupper()
            ):
                continue
            rows.append((name, c.count, c.documents, c.category, "Yes" if exists else "No", c))
        self.table.rows.load(rows)

    def term(self, c):
        return self.edits.get(c) or Term(
            c.name, category=c.category, book=self.book.currentData(), origin="Extraction"
        )

    def edit(self):
        for c in self.table.selected():
            dialog = Correction(self.m.v, self.term(c))
            accepted = dialog.exec()
            dialog.deleteLater()
            if not accepted:
                break
            self.edits[c] = dialog.value
        self.refresh()

    def reject_selected(self):
        selected = set(self.table.selected())
        self.candidates = [c for c in self.candidates if c not in selected]
        self.refresh()

    def accept(self):
        terms = [self.term(c) for c in self.table.selected()]
        if terms and self.m.v.save(terms=terms):
            super().accept()
