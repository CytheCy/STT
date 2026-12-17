"""Measure one size per process, under disposable XDG roots."""

import gc
import json
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from stt.gui.vocabulary import Manager
from stt.gui.window import Window
from stt.vocabulary.matching import Engine
from stt.vocabulary.models import Term
from stt.vocabulary.transfer import dump, load


def generated(n):
    for i in range(n):
        # Spread alphabetic spellings over many prefix buckets for fuzzy lookup.
        word = "".join(chr(97 + i // 26**power % 26) for power in range(4)) + "son"
        yield Term(
            "Drawlly" if i == 0 else word.title(),
            (f"entry {i}" if i % 2 else f"token{i}",),
            mode="Auto",
        )


def rss():
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20


def measure(n, folder):
    app = QApplication([])
    w = Window()
    w.show()
    app.processEvents()
    v = w.vocabulary
    repo = v.repo
    initial = rss()
    metrics = {"n": n}

    def bench(name, fn, *args):
        start = perf_counter_ns()
        result = fn(*args)
        metrics[name] = round((perf_counter_ns() - start) / 1e6, 3)
        return result

    bench("insert", repo.save, (), generated(n))
    v.books, v.terms, v.folders = bench("read", repo.catalog, True)
    v.engine = bench("index", Engine, v.books, v.terms.values())
    metrics["rss_delta"] = round(rss() - initial, 1)
    sample = f"Send the report to entry {n - 1} and token4 at noon with Drawley."
    for label, engine in [("exact", v.engine), ("approx", Engine(v.books, v.terms.values(), True))]:
        times = []
        for _ in range(1000):
            start = perf_counter_ns()
            r = engine.match(sample)
            times.append((perf_counter_ns() - start) / 1e6)
            assert len(r.hits) == (3 if label == "approx" else 2)
        metrics[label] = np.percentile(times, [50, 95]).round(4).tolist()
    del engine
    t = next(iter(v.terms.values()))

    def update():
        new = replace(t, preferred="Renamed")
        repo.save(terms=[new])
        v.engine.update(t, True)
        v.engine.update(new)
        v.terms[t.id] = new

    bench("update", update)
    path = Path(folder) / "test.json"
    bench("export", dump, path, v.books.values(), v.terms.values())

    def import_file():
        b = load(path)
        repo.save(b.books, b.terms, reset=True, stats=True)

    bench("import", import_file)

    def switch(enabled):
        assert v.save(books=[replace(v.books["personal"], enabled=enabled)])

    bench("off", switch, False)
    bench("on", switch, True)
    m = bench("manager", Manager, v)
    m.show()
    app.processEvents()

    def search():
        m.search.setText("entry 47")
        m.filter_rows()
        app.processEvents()

    bench("search", search)
    m.close()
    m.deleteLater()
    d = w.speech
    d.session_profile = "Clean Dictation"
    d.anchor = w.edit.textCursor()
    w.prefs.set("confirm", False)
    if "--bypass" in sys.argv:
        w.prefs.set("vocab_profiles", "")
    if "--no-wrap" in sys.argv:
        w.prefs.set("wrap", False)
        w.apply()
    times = []
    typing = []
    memory = []
    for i in range(2000):
        start = perf_counter_ns()
        d.phrases.commit(dict(segment=i, session="test", text=sample))
        times.append((perf_counter_ns() - start) / 1e6)
        if i % 10 == 0:
            if "--single-paragraph" not in sys.argv:
                d.anchor.insertText("\n")
            start = perf_counter_ns()
            QTest.keyClick(w.edit, Qt.Key_X)
            app.processEvents()
            typing.append((perf_counter_ns() - start) / 1e6)
        if (i + 1) % 500 == 0:
            gc.collect()
            memory.append(round(rss(), 2))
    metrics["commit"] = np.percentile(times, [50, 95]).round(3).tolist()
    metrics["typing"] = np.percentile(typing, [50, 95]).round(3).tolist()
    metrics["rss"] = memory
    assert len(d.phrases.history) == 100
    w.close()
    print(json.dumps(metrics))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(XDG_CONFIG_HOME=temp, XDG_DATA_HOME=temp, XDG_CACHE_HOME=temp)
        measure(int(sys.argv[1]), temp)
