"""Lab report and private review widgets. All model data reaches Qt as plain text."""

import json
from collections import Counter
from time import perf_counter

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stt.lab.metrics import WORD, revisions

from .jobs import run


def button(name, fn):
    b = QPushButton(name)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: fn())
    return b


def label(text=""):
    w = QLabel(text)
    w.setWordWrap(True)
    w.setTextFormat(Qt.PlainText)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


def row(*items):
    h = QHBoxLayout()
    for item in items:
        h.addWidget(item)
    return h


def table(headers):
    w = QTableWidget(0, len(headers))
    w.setHorizontalHeaderLabels(headers)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    w.horizontalHeader().setStretchLastSection(True)
    return w


def populate(w, rows, mark=False):
    w.setRowCount(0)
    w.setRowCount(len(rows))
    for i, values in enumerate(rows):
        for j, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            if mark and values[0] != "correct":
                item.setBackground(w.palette().brush(QPalette.AlternateBase))
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            w.setItem(i, j, item)
    w.resizeColumnsToContents()
    for j in range(w.columnCount()):
        w.setColumnWidth(j, min(320, w.columnWidth(j)))


def rate(x):
    return "—" if x is None else f"{100 * x:.2f}%"


def number(x):
    return "—" if x is None else f"{x:.2f}"


def plain(name):
    w = QPlainTextEdit()
    w.setAccessibleName(name)
    w.setReadOnly(True)
    return w


STAGES = {
    "A": "A · Direct",
    "original": "Raw segments",
    "B": "B · Segmented",
    "V": "Segmented + vocabulary only",
    "C": "C · Cleanup only",
    "Personal": "Cleanup + personal",
    "Project": "Cleanup + project",
    "D": "D · Selected dictionaries",
}
REASONS = [
    "Other",
    "Recognition error",
    "Punctuation error",
    "Vocabulary error",
    "Cleanup error",
    "Intentional rewrite",
]


class Results(QWidget):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        self.stage = QComboBox()
        self.stage.setAccessibleName("Processing stage")
        self.stage.currentIndexChanged.connect(self.render)
        self.summary = label()
        v.addLayout(row(self.stage, self.summary))
        self.tabs = QTabWidget()
        v.addWidget(self.tabs)
        self.overview = table(["Measurement", "Result", "Basis"])
        self.tabs.addTab(self.overview, "Summary")
        self.text = plain("Recognized text")
        self.tabs.addTab(self.text, "Transcript")
        a = QWidget()
        self.align = table(["Outcome", "Reference", "Recognized", "First observed"])
        box = QVBoxLayout(a)
        box.addWidget(self.align)
        box.addLayout(
            row(
                button("Previous error", lambda: self.jump(-1)),
                button("Next error", lambda: self.jump(1)),
            )
        )
        self.tabs.addTab(a, "Alignment")
        self.changes = table(["Rule", "Before", "After", "Status", "Segment"])
        self.tabs.addTab(self.changes, "Changes")
        self.details = plain("Measurements")
        self.tabs.addTab(self.details, "Details")
        review = QWidget()
        v = QVBoxLayout(review)
        self.final = QPlainTextEdit()
        self.final.setAccessibleName("Review and correct")
        self.final.document().contentsChange.connect(self.count)
        self.reason = QComboBox()
        self.reason.setAccessibleName("Classify next edits")
        self.reason.addItems(REASONS)
        self.reason.currentIndexChanged.connect(self.break_edit)
        v.addWidget(
            label(
                "Select the reason before editing. Continuous typing counts as one correction. Approval includes elapsed review time."
            )
        )
        v.addWidget(self.final)
        self.approval = button("Approve final text", self.approve)
        v.addLayout(row(self.reason, self.approval))
        self.review_index = self.tabs.addTab(review, "Review")
        self.tabs.currentChanged.connect(self.reviewing)
        self.record = None
        self.started = None

    def reviewing(self, index):
        if self.record and index == self.review_index and self.started is None:
            self.started = perf_counter()

    def break_edit(self):
        self.last_edit = None

    def count(self, pos, removed, added):
        if self.record and self.started is not None:
            now = perf_counter()
            self.document_changes += 1
            if (
                not self.last_edit
                or now - self.last_edit[0] > 2
                or self.last_edit[1] not in (pos, pos + removed)
            ):
                self.ops[self.reason.currentText()] += 1
            self.last_edit = (now, pos + added)

    def approve(self):
        r = self.record
        final = self.final.toPlainText()
        if (
            len(final) > 60000
            or (len(WORD.findall(final)) + 1) * (len(WORD.findall(r["texts"]["D"])) + 1)
            > 25_000_000
        ):
            self.summary.setText("Review is too large. Shorten the text before approving.")
            return
        r["approved"] = final
        r["review"] = run(
            self,
            "Comparing edits",
            revisions,
            r["texts"]["D"],
            final,
            r["frames"] / 16000,
            perf_counter() - self.started,
            self.ops.copy(),
        )
        r["review"]["document_changes"] = self.document_changes
        self.final.setReadOnly(True)
        self.approval.setEnabled(False)
        self.render()
        self.tabs.setCurrentWidget(self.details)

    def display(self, r):
        self.record = None
        self.started = None
        self.document_changes = 0
        self.last_edit = None
        self.approval.setEnabled("approved" not in r)
        self.ops = Counter()
        self.reason.setCurrentIndex(0)
        self.tabs.setCurrentIndex(0)
        self.tabs.setTabVisible(self.review_index, r["dataset"] == "Natural Dictation")
        self.final.setPlainText(r.get("approved", r["texts"]["D"]))
        self.final.setReadOnly("approved" in r)
        self.stage.clear()
        for key, name in STAGES.items():
            if key in r["texts"]:
                self.stage.addItem(name, key)
        self.stage.setCurrentIndex(
            self.stage.findData("B" if "command" in r or r["guide"] else "D")
        )
        self.record = r
        self.render()

    def jump(self, step):
        n = self.align.rowCount()
        for i in range(1, n + 1):
            index = (self.align.currentRow() + step * i) % n
            if self.align.item(index, 0).text() != "correct":
                self.align.selectRow(index)
                self.align.scrollToItem(self.align.item(index, 0))
                return

    def render(self):
        r = self.record
        if not r:
            return
        stage = self.stage.currentData()
        score = r["scores"].get(stage, {})
        self.text.setPlainText(r["texts"][stage])
        if stage == "A" and r.get("direct_blocks", 0) > 1:
            self.text.setToolTip("Direct recognition in contiguous blocks")
        else:
            self.text.setToolTip("")
        summary = "No independent text score"
        if score:
            summary = f"{score['words']} words · WER {rate(score['wer'])} · strict {rate(score['strict_wer'])} · CER {rate(score['cer'])} · mark F1 {rate(score['punctuation']['f1'])}"
        self.summary.setText(summary)
        aligned = score.get("alignment", [])
        sources = score.get("observed", {})
        populate(
            self.align,
            [
                line + [sources.get(str(i), "" if line[0] == "correct" else "Uncertain")]
                for i, line in enumerate(aligned)
            ],
            True,
        )
        rows = [
            ["Test", r["dataset"], r["passage"]],
            ["Audio", f"{r['frames'] / 16000:.2f} s", r["microphone"]],
        ]
        if stage == "A":
            rows.append(
                ["Direct requests", r.get("direct_blocks"), "30 s windows for takes over 60 s"]
            )
        if "command" in r:
            cmd = r["command"]
            for k in ("phrase_correct", "interpreted", "executed", "unintended"):
                rows.append([k.replace("_", " ").capitalize(), cmd[k], "One isolated test"])
        if "review" in r:
            for k, value in r["review"].items():
                rows.append(
                    [
                        k.replace("_", " ").capitalize(),
                        number(value) if isinstance(value, float) else value,
                        "Approved review",
                    ]
                )
        if score:
            rows.extend(
                [
                    [
                        "Word errors",
                        rate(score["wer"]),
                        f"{score['errors']} / {score['words']} words",
                    ],
                    ["Correct words", score["correct"], "Ignoring case"],
                    [
                        "Substitutions / deletions / insertions",
                        f"{score['substitutions']} / {score['deletions']} / {score['insertions']}",
                        "Minimum word edits",
                    ],
                    [
                        "Strict word errors",
                        rate(score["strict_wer"]),
                        f"{score['strict_errors']} / {score['strict_words']}",
                    ],
                    [
                        "Character errors",
                        rate(score["cer"]),
                        f"{score['character_errors']} / {score['characters']}",
                    ],
                    [
                        "Capitalization",
                        rate(score["capitalization"]),
                        f"{score['correct']} matching words",
                    ],
                ]
            )
            if b := score.get("bias"):
                for key in ("precision", "recall", "f1", "false_per_word", "ordinary_wer"):
                    rows.append(
                        [key.replace("_", " ").capitalize(), rate(b[key]), "Context evaluation"]
                    )
            for k in ("punctuation", "sentences"):
                p = score[k]
                rows.append(
                    [
                        k.capitalize() + " precision",
                        rate(p["precision"]),
                        f"{p['hits']} / {p['predicted']} predicted",
                    ]
                )
                rows.append(
                    [
                        k.capitalize() + " recall",
                        rate(p["recall"]),
                        f"{p['hits']} / {p['expected']} expected",
                    ]
                )
            for k in ("names", "preferred"):
                p = score[k]
                rows.append(
                    [
                        k.capitalize(),
                        rate(p["accuracy"]),
                        f"{p['correct']} / {p['total']} occurrences",
                    ]
                )
            for k, value in score.get("vocabulary_effect", {}).items():
                rows.append([k.replace("_", " ").capitalize(), value, "Against cleanup only"])
        for k, v in r["metrics"].items():
            if k != "advice":
                rows.append(
                    [
                        k.replace("_", " ").capitalize(),
                        number(v) if isinstance(v, float) else v,
                        "Signal estimate",
                    ]
                )
        for k, v in r["timings_ms"].items():
            rows.append(
                [
                    k.replace("_", " ").capitalize(),
                    number(v["median"]) + " ms",
                    f"Median of {v['n']} · p95 {v['p95']:.3f} ms",
                ]
            )
        populate(self.overview, rows)
        populate(
            self.changes,
            [
                [
                    c["rule"],
                    c["before"],
                    c["after"],
                    "Applied" if c["applied"] else "Conflict" if c["conflict"] else "Suggested",
                    c["segment"] + 1,
                ]
                for c in r["changes"]
                if c["stage"] == stage
            ],
            True,
        )
        detail = {
            k: r[k]
            for k in (
                "command",
                "review",
                "metrics",
                "timings_ms",
                "configuration",
                "environment",
                "reference",
                "scored_text",
                "method",
            )
            if k in r
        }
        detail["score"] = {k: v for k, v in score.items() if k != "alignment"}
        detail["comparison"] = {
            k: {"wer": s["wer"], "errors": s["errors"], "change": s.get("error_delta")}
            for k, s in r["scores"].items()
        }
        self.details.setPlainText(
            "WER counts substitutions, missing and extra words per reference word. Strict includes case and punctuation. CER counts character edits. Mark F1 balances precision and recall. A negative error change means fewer errors. Raw recognition and segmentation causes are uncertain. Changes shows observed transformations. Null means no denominator.\n\n"
            + json.dumps(detail, ensure_ascii=False, indent=2)
        )
