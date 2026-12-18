"""One explicit selection per private batch. No model or audio persistence."""

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QTabWidget,
    QVBoxLayout,
)

from stt.lab.comparison import alignments, measurements

from .lab_results import label, number, plain, populate, rate, table


def choose_models(parent, combo):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Compare models on saved audio")
    layout = QVBoxLayout(dialog)
    layout.addWidget(
        label(
            "Replay one saved recording locally with each checked model. Current Lab settings apply. The first checked model is the baseline."
        )
    )
    options = []
    for i in range(combo.count()):
        option = QCheckBox(combo.itemText(i))
        option.setChecked(i == combo.currentIndex())
        layout.addWidget(option)
        options.append(option)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    def selection():
        return [i for i, b in enumerate(options) if b.isChecked()]

    def refresh():
        buttons.button(QDialogButtonBox.Ok).setEnabled(len(selection()) >= 2)

    for b in options:
        b.toggled.connect(refresh)
    refresh()
    result = selection() if dialog.exec() else []
    dialog.deleteLater()
    return result


def display(parent, records):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Model comparison")
    dialog.resize(920, 620)
    layout = QVBoxLayout(dialog)
    stages = QComboBox()
    stages.setAccessibleName("Comparison stage")
    for key, name in [
        ("B", "Segmented"),
        ("A", "Direct"),
        ("C", "Cleanup"),
        ("D", "Cleanup + vocabulary"),
    ]:
        if all(key in r["texts"] for r in records):
            stages.addItem(name, key)
    layout.addWidget(stages)
    layout.addWidget(
        label(
            "Times include model loading and segmented replay for every row. CPU uses decode time. Peak RSS covers the worker through segmented recognition."
        )
    )
    grid = table(
        [
            "Model",
            "Precision",
            "WER",
            "CER",
            "Punctuation F1",
            "Case",
            "Preferred",
            "Replay s",
            "RTF",
            "Peak MiB",
            "CPU",
        ]
    )
    layout.addWidget(grid)
    names = [r["environment"]["model"] + " " + r["environment"]["precision"] for r in records]
    tabs = QTabWidget()
    layout.addWidget(tabs, 2)
    aligned = table(["Compared with first", "Reference", *names])
    tabs.addTab(aligned, "Aligned differences")
    texts = plain("Transcripts")
    texts.setReadOnly(True)
    tabs.addTab(texts, "Transcripts")

    def refresh():
        key = stages.currentData()
        rows = []
        for r in records:
            m = measurements(r, key)
            rows.append([*m[:2], *map(rate, m[2:7]), *map(number, m[7:10]), rate(m[10])])
        populate(grid, rows)
        populate(aligned, list(alignments(records, key)), True)
        texts.setPlainText(
            "\n\n".join(
                name + "\n" + r["texts"][key] for name, r in zip(names, records, strict=True)
            )
        )

    stages.currentIndexChanged.connect(refresh)
    refresh()
    dialog.exec()
    dialog.deleteLater()
