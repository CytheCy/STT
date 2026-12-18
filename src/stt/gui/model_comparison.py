"""One explicit selection per private batch. No model or audio persistence."""

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
)

from stt.lab.comparison import alignments, measurements

from .lab_results import button, label, number, plain, populate, rate, table


def choose_models(parent, combo):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Compare models on saved audio")
    layout = QVBoxLayout(dialog)
    layout.addWidget(
        label(
            "Replay one saved recording locally. The first checked model is the baseline. With context enabled, each Qwen model runs twice, first without the prompt."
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
        from stt.recognition.models import CATALOG

        paired = parent.context.enabled.isChecked() and any(
            CATALOG[combo.itemData(i)].contextual for i in selection()
        )
        buttons.button(QDialogButtonBox.Ok).setEnabled(len(selection()) >= 2 or paired)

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
        ("V", "Segmented + vocabulary only"),
        ("A", "Direct"),
        ("C", "Cleanup"),
        ("D", "Cleanup + vocabulary"),
    ]:
        if all(key in r["texts"] for r in records):
            stages.addItem(name, key)
    layout.addWidget(stages)
    layout.addWidget(
        label(
            "Replay includes load. Decode, context difference, CPU and worker peak cover segmented recognition across all tabs. False / word counts extra exact terms per reference word."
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
            "Term precision",
            "Term recall",
            "Term F1",
            "False / word",
            "Ordinary WER",
            "Decode s",
            "Context Δ s",
            "Preparation ms",
        ]
    )
    layout.addWidget(grid)
    names = [r["environment"]["model"] + " " + r["environment"]["precision"] for r in records]
    names = [
        n + (" · prompted" if r["configuration"].get("vocabulary") else "")
        for n, r in zip(names, records, strict=True)
    ]
    tabs = QTabWidget()
    layout.addWidget(tabs, 2)
    aligned = table(["Compared with first", "Reference", *names])
    tabs.addTab(aligned, "Aligned differences")
    texts = plain("Transcripts")
    texts.setReadOnly(True)
    tabs.addTab(texts, "Transcripts")

    effects = table(["Model", "Observed change", "Term", "Position or count"])
    if any(r.get("study_terms") for r in records):
        tabs.addTab(effects, "Vocabulary changes")

    def save():
        from pathlib import Path

        from stt.lab.storage import export

        from .jobs import run

        chosen = [records[i.row()] for i in grid.selectionModel().selectedRows()]
        if not chosen:
            QMessageBox.information(dialog, "Export", "Select result rows first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            dialog, "Export private transcripts and vocabulary", "", "JSON (*.json)"
        )
        if path:
            try:
                run(dialog, "Export comparison", export, Path(path), chosen)
            except (OSError, ValueError):
                QMessageBox.warning(dialog, "Export", "Use a writable .json file.")

    layout.addWidget(button("Export selected results…", save))

    def refresh():
        from stt.lab.context import differences

        key = stages.currentData()
        baseline = {}
        rows = []
        for name, r in zip(names, records, strict=True):
            m = measurements(r, key)
            b = r["scores"].get(key, {}).get("bias", {})
            decode = sum(e.get("inference", 0) for e in r["segments"])
            base = baseline.setdefault(m[0], decode)
            rows.append(
                [
                    name,
                    m[1],
                    *map(rate, m[2:7]),
                    *map(number, m[7:10]),
                    rate(m[10]),
                    *(
                        rate(b.get(field))
                        for field in ("precision", "recall", "f1", "false_per_word", "ordinary_wer")
                    ),
                    number(decode),
                    number(decode - base) if r["configuration"].get("vocabulary") else "—",
                    number(1000 * r["configuration"].get("context_seconds", 0)),
                ]
            )
        populate(effects, differences(records, key), True)
        populate(grid, rows)
        populate(aligned, list(alignments(records, key)), True)
        texts.setPlainText(
            "\n\n".join(
                name
                + "\n"
                + ", ".join(r["configuration"].get("vocabulary", ()))
                + "\n"
                + r["texts"][key]
                for name, r in zip(names, records, strict=True)
            )
        )

    stages.currentIndexChanged.connect(refresh)
    refresh()
    dialog.exec()
    dialog.deleteLater()
