"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS

# 交接领域使用的独立台账：与业务模块记录分开存放，避免污染各模块清单。
HANDOVER_LEDGER = "handover"
RECEIPT_LEDGER = "field_receipt"
HOLD_LEDGER = "checklist_hold"
ROUTE_STATE_LEDGER = "route_state"
LEDGER_NAMES = (HANDOVER_LEDGER, RECEIPT_LEDGER, HOLD_LEDGER, ROUTE_STATE_LEDGER)


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS ledgers ("
                "name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            for ledger in LEDGER_NAMES:
                db.execute(
                    "INSERT OR IGNORE INTO ledgers VALUES (?,?)",
                    (ledger, json.dumps([], ensure_ascii=False)),
                )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @contextmanager
    def edit_ledger(self, ledger):
        """打开一张交接台账的写事务，事务期间对该台账的读取都看到同一份快照。"""
        if ledger not in LEDGER_NAMES:
            raise KeyError(f"未知台账：{ledger}")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read_ledger(db, ledger)
            token = self.active.set((db, ledger, records))
            try:
                yield
                db.execute(
                    "UPDATE ledgers SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), ledger),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    @staticmethod
    def read_ledger(db, ledger):
        row = db.execute(
            "SELECT records FROM ledgers WHERE name=?", (ledger,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def ledger_rows(self, ledger):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if ledger == current else self.read_ledger(db, ledger)
        with closing(self.connect()) as db:
            return self.read_ledger(db, ledger)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def find_ledger(self, ledger, key_field, key_value):
        return next(
            (
                row
                for row in self.ledger_rows(ledger)
                if str(row.get(key_field)) == str(key_value)
            ),
            None,
        )

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
