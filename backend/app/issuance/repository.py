"""签发证据子系统的持久化仓库。

与通用模块的 ``modules`` JSON 快照不同，签发单、证据产物和评估版本链需要
**追加写、不可变、按标识回取**，因此在同一个 SQLite 库文件内使用独立表：

* ``iss_issuance``      签发轮次、打包检查点与封存后的证据文件全文；
* ``iss_eval_version``  风险评估版本链（只追加，旧版本永不被重跑覆盖）；
* ``iss_source``        每个判断各自引用的来源（合同原文 / 迟到补件 / 复核 / 缺件登记）；
* ``iss_event``         签发、中断、续包、核对、重跑、迟到判断等审计事件。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from app.issuance import fixture
from app.store import store


def _now_iso() -> str:
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0).isoformat()


class IssuanceRepository:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.path = Path(db_path) if db_path else store.path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.seed_baseline()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS iss_issuance (
                    issuance_id TEXT PRIMARY KEY,
                    result_id TEXT NOT NULL UNIQUE,
                    contract_no TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    checkpoint_json TEXT NOT NULL DEFAULT '{}',
                    document_json TEXT,
                    artifact_sha256 TEXT,
                    idempotency_key TEXT,
                    fault_after INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    sealed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS iss_eval_version (
                    version_id TEXT PRIMARY KEY,
                    eval_no TEXT NOT NULL,
                    version TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    model_version TEXT,
                    grade TEXT NOT NULL,
                    confidence REAL,
                    basis_id TEXT NOT NULL,
                    source_id TEXT,
                    review_no TEXT,
                    opinion TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    parent_version_id TEXT,
                    change_note TEXT,
                    reason TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(eval_no, version)
                );
                CREATE TABLE IF NOT EXISTS iss_source (
                    source_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    title TEXT,
                    document_no TEXT,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS iss_event (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issuance_id TEXT,
                    event TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------ seed
    def seed_baseline(self) -> None:
        """幂等写入场景基线来源与评估版本（INSERT OR IGNORE，不覆盖运行期新版本）。"""
        with self.connect() as db:
            for source_id, src in fixture.SOURCE_DOCUMENTS.items():
                payload = {k: v for k, v in src.items() if k != "来源标识"}
                db.execute(
                    "INSERT OR IGNORE INTO iss_source "
                    "(source_id, kind, title, document_no, payload_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        source_id,
                        src.get("来源类型", "来源"),
                        src.get("文档名称", src.get("文档编号", source_id)),
                        src.get("文档编号"),
                        json.dumps(payload, ensure_ascii=False),
                        src.get("确认时间") or src.get("收件时间") or src.get("登记时间") or "2026-12-03T00:00:00+08:00",
                    ),
                )
            for ver in fixture.BASELINE_VERSIONS:
                db.execute(
                    "INSERT OR IGNORE INTO iss_eval_version "
                    "(version_id, eval_no, version, seq, model_version, grade, confidence, "
                    " basis_id, source_id, review_no, opinion, status, parent_version_id, "
                    " change_note, reason, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        ver["version_id"], ver["eval_no"], ver["version"], ver["seq"],
                        ver["model_version"], ver["grade"], ver["confidence"],
                        ver["basis_id"], ver["source_id"], ver.get("review_no"),
                        ver.get("opinion", ""), ver["status"], ver.get("parent_version_id"),
                        ver.get("change_note"), ver.get("reason"), ver["created_at"],
                    ),
                )

    # -------------------------------------------------------------- issuances
    def next_seq(self, contract_no: str) -> int:
        with self.connect() as db:
            row = db.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM iss_issuance WHERE contract_no=?",
                (contract_no,),
            ).fetchone()
        return int(row["n"])

    def find_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        if not key:
            return None
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM iss_issuance WHERE idempotency_key=?", (key,)
            ).fetchone()
        return self._issuance_row(row) if row else None

    def create_issuance_row(
        self,
        *,
        issuance_id: str,
        result_id: str,
        contract_no: str,
        seq: int,
        idempotency_key: str | None,
        fault_after: int | None,
    ) -> dict[str, Any]:
        now = _now_iso()
        with self.connect() as db:
            db.execute(
                "INSERT INTO iss_issuance "
                "(issuance_id, result_id, contract_no, seq, status, checkpoint_json, "
                " idempotency_key, fault_after, created_at, updated_at) "
                "VALUES (?,?,?,?, 'packing', '{}', ?, ?, ?, ?)",
                (issuance_id, result_id, contract_no, seq, idempotency_key, fault_after, now, now),
            )
        self.add_event(issuance_id, "issuance_created", {"result_id": result_id, "fault_after": fault_after})
        return self.get_issuance(issuance_id)  # type: ignore[return-value]

    def get_issuance(self, issuance_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM iss_issuance WHERE issuance_id=?", (issuance_id,)
            ).fetchone()
        return self._issuance_row(row) if row else None

    def get_by_result_id(self, result_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM iss_issuance WHERE result_id=?", (result_id,)
            ).fetchone()
        return self._issuance_row(row) if row else None

    def list_issuances(self, contract_no: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM iss_issuance"
        args: tuple[Any, ...] = ()
        if contract_no:
            sql += " WHERE contract_no=?"
            args = (contract_no,)
        sql += " ORDER BY rowid DESC"
        with self.connect() as db:
            rows = db.execute(sql, args).fetchall()
        return [self._issuance_row(row) for row in rows]

    def save_checkpoint(self, issuance_id: str, checkpoint: dict[str, Any], status: str) -> None:
        now = _now_iso()
        with self.connect() as db:
            db.execute(
                "UPDATE iss_issuance SET checkpoint_json=?, status=?, updated_at=? WHERE issuance_id=?",
                (json.dumps(checkpoint, ensure_ascii=False), status, now, issuance_id),
            )

    def seal_issuance(
        self, issuance_id: str, document_text: str, artifact_sha256: str
    ) -> dict[str, Any]:
        now = _now_iso()
        with self.connect() as db:
            db.execute(
                "UPDATE iss_issuance SET status='sealed', document_json=?, artifact_sha256=?, "
                "sealed_at=?, updated_at=? WHERE issuance_id=?",
                (document_text, artifact_sha256, now, now, issuance_id),
            )
        self.add_event(issuance_id, "issuance_sealed", {"artifact_sha256": artifact_sha256})
        return self.get_issuance(issuance_id)  # type: ignore[return-value]

    def add_event(self, issuance_id: str | None, event: str, detail: dict[str, Any] | None = None) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT INTO iss_event (issuance_id, event, detail_json, created_at) VALUES (?,?,?,?)",
                (issuance_id, event, json.dumps(detail or {}, ensure_ascii=False), _now_iso()),
            )

    def list_events(self, issuance_id: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM iss_event WHERE issuance_id=? ORDER BY id", (issuance_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _issuance_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["checkpoint"] = json.loads(data.pop("checkpoint_json") or "{}")
        doc = data.pop("document_json", None)
        data["document_text"] = doc
        return data

    # ----------------------------------------------------------- eval versions
    def get_version(self, version_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM iss_eval_version WHERE version_id=?", (version_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_versions(self, eval_no: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM iss_eval_version WHERE eval_no=? ORDER BY seq", (eval_no,)
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_version(self, eval_no: str) -> dict[str, Any] | None:
        versions = self.list_versions(eval_no)
        return versions[-1] if versions else None

    def append_version(self, version: dict[str, Any]) -> dict[str, Any]:
        with self.connect() as db:
            db.execute(
                "INSERT INTO iss_eval_version "
                "(version_id, eval_no, version, seq, model_version, grade, confidence, "
                " basis_id, source_id, review_no, opinion, status, parent_version_id, "
                " change_note, reason, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    version["version_id"], version["eval_no"], version["version"], version["seq"],
                    version.get("model_version"), version["grade"], version.get("confidence"),
                    version["basis_id"], version.get("source_id"), version.get("review_no"),
                    version.get("opinion", ""), version["status"], version.get("parent_version_id"),
                    version.get("change_note"), version.get("reason"),
                    version.get("created_at") or _now_iso(),
                ),
            )
        return self.get_version(version["version_id"])  # type: ignore[return-value]

    def add_source(self, source: dict[str, Any]) -> dict[str, Any]:
        payload = source.get("payload") or {
            k: v for k, v in source.items() if k not in ("source_id", "kind", "title", "document_no")
        }
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO iss_source "
                "(source_id, kind, title, document_no, payload_json, created_at) VALUES (?,?,?,?,?,?)",
                (
                    source["source_id"], source.get("kind", "其他来源"), source.get("title", ""),
                    source.get("document_no"), json.dumps(payload, ensure_ascii=False),
                    source.get("created_at") or _now_iso(),
                ),
            )
        return self.get_source(source["source_id"])  # type: ignore[return-value]

    def get_source(self, source_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM iss_source WHERE source_id=?", (source_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["payload"] = json.loads(data.pop("payload_json") or "{}")
        return data

    def list_sources(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM iss_source ORDER BY created_at").fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["payload"] = json.loads(data.pop("payload_json") or "{}")
            result.append(data)
        return result

    def issuances_referencing_eval(self, eval_no: str) -> list[str]:
        """找出证据文件全文中引用过该评估编号的签发单（用于旧文件回溯）。"""
        hits: list[str] = []
        with self.connect() as db:
            rows = db.execute(
                "SELECT issuance_id, document_json FROM iss_issuance WHERE document_json IS NOT NULL"
            ).fetchall()
        for row in rows:
            if eval_no in (row["document_json"] or ""):
                hits.append(row["issuance_id"])
        return hits
