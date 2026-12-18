"""Explicit Lab-only prompt editing. The active catalog is a snapshot per dialog."""

from functools import partial
from time import perf_counter

from PySide6.QtWidgets import QCheckBox, QComboBox, QPlainTextEdit, QSpinBox

from stt.recognition.context import MAX_ENTRIES, STRATEGIES, prepare

from .jobs import run
from .lab_results import button, label, row


class ContextControls:
    def __init__(self, owner, layout):
        self.owner = owner
        self.enabled = QCheckBox("Use recognition context with Qwen (also compare without it)")
        self.post = QCheckBox("Apply Stage 4 vocabulary after recognition")
        self.post.setChecked(True)
        self.limit = QSpinBox()
        self.limit.setAccessibleName("Maximum context entries")
        self.limit.setRange(0, MAX_ENTRIES)
        self.limit.setValue(10)
        self.strategy = QComboBox()
        self.strategy.setAccessibleName("Vocabulary ranking")
        self.strategy.addItems(STRATEGIES)
        self.strategy.addItem("Test entries only")
        self.edit = QPlainTextEdit()
        self.edit.setAccessibleName("Pinned test vocabulary")
        self.edit.setPlaceholderText(
            "Test only · one preferred form per line, highest priority first"
        )
        self.edit.setMaximumHeight(100)
        self.preview = label()
        self.cached = None
        layout.addWidget(self.post)
        layout.addWidget(self.enabled)
        layout.addLayout(row(label("Context limit"), self.limit, self.strategy))
        layout.addWidget(
            label(
                "Use trusted names only. Terms may bias unrelated speech. Saved tests and exports include supplied words."
            )
        )
        layout.addWidget(self.edit)
        layout.addLayout(
            row(
                button("Preview vocabulary", self.snapshot),
                button("Edit preview", self.edit_preview),
            )
        )
        layout.addWidget(self.preview)
        for change in [
            self.edit.textChanged,
            self.limit.valueChanged,
            self.strategy.currentIndexChanged,
            self.enabled.toggled,
            *(b.toggled for b in owner.books.values()),
        ]:
            change.connect(self.invalidate)

    def invalidate(self):
        self.cached = None
        self.preview.setText("Preview again after changes.")

    def edit_preview(self):
        context = self.snapshot()
        if context is not None:
            self.strategy.setCurrentIndex(len(STRATEGIES))
            self.edit.setPlainText("\n".join(context.entries))
            self.edit.setFocus()

    def snapshot(self):
        if self.cached is not None:
            return self.cached
        pins = [v.strip() for v in self.edit.toPlainText().splitlines() if v.strip()]
        if len(pins) > MAX_ENTRIES:
            self.preview.setText("Use at most 200 pinned forms.")
            return None
        books, terms, _ = self.owner.catalog
        strategy = self.strategy.currentText()
        active = self.owner.active() if strategy in STRATEGIES else set()
        job = partial(
            prepare,
            pins,
            books=books,
            terms=terms.values() if active else (),
            active=active,
            limit=self.limit.value(),
            strategy=strategy if active else STRATEGIES[0],
        )
        start = perf_counter()
        c = self.cached = run(self.owner, "Preparing vocabulary", job)
        self.elapsed = perf_counter() - start
        self.preview.setText(
            f"Qwen preview · {len(c.entries)} entries · {len(c.csv.encode())} bytes · "
            f"{c.excluded} ineligible · {c.overflow} over limit\n" + ", ".join(c.entries)
        )
        return c
