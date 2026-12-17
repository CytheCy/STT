"""Short-lived connections. A writer owns one transaction for each batch."""

import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from stt.documents.storage import atomic

from .models import PERSONAL, Book, Term, check, now


class Repository:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with self.connection(True) as db:
            v = db.execute("pragma user_version").fetchone()[0]
            check(0 <= v <= 2)
            if v == 0:
                db.execute(
                    "create table books(id text primary key,name text unique collate nocase,priority integer,enabled integer)"
                )
                db.execute("insert into books values(?,?,0,1)", (PERSONAL, "Personal"))
                db.execute("""create table terms(id text primary key,book text references books(id) on delete cascade,
                data text, uses integer, accepted integer, rejected integer, last text)""")
                db.execute("create index members on terms(book)")
            if v < 2:
                db.execute("""create table learning(source text,target text,hits integer,state text,
                primary key(source,target))""")
                db.execute(
                    "create table folders(book text primary key references books(id) on delete cascade,path text)"
                )
                db.execute("pragma user_version=2")
            check(db.execute("pragma quick_check").fetchone() == ("ok",))
            check(not db.execute("pragma foreign_key_check").fetchone())
            check(db.execute("select 1 from books where id=?", (PERSONAL,)).fetchone())

    @contextmanager
    def connection(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("pragma foreign_keys=on")
            db.execute("pragma trusted_schema=off")
            db.execute("begin immediate" if write else "begin")
            yield db

    def backup(self, path):
        target = Path(path)
        check(target.resolve() != self.path.resolve())
        with tempfile.NamedTemporaryFile(dir=target.parent) as temp:
            with self.connection() as db, closing(sqlite3.connect(temp.name)) as dest:
                db.backup(dest)
                check(dest.execute("pragma quick_check").fetchone() == ("ok",))
            os.fsync(temp.fileno())
            # Retain the old backup until the new one is complete.

            with atomic(target) as output:
                shutil.copyfileobj(temp, output)

    def catalog(self, active=False):
        with self.connection() as db:
            books = {
                i: Book(n, i, p, bool(e))
                for i, n, p, e in db.execute("select * from books order by name")
            }
            for b in books.values():
                b.validate()
            folders = dict(db.execute("select * from folders"))
            query = "select * from terms"
            if active:
                query += " where book in (select id from books where enabled=1)"
            terms = {}
            for i, b, data, u, a, r, last in db.execute(query):
                t = Term.load(dict(json.loads(data), uses=u, accepted=a, rejected=r, last=last))
                check(t.id == i and t.book == b)
                terms[i] = t
            return books, terms, folders

    def save(
        self, books=(), terms=(), drop_books=(), drop=(), folders=None, reset=False, stats=False
    ):
        with self.connection(True) as db:
            if reset:
                books = list(books)
                ids = {b.id for b in books}
                local = {i: p for i, p in db.execute("select * from folders") if i in ids}
                folders = {**local, **(folders or {})}
                db.execute("delete from terms")
                db.execute("delete from books where id<>?", (PERSONAL,))
            for i in drop_books:
                check(i != PERSONAL)
                db.execute("delete from books where id=?", (i,))
            db.executemany("delete from terms where id=?", ((i,) for i in drop))
            for b in books:
                b.validate()
                db.execute(
                    """insert into books values(?,?,?,?) on conflict(id) do update set
                name=excluded.name,priority=excluded.priority,enabled=excluded.enabled""",
                    (b.id, b.name, b.priority, b.enabled),
                )
            for i, path in (folders or {}).items():
                db.execute("insert or replace into folders values(?,?)", (i, path))
            sql = """insert into terms values(?,?,?,?,?,?,?) on conflict(id) do update set
            book=excluded.book,data=excluded.data"""
            if stats:
                sql += ",uses=excluded.uses,accepted=excluded.accepted,rejected=excluded.rejected,last=excluded.last"
            for t in terms:
                t.validate()
                db.execute(
                    sql,
                    (
                        t.id,
                        t.book,
                        json.dumps(t.record(), ensure_ascii=False),
                        t.uses,
                        t.accepted,
                        t.rejected,
                        t.last,
                    ),
                )

    def count(self, events):
        with self.connection(True) as db:
            for i, kind in events:
                check(kind in ("uses", "accepted", "rejected"))
                db.execute(f"update terms set {kind}={kind}+1,last=? where id=?", (now(), i))

    def learn(self, source="", target="", state="pending"):
        with self.connection(True) as db:
            if state == "clear":
                db.execute("delete from learning")
                return
            check(state in ("pending", "ignored", "never", "accepted", "rejected"))
            for value in (source, target):
                check(0 < len(value) <= 64 and len(value.split()) <= 5 and value.isprintable())
            check(source != target)
            db.execute(
                """insert into learning values(?,?,1,?) on conflict(source,target)
            do update set hits=case when excluded.state='pending' then hits+1 else hits end,
            state=excluded.state where state!='never' and state!='accepted'""",
                (source, target, state),
            )
            db.execute("""delete from learning where rowid in
                (select rowid from learning where state!='never' order by rowid desc limit -1 offset 2000)""")
            return db.execute(
                "select hits,state from learning where source=? and target=?", (source, target)
            ).fetchone()

    def history(self):
        with self.connection() as db:
            return list(db.execute("select * from learning order by hits desc"))
