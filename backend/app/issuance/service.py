"""签发证据领域服务：打包、封存、领取、核对与评估版本谱系。

设计要点（对应任务验收叙述）：

* 一次 ``create_issuance`` 对应一轮可复查的签发范围，生成稳定的 ``签发标识``
  与文件上的 ``结果标识``；证据文档在封存时**冻结**当时引用的评估版本；
* 打包按 :data:`app.issuance.fixture.PACK_STEPS` 逐条进行，每完成一条就把
  检查点持久化；``fault_after`` 可在打包指定条数后模拟中断，随后
  :meth:`pack` 从检查点续包，最终产物与正常一次打包完全一致；
* 封存后的证据文件是不可变规范 JSON，按签发标识/结果标识重复领取得到
  逐字节相同的下载件；
* :meth:`verify_issuance` 逐条回查版本链，确认等级、置信程度、确认意见
  来自同一份依据（同一评估版本行 / ``basis_id``），并切片复核原文位置；
* 评估重跑只追加新版本，旧证据文件仍能定位当时结论并看到新旧谱系；
* 迟到补件形成的新判断携带独立来源，不回写旧签发范围。
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from app.issuance import fixture
from app.issuance.repository import IssuanceRepository
from app.store import store

CN_TZ = timezone(timedelta(hours=8))


def now_cn() -> str:
    return datetime.now(CN_TZ).replace(microsecond=0).isoformat()


def canonical_json(obj: Any) -> str:
    """规范序列化：键排序、紧凑分隔、不转义中文，保证哈希与下载件稳定。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class IssuanceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class IssuanceEvidenceService:
    def __init__(self, repo: IssuanceRepository | None = None, mirror_standard: bool = True) -> None:
        self.repo = repo or IssuanceRepository()
        self.mirror_standard = mirror_standard
        self._mirrored = False

    # ----------------------------------------------------------- scenario boot
    def ensure_scenario(self) -> None:
        """确保场景基线已入库；首次在本服务实例上调用时镜像到通用业务模块。"""
        self.repo.seed_baseline()
        if self.mirror_standard and not self._mirrored:
            try:
                self._mirror_to_standard_modules()
            except Exception:
                # 通用模块镜像只是审计入口的辅助投影，不应阻断签发主流程。
                pass
            self._mirrored = True

    def scenario_overview(self) -> dict[str, Any]:
        self.ensure_scenario()
        eval_summary = []
        for eval_no, clause_no in fixture.EVAL_CLAUSE.items():
            versions = self.repo.list_versions(eval_no)
            latest = versions[-1] if versions else None
            clause = fixture.CLAUSE_BY_NO[clause_no]
            eval_summary.append(
                {
                    "评估编号": eval_no,
                    "条款编号": clause_no,
                    "条款": f"{clause['合同条款号']} {clause['条款标题']}",
                    "原文可核对": clause["原文可核对"],
                    "当前版本": latest["version"] if latest else None,
                    "当前等级": latest["grade"] if latest else None,
                    "当前置信": latest["confidence"] if latest else None,
                    "版本状态": latest["status"] if latest else None,
                    "版本数": len(versions),
                }
            )
        return {
            "场景": fixture.SCENARIO_NAME,
            "合同": fixture.CONTRACT,
            "来源文档": list(fixture.SOURCE_DOCUMENTS.values()),
            "打包顺序": [
                {
                    "步骤": step["key"],
                    "类型": step["kind"],
                    "采用标识": step.get("adoption_id"),
                    "评估编号": step.get("eval_no")
                    or next(
                        (v["eval_no"] for v in fixture.BASELINE_VERSIONS if v["version_id"] == step.get("version_id")),
                        None,
                    ),
                    "记录类别": step.get("category") or step.get("pending_status"),
                }
                for step in fixture.PACK_STEPS
            ],
            "评估图谱": eval_summary,
            "已有签发": self.repo.list_issuances(fixture.CONTRACT_NO),
        }

    # ------------------------------------------------------- standard projection
    def _upsert_module_rows(self, module: str, key_field: str, rows: list[dict[str, Any]]) -> None:
        with store.edit(module):
            existing = store.rows(module)
            index = {str(row.get(key_field)): row for row in existing}
            max_id = max((int(row.get("id", 0)) for row in existing), default=0)
            for raw in rows:
                row = dict(raw)
                status = row.pop("_status", "已确认")
                pending = row.pop("_pending", False)
                key = str(row.get(key_field))
                if key in index:
                    index[key].update(row)
                    index[key]["status"] = status
                    index[key]["pending"] = pending
                else:
                    max_id += 1
                    entry = {"id": max_id, "status": status, "pending": pending, "abnormal": False}
                    entry.update(row)
                    existing.append(entry)

    def _mirror_to_standard_modules(self) -> None:
        c = fixture.CONTRACT
        self._upsert_module_rows(
            "contract",
            "合同编号",
            [
                {
                    **fixture.MIRROR_CONTRACT_FIELDS,
                    "合同名称": c["合同名称"],
                    "签约主体": c["签约主体"],
                    "签订日期": c["签订日期"],
                    "负责人": c["负责人"],
                    "_status": "已确认",
                    "_pending": False,
                }
            ],
        )

        clause_rows = []
        for clause in fixture.CLAUSES:
            available = clause["原文可核对"]
            clause_rows.append(
                {
                    "条款编号": clause["条款编号"],
                    "条款内容": clause["原文摘录"] or clause.get("缺失说明", ""),
                    "条款分类": f"{clause['合同条款号']} {clause['条款标题']}",
                    "关联合同": fixture.CONTRACT_NO,
                    "负责人": "条款抽取·条款组",
                    "附注": (
                        f"位置 {clause['页码']} 第{clause['段落序号']}段；"
                        f"来源 {fixture.SOURCE_DOCUMENTS[clause['文档来源']]['文档编号']}"
                        + ("" if available else "；⚠ 原文缺失")
                    ),
                    "_status": "已确认" if available else "待确认",
                    "_pending": not available,
                }
            )
        self._upsert_module_rows("clause", "条款编号", clause_rows)

        risk_rows = []
        mirror_status = {
            "RISK-S11-DOWN": ("已确认", False),
            "RISK-S11-RECOMP": ("待确认", True),
            "RISK-S11-HIGH": ("已确认", False),
            "RISK-S11-UNKNOWN": ("待确认", True),
            "RISK-S11-MISS": ("草稿", True),
        }
        for eval_no, clause_no in fixture.EVAL_CLAUSE.items():
            versions = self.repo.list_versions(eval_no)
            latest = versions[-1]
            status, pending = mirror_status.get(eval_no, ("待确认", True))
            confidence = latest["confidence"]
            note = (
                f"当前版本 {latest['version_id']}（依据 {latest['basis_id']}）；"
                f"{latest.get('change_note') or latest.get('reason') or ''}"
            )
            if eval_no == "RISK-S11-RECOMP":
                note = "签发时 v2 因迟到补件重算中；当前镜像为 v1 初评。"
            risk_rows.append(
                {
                    "评估编号": eval_no,
                    "条款编号": clause_no,
                    "风险等级": latest["grade"],
                    "置信度值": "—" if confidence is None else str(confidence),
                    "负责人": "风险评估·模型组",
                    "附注": note,
                    "_status": status,
                    "_pending": pending,
                }
            )
        self._upsert_module_rows("risk_result", "评估编号", risk_rows)

        self._upsert_module_rows(
            "review",
            "复核编号",
            [{**fixture.MIRROR_REVIEW, "_status": "已确认", "_pending": False}],
        )
        self._upsert_module_rows(
            "gap",
            "缺失类型",
            [{**fixture.MIRROR_GAP, "_status": "待确认", "_pending": True}],
        )

    def _mirror_risk_row(self, eval_no: str, version: dict[str, Any]) -> None:
        """重跑/迟到判断后把通用风险评估列表的当前态投影到新版本。"""
        try:
            with store.edit("risk_result"):
                rows = store.rows("risk_result")
                for row in rows:
                    if row.get("评估编号") == eval_no:
                        row["风险等级"] = version["grade"]
                        row["置信度值"] = "—" if version.get("confidence") is None else str(version["confidence"])
                        row["附注"] = (
                            f"当前版本 {version['version_id']}（依据 {version['basis_id']}）；"
                            f"{version.get('change_note') or ''}"
                        )
                        break
        except Exception:
            pass

    # -------------------------------------------------------------- locations
    def _location_for(self, clause: dict[str, Any]) -> dict[str, Any]:
        doc = fixture.SOURCE_DOCUMENTS[clause["文档来源"]]
        location: dict[str, Any] = {
            "来源标识": doc["来源标识"],
            "文档编号": doc["文档编号"],
            "文档名称": doc["文档名称"],
            "存档位置": doc.get("存档位置"),
            "条款ID": clause["条款编号"],
            "条款编号": clause["合同条款号"],
            "条款标题": clause["条款标题"],
            "页码": clause["页码"],
            "段落序号": clause["段落序号"],
            "原文可核对": bool(clause["原文可核对"]),
            "字符区间": None,
            "原文摘录": None,
        }
        if clause["原文可核对"] and clause.get("原文摘录"):
            text = clause["正文"]
            quote = clause["原文摘录"]
            start = text.find(quote)
            if start >= 0:
                location["字符区间"] = [start, start + len(quote)]
            location["原文摘录"] = quote
        else:
            location["缺失说明"] = clause.get("缺失说明", "原文位置不可核对")
        return location

    # ----------------------------------------------------------- record build
    def _build_evidence_entry(self, step: dict[str, Any]) -> dict[str, Any]:
        version = self.repo.get_version(step["version_id"])
        if version is None:
            raise IssuanceError(f"打包计划引用了不存在的评估版本：{step['version_id']}", 500)
        eval_no = version["eval_no"]
        clause = fixture.CLAUSE_BY_NO[fixture.EVAL_CLAUSE[eval_no]]
        source = self.repo.get_source(version["source_id"]) if version.get("source_id") else None
        status_text = {
            "review_confirmed": "复核已确认（本轮有效依据）",
            "model_final": "模型定稿（本轮有效依据）",
            "model_uncertain": "模型输出未知（按未知风险登记）",
            "blocked_missing_source": "原文缺失阻断定级（以缺原文登记为据）",
            "model_initial": "模型初版",
            "partial_initial": "初评（依据不完整）",
            "model_rerun": "重跑版本",
            "finalized_after_late_supplement": "迟到补件后定稿",
        }.get(version["status"], version["status"])
        return {
            "采用标识": step["adoption_id"],
            "处置类型": "缺原文登记" if step["category"] == "缺原文" else "签发采用",
            "记录类别": step["category"],
            "评估编号": eval_no,
            "评估版本": version["version"]
            + ("（复核确认版）" if version["status"] == "review_confirmed" else ""),
            "评估版本标识": version["version_id"],
            "评估版本状态": version["status"],
            "依据状态说明": status_text,
            "模型版本": version.get("model_version"),
            "原文位置": self._location_for(clause),
            "风险等级": version["grade"],
            "置信程度": version.get("confidence"),
            "确认意见": version.get("opinion") or None,
            "复核编号": version.get("review_no"),
            "依据标识": version["basis_id"],
            "来源标识": version.get("source_id"),
            "来源名称": source["title"] if source else None,
            "判定依据说明": version.get("reason"),
            "采用原因": step["adoption_reason"],
            "追溯入口": f"/api/issuance/risk-evaluations/{eval_no}",
        }

    def _build_pending_record(self, step: dict[str, Any]) -> dict[str, Any]:
        eval_no = step["eval_no"]
        latest = self.repo.latest_version(eval_no)
        supp = self.repo.get_source("SRC-DOC-SUPP-S11-01")
        return {
            "处置标识": f"PEND-{eval_no}",
            "记录类别": "重算中",
            "评估编号": eval_no,
            "已有版本": (
                f"{latest['version']}：{latest['grade']}（置信{latest['confidence']}，依据不完整）"
                if latest else None
            ),
            "重算目标版本": "v2（未定稿，无有效依据标识）",
            "迟到补件来源": "SRC-DOC-SUPP-S11-01",
            "补件文档编号": supp["document_no"] if supp else "DOC-SUPP-S11-01",
            "补件文档名称": supp["title"] if supp else "迟到原文补件",
            "处置": "本轮签发不引用该重算结论",
            "原因": step["reason"],
            "追溯入口": f"/api/issuance/risk-evaluations/{eval_no}",
        }

    def _build_step_record(self, step: dict[str, Any]) -> dict[str, Any]:
        if step["kind"] == "evidence":
            return self._build_evidence_entry(step)
        return self._build_pending_record(step)

    # -------------------------------------------------------------- issuance
    def create_issuance(
        self,
        contract_no: str | None = None,
        simulate_interrupt_after: int | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self.ensure_scenario()
        if contract_no and contract_no != fixture.CONTRACT_NO:
            raise IssuanceError(f"本场景只登记合同 {fixture.CONTRACT_NO}，收到 {contract_no}", 404)
        if idempotency_key:
            existing = self.repo.find_by_idempotency_key(idempotency_key)
            if existing is not None:
                return self.issuance_view(existing)
        seq = self.repo.next_seq(fixture.CONTRACT_NO)
        today = datetime.now(CN_TZ).strftime("%Y%m%d")
        issuance_id = f"ISS-{today}-{seq:04d}"
        result_id = f"EV-{fixture.CONTRACT_SLUG}-{seq:04d}"
        row = self.repo.create_issuance_row(
            issuance_id=issuance_id,
            result_id=result_id,
            contract_no=fixture.CONTRACT_NO,
            seq=seq,
            idempotency_key=idempotency_key,
            fault_after=simulate_interrupt_after,
        )
        self.repo.add_event(issuance_id, "packaging_started", {"plan_steps": len(fixture.PACK_STEPS)})
        return self.pack(issuance_id, simulate_interrupt_after=simulate_interrupt_after)

    def pack(self, issuance_id: str, simulate_interrupt_after: int | None = None) -> dict[str, Any]:
        row = self.repo.get_issuance(issuance_id)
        if row is None:
            raise IssuanceError(f"签发单 {issuance_id} 不存在", 404)
        if row["status"] == "sealed" and row.get("document_text"):
            return self.issuance_view(row)

        checkpoint = row.get("checkpoint") or {}
        checkpoint.setdefault("steps", [])
        checkpoint.setdefault("entries", [])
        checkpoint.setdefault("pending", [])

        processed = 0
        interrupted = False
        for step in fixture.PACK_STEPS:
            if step["key"] in checkpoint["steps"]:
                continue
            record = self._build_step_record(step)
            if step["kind"] == "evidence":
                checkpoint["entries"].append(record)
            else:
                checkpoint["pending"].append(record)
            checkpoint["steps"].append(step["key"])
            processed += 1
            self.repo.add_event(
                issuance_id,
                "item_packed",
                {"step": step["key"], "采用标识": record.get("采用标识") or record.get("处置标识")},
            )
            if simulate_interrupt_after is not None and processed >= simulate_interrupt_after:
                self.repo.save_checkpoint(issuance_id, checkpoint, "interrupted")
                self.repo.add_event(
                    issuance_id,
                    "packaging_interrupted",
                    {"after_step": step["key"], "packed_steps": list(checkpoint["steps"])},
                )
                interrupted = True
                break
            self.repo.save_checkpoint(issuance_id, checkpoint, "packing")

        if interrupted:
            return self.issuance_view(self.repo.get_issuance(issuance_id))  # type: ignore[arg-type]
        return self._seal(issuance_id, checkpoint)

    def resume_pack(self, issuance_id: str, simulate_interrupt_after: int | None = None) -> dict[str, Any]:
        return self.pack(issuance_id, simulate_interrupt_after=simulate_interrupt_after)

    def _source_manifest(self, entries: list[dict[str, Any]], pending: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ids: list[str] = []
        for entry in entries:
            if entry.get("来源标识"):
                ids.append(entry["来源标识"])
        for record in pending:
            if record.get("迟到补件来源"):
                ids.append(record["迟到补件来源"])
        manifest = []
        seen = set()
        for source_id in ids:
            if source_id in seen:
                continue
            seen.add(source_id)
            source = self.repo.get_source(source_id)
            if source:
                manifest.append(
                    {
                        "来源标识": source["source_id"],
                        "来源类型": source["kind"],
                        "文档编号": source.get("document_no"),
                        "文档名称": source.get("title"),
                    }
                )
        return manifest

    def _seal(self, issuance_id: str, checkpoint: dict[str, Any]) -> dict[str, Any]:
        row = self.repo.get_issuance(issuance_id)
        if row is None:
            raise IssuanceError(f"签发单 {issuance_id} 不存在", 404)
        entries = checkpoint["entries"]
        for index, entry in enumerate(entries, start=1):
            entry["条目序号"] = index
        pending = checkpoint["pending"]
        category_counts = Counter(entry["记录类别"] for entry in entries)
        sealed_at = now_cn()

        document: dict[str, Any] = {
            "文件类型": "合同签发证据文件",
            "规范版本": "contract-issuance-evidence/1.0",
            "结果标识": row["result_id"],
            "签发标识": row["issuance_id"],
            "签发轮次": row["seq"],
            "签发时间": sealed_at,
            "签发主体": "合同审查台 · 审核报告签发证据服务",
            "用途声明": (
                "本文件是审核报告的离线签发证据：每条判断携带原文位置、评估版本与确认意见；"
                "审计人可凭结果标识或评估编号回到风险评估版本链，核对每个判断为何被本轮签发引用。"
            ),
            "合同": fixture.CONTRACT,
            "签发范围": {
                "范围标识": f"SCOPE-{fixture.CONTRACT_SLUG}-{row['seq']:04d}",
                "依据截止时间": sealed_at,
                "证据条目数": len(entries),
                "采用标识清单": [entry["采用标识"] for entry in entries],
                "分类计数": dict(category_counts),
                "未知风险记录标识": [e["采用标识"] for e in entries if e["记录类别"] == "未知风险"],
                "缺原文记录标识": [e["采用标识"] for e in entries if e["记录类别"] == "缺原文"],
                "未纳入本轮签发": pending,
            },
            "证据条目": entries,
            "未知风险记录": [e for e in entries if e["记录类别"] == "未知风险"],
            "缺失原文记录": [e for e in entries if e["记录类别"] == "缺原文"],
            "重算中记录": pending,
            "来源清单": self._source_manifest(entries, pending),
        }
        body_hash = sha256_text(canonical_json(document))
        document["完整性"] = {
            "哈希算法": "SHA-256",
            "哈希范围": "除『完整性』块外的规范 JSON（键排序、紧凑分隔、中文不转义）",
            "正文哈希": body_hash,
        }
        # 封存文件采用缩进 + 键排序的规范排版，便于审计人离线阅读；
        # 其整文件 SHA-256 作为 ETag/artifact_sha256，重复下载逐字节一致。
        artifact_text = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2)
        artifact_hash = sha256_text(artifact_text)
        self.repo.seal_issuance(issuance_id, artifact_text, artifact_hash)
        self.repo.add_event(
            issuance_id,
            "packaging_completed",
            {"entries": len(entries), "pending": len(pending), "artifact_sha256": artifact_hash},
        )
        return self.issuance_view(self.repo.get_issuance(issuance_id))  # type: ignore[arg-type]

    # --------------------------------------------------------------- retrieval
    def get_issuance(self, issuance_id: str) -> dict[str, Any]:
        row = self.repo.get_issuance(issuance_id)
        if row is None:
            raise IssuanceError(f"签发单 {issuance_id} 不存在", 404)
        return self.issuance_view(row)

    def list_issuances(self, contract_no: str | None = None) -> list[dict[str, Any]]:
        return [self.issuance_view(row) for row in self.repo.list_issuances(contract_no)]

    def latest_sealed(self, contract_no: str | None = None) -> dict[str, Any] | None:
        target = contract_no or fixture.CONTRACT_NO
        for row in self.repo.list_issuances(target):
            if row["status"] == "sealed":
                return self.issuance_view(row)
        return None

    def issuance_view(self, row: dict[str, Any]) -> dict[str, Any]:
        checkpoint = row.get("checkpoint") or {}
        document = None
        if row.get("status") == "sealed" and row.get("document_text"):
            try:
                document = json.loads(row["document_text"])
            except json.JSONDecodeError:
                document = None
        entries = checkpoint.get("entries", [])
        pending = checkpoint.get("pending", [])
        referenced: set[str] = set()
        for entry in entries:
            if entry.get("评估编号"):
                referenced.add(entry["评估编号"])
        for record in pending:
            if record.get("评估编号"):
                referenced.add(record["评估编号"])
        return {
            "issuance_id": row["issuance_id"],
            "result_id": row["result_id"],
            "contract_no": row["contract_no"],
            "seq": row["seq"],
            "status": row["status"],
            "packed_steps": checkpoint.get("steps", []),
            "packed_entry_count": len(entries),
            "pending_count": len(pending),
            "total_steps": len(fixture.PACK_STEPS),
            "adoption_ids": [entry.get("采用标识") for entry in entries],
            "referenced_eval_nos": sorted(referenced),
            "artifact_sha256": row.get("artifact_sha256"),
            "body_sha256": (document or {}).get("完整性", {}).get("正文哈希"),
            "idempotency_key": row.get("idempotency_key"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
            "sealed_at": row.get("sealed_at"),
            "evidence_url": f"/api/issuance/{row['issuance_id']}/evidence",
            "result_url": f"/api/issuance/results/{row['result_id']}/evidence",
            "verify_url": f"/api/issuance/{row['issuance_id']}/verify",
            "events": self.repo.list_events(row["issuance_id"]),
            "evidence_document": document,
        }

    def get_evidence_artifact(
        self, issuance_id: str | None = None, result_id: str | None = None
    ) -> tuple[bytes, str, str, dict[str, Any]]:
        if issuance_id:
            row = self.repo.get_issuance(issuance_id)
        elif result_id:
            row = self.repo.get_by_result_id(result_id)
        else:
            raise IssuanceError("必须提供 issuance_id 或 result_id", 400)
        if row is None:
            raise IssuanceError("签发证据不存在", 404)
        if row["status"] != "sealed" or not row.get("document_text"):
            raise IssuanceError(
                f"签发 {row['issuance_id']} 当前状态为 {row['status']}，"
                "打包检查点未完成；请调用 /pack 续包后再领取证据文件",
                409,
            )
        filename = f"issuance-evidence-{row['result_id']}.json"
        return row["document_text"].encode("utf-8"), filename, row["artifact_sha256"] or "", row

    def ensure_evidence_for_report(self, contract_no: str | None = None) -> dict[str, Any]:
        """审核报告导出入口：取该合同最近一次封存签发；没有则当场完成一轮签发。"""
        self.ensure_scenario()
        view = self.latest_sealed(contract_no)
        if view is not None:
            return view
        return self.create_issuance(contract_no=contract_no)

    # --------------------------------------------------------------- verify
    def verify_issuance(self, issuance_id: str) -> dict[str, Any]:
        row = self.repo.get_issuance(issuance_id)
        if row is None:
            raise IssuanceError(f"签发单 {issuance_id} 不存在", 404)
        if row["status"] != "sealed" or not row.get("document_text"):
            raise IssuanceError(f"签发 {issuance_id} 尚未封存，无法核对", 409)

        text = row["document_text"]
        document = json.loads(text)
        full_hash_ok = sha256_text(text) == (row["artifact_sha256"] or "")
        body_without_integrity = {k: v for k, v in document.items() if k != "完整性"}
        body_hash_ok = (
            sha256_text(canonical_json(body_without_integrity))
            == document.get("完整性", {}).get("正文哈希")
        )

        item_checks: list[dict[str, Any]] = []
        seen_adoption: set[str] = set()
        for entry in document.get("证据条目", []):
            problems: list[str] = []
            checks: dict[str, bool] = {}
            adoption_id = entry.get("采用标识")
            if not adoption_id:
                problems.append("缺少采用标识")
            elif adoption_id in seen_adoption:
                problems.append(f"采用标识重复：{adoption_id}")
            else:
                seen_adoption.add(adoption_id)
            checks["采用标识齐全且唯一"] = bool(adoption_id) and adoption_id not in problems

            eval_no = entry.get("评估编号")
            version_id = entry.get("评估版本标识")
            version = self.repo.get_version(version_id) if version_id else None
            checks["评估版本可回溯"] = version is not None and version.get("eval_no") == eval_no
            if version is None:
                problems.append(f"评估版本标识 {version_id} 在版本链中不存在")

            basis_ok = False
            if version is not None:
                grade_ok = entry.get("风险等级") == version["grade"]
                conf_entry = entry.get("置信程度")
                conf_ver = version.get("confidence")
                conf_ok = (conf_entry is None and conf_ver is None) or (
                    isinstance(conf_entry, (int, float)) and isinstance(conf_ver, (int, float))
                    and abs(float(conf_entry) - float(conf_ver)) < 1e-9
                )
                opinion_ok = (entry.get("确认意见") or None) == (version.get("opinion") or None)
                basis_id_ok = entry.get("依据标识") == version["basis_id"]
                basis_ok = grade_ok and conf_ok and opinion_ok and basis_id_ok
                checks["等级与版本一致"] = grade_ok
                checks["置信程度与版本一致"] = conf_ok
                checks["确认意见与版本一致"] = opinion_ok
                checks["依据标识指向同一版本"] = basis_id_ok
                if not grade_ok:
                    problems.append(
                        f"等级不一致：文件 {entry.get('风险等级')} vs 版本 {version['grade']}"
                    )
                if not conf_ok:
                    problems.append(f"置信程度不一致：文件 {conf_entry} vs 版本 {conf_ver}")
                if not opinion_ok:
                    problems.append("确认意见与版本行冻结意见不一致")
                if not basis_id_ok:
                    problems.append(
                        f"依据标识不一致：文件 {entry.get('依据标识')} vs 版本 {version['basis_id']}"
                    )

            location = entry.get("原文位置") or {}
            if entry.get("记录类别") == "缺原文":
                loc_ok = location.get("原文可核对") is False and bool(location.get("缺失说明"))
                gap = self.repo.get_source("SRC-GAP-S11-ORIG")
                checks["缺原文已单独登记"] = loc_ok and gap is not None
                if not loc_ok:
                    problems.append("缺原文条目缺少不可核对位置与缺失说明")
                if gap is None:
                    problems.append("缺少 GAP-S11-ORIG 缺原文登记来源")
            else:
                clause = fixture.CLAUSE_BY_NO.get(fixture.EVAL_CLAUSE.get(eval_no, ""))
                slice_ok = False
                if clause and location.get("原文可核对"):
                    start, end = location.get("字符区间") or [None, None]
                    quote = location.get("原文摘录")
                    slice_ok = (
                        isinstance(start, int) and isinstance(end, int)
                        and clause["正文"][start:end] == quote
                        and quote == clause.get("原文摘录")
                    )
                checks["原文位置可切片复核"] = slice_ok
                if not slice_ok:
                    problems.append("原文位置字符区间无法复现摘录")

            checks["采用原因非空"] = bool(str(entry.get("采用原因") or "").strip())
            if not checks["采用原因非空"]:
                problems.append("缺少采用原因")

            item_checks.append(
                {
                    "采用标识": adoption_id,
                    "记录类别": entry.get("记录类别"),
                    "评估编号": eval_no,
                    "评估版本标识": version_id,
                    "依据标识": entry.get("依据标识"),
                    "等级": entry.get("风险等级"),
                    "置信程度": entry.get("置信程度"),
                    "确认意见": entry.get("确认意见"),
                    "同一份有效依据": basis_ok,
                    "核对项": checks,
                    "consistent": not problems,
                    "问题": problems,
                }
            )

        counts = Counter(e.get("记录类别") for e in document.get("证据条目", []))
        coverage = {
            "高风险恰好一条": counts.get("高风险") == 1,
            "未知风险恰好一条": counts.get("未知风险") == 1,
            "缺原文恰好一条": counts.get("缺原文") == 1,
            "复核降级恰好一条": counts.get("复核降级") == 1,
        }
        coverage_ok = all(coverage.values())
        all_items_ok = all(item["consistent"] for item in item_checks)
        ok = full_hash_ok and body_hash_ok and all_items_ok and coverage_ok

        down_check = next((c for c in item_checks if c["采用标识"] == "ADOPT-S11-DOWN"), None)
        report = {
            "ok": ok,
            "核对结论": "全部通过：文件所列等级、置信程度与确认意见均来自同一份有效依据，且每条采用均可回溯。"
            if ok
            else "存在不一致项，见各条目问题。",
            "issuance_id": issuance_id,
            "result_id": document.get("结果标识"),
            "content_sha256": row["artifact_sha256"],
            "hash_checks": {"下载件全文哈希一致": full_hash_ok, "正文哈希一致": body_hash_ok},
            "分类覆盖": dict(counts),
            "覆盖检查": coverage,
            "条目核对": item_checks,
            "复核依据同一性": {
                "采用标识": "ADOPT-S11-DOWN",
                "依据标识": down_check["依据标识"] if down_check else None,
                "等级/置信/意见同源": bool(down_check and down_check["同一份有效依据"]),
            },
            "两个下载件对照说明": "请对同一 evidence_url 的两次完整下载比较 referenced_eval_nos 与 sha256。",
        }
        self.repo.add_event(issuance_id, "evidence_verified", {"ok": ok})
        return report

    # ------------------------------------------------------------- risk trace
    def risk_trace(self, eval_no: str) -> dict[str, Any]:
        versions = self.repo.list_versions(eval_no)
        if not versions:
            raise IssuanceError(f"风险评估编号 {eval_no} 不存在", 404)
        chain = []
        for index, version in enumerate(versions):
            nxt = versions[index + 1] if index + 1 < len(versions) else None
            chain.append(
                {
                    **version,
                    "上一版本标识": version.get("parent_version_id"),
                    "下一版本标识": nxt["version_id"] if nxt else None,
                    "是否当前版本": index == len(versions) - 1,
                }
            )
        current = versions[-1]
        return {
            "评估编号": eval_no,
            "当前结论": {
                "版本标识": current["version_id"],
                "版本": current["version"],
                "等级": current["grade"],
                "置信程度": current.get("confidence"),
                "依据标识": current["basis_id"],
                "模型版本": current.get("model_version"),
                "状态": current["status"],
            },
            "版本链": chain,
            "被签发引用": self.repo.issuances_referencing_eval(eval_no),
            "通用评估接口": f"/api/risk_result?keyword={eval_no}",
        }

    def rerun_classification(self, eval_no: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        self.ensure_scenario()
        payload = payload or {}
        versions = self.repo.list_versions(eval_no)
        if not versions:
            raise IssuanceError(f"风险评估编号 {eval_no} 不存在，无法重跑", 404)
        parent = versions[-1]
        spec = fixture.RERUN_SPECS.get(eval_no, {})
        seq = parent["seq"] + 1
        version_id = f"EVV-{eval_no.removeprefix('RISK-')}-{seq}"
        new_version = {
            "version_id": version_id,
            "eval_no": eval_no,
            "version": f"v{seq}",
            "seq": seq,
            "model_version": payload.get("model_version") or spec.get("model_version") or parent.get("model_version"),
            "grade": payload.get("grade") or spec.get("grade") or parent["grade"],
            "confidence": payload.get("confidence")
            if payload.get("confidence") is not None
            else spec.get("confidence", parent.get("confidence")),
            "basis_id": payload.get("basis_id") or spec.get("basis_id") or f"BASIS-{eval_no}-V{seq}-RERUN",
            "source_id": parent.get("source_id"),
            "review_no": None,
            "opinion": "",
            "status": "model_rerun",
            "parent_version_id": parent["version_id"],
            "change_note": payload.get("change_note") or spec.get("change_note") or "风险评估分类重跑，追加新版本。",
            "reason": payload.get("reason") or spec.get("reason") or "重跑分类结果，不覆盖历史版本。",
            "created_at": now_cn(),
        }
        self.repo.append_version(new_version)
        self._mirror_risk_row(eval_no, new_version)
        self.repo.add_event(None, "risk_classification_rerun", {
            "eval_no": eval_no, "old_version": parent["version_id"], "new_version": version_id,
            "old_grade": parent["grade"], "new_grade": new_version["grade"],
        })
        return self.risk_trace(eval_no)

    def add_late_judgment(self, contract_no: str | None = None, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        self.ensure_scenario()
        if contract_no and contract_no != fixture.CONTRACT_NO:
            raise IssuanceError(f"本场景只登记合同 {fixture.CONTRACT_NO}", 404)
        payload = payload or {}
        spec = fixture.LATE_RECOMPLETION
        eval_no = payload.get("eval_no") or spec["eval_no"]
        existing = self.repo.list_versions(eval_no)
        target_version = payload.get("version") or spec["version"]
        if any(v["version"] == target_version for v in existing):
            return {"created": False, "message": "该迟到判断版本已存在，返回既有版本链。", "trace": self.risk_trace(eval_no)}
        parent = existing[-1] if existing else None
        seq = (parent["seq"] if parent else 0) + 1
        version_id = f"EVV-{eval_no.removeprefix('RISK-')}-{seq}"
        new_version = {
            **spec,
            "eval_no": eval_no,
            "version": target_version if not payload.get("version") else payload["version"],
            "seq": seq,
            "version_id": version_id,
            "grade": payload.get("grade") or spec["grade"],
            "confidence": payload.get("confidence") if payload.get("confidence") is not None else spec["confidence"],
            "parent_version_id": parent["version_id"] if parent else None,
            "created_at": now_cn(),
        }
        self.repo.append_version(new_version)
        source = self.repo.get_source(new_version["source_id"])
        self._mirror_risk_row(eval_no, new_version)
        self.repo.add_event(None, "late_judgment_added", {
            "eval_no": eval_no, "version_id": version_id, "source_id": new_version["source_id"],
        })
        return {
            "created": True,
            "message": "迟到原文补件对应的新增判断已作为独立来源版本登记，不改动已封存签发。",
            "judgment": new_version,
            "source": source,
            "trace": self.risk_trace(eval_no),
        }


# 进程内单例：路由与（可选的）脚本共用同一服务。
issuance_service = IssuanceEvidenceService()
