"""签发证据功能的验收测试：逐条采用标识、同依据复核、中断续包、
两次下载对照、版本重跑谱系与迟到判断独立来源。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.issuance.repository import IssuanceRepository
from app.issuance.service import IssuanceEvidenceService, canonical_json, sha256_text
from app.issuance import fixture


@pytest.fixture()
def svc(tmp_path: Path) -> IssuanceEvidenceService:
    repo = IssuanceRepository(tmp_path / "issuance-test.sqlite3")
    return IssuanceEvidenceService(repo=repo, mirror_standard=False)


def _download(svc: IssuanceEvidenceService, iid: str) -> dict:
    content, filename, etag, row = svc.get_evidence_artifact(issuance_id=iid)
    assert filename.endswith(".json")
    assert etag == sha256_text(content.decode("utf-8"))
    return json.loads(content.decode("utf-8"))


def _eval_ids(doc: dict) -> set[str]:
    ids: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "评估编号" and isinstance(value, str):
                    ids.add(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(doc)
    return ids


class TestScenarioGraph:
    def test_scenario_contains_required_categories(self, svc: IssuanceEvidenceService):
        overview = svc.scenario_overview()
        assert overview["合同"]["合同编号"] == fixture.CONTRACT_NO
        grades = {item["评估编号"]: item["当前等级"] for item in overview["评估图谱"]}
        assert grades["RISK-S11-HIGH"] == "高风险"
        assert grades["RISK-S11-UNKNOWN"] == "未知"
        assert grades["RISK-S11-MISS"] == "缺原文"
        # 复核降级项的当前基线版本是 v2 中风险。
        assert grades["RISK-S11-DOWN"] == "中风险"
        assert len(fixture.PACK_STEPS) == 5

    def test_baseline_sources_are_distinct(self, svc: IssuanceEvidenceService):
        svc.ensure_scenario()
        sources = {s["source_id"] for s in svc.repo.list_sources()}
        assert {
            "SRC-DOC-HT-S11-01",
            "SRC-DOC-SUPP-S11-01",
            "SRC-REVI-S11-DOWN",
            "SRC-GAP-S11-ORIG",
        }.issubset(sources)


class TestPackagingInterruptAndSeal:
    def test_interrupt_after_first_item_then_resume(self, svc: IssuanceEvidenceService):
        created = svc.create_issuance(simulate_interrupt_after=1)
        iid = created["issuance_id"]
        assert created["status"] == "interrupted"
        assert created["packed_steps"] == ["down"]
        assert created["adoption_ids"] == ["ADOPT-S11-DOWN"]
        # 中断态不能领取证据文件。
        with pytest.raises(Exception) as exc:
            svc.get_evidence_artifact(issuance_id=iid)
        assert exc.value.status_code == 409

        resumed = svc.resume_pack(iid)
        assert resumed["status"] == "sealed"
        assert resumed["packed_steps"] == ["down", "recomp", "high", "unknown", "miss"]
        assert resumed["adoption_ids"] == [
            "ADOPT-S11-DOWN",
            "ADOPT-S11-HIGH",
            "ADOPT-S11-UNKNOWN",
            "ADOPT-S11-MISS",
        ]
        assert resumed["result_id"].startswith("EV-HT2026S11001-")

    def test_direct_full_pack_seals_complete_scope(self, svc: IssuanceEvidenceService):
        view = svc.create_issuance()
        assert view["status"] == "sealed"
        doc = _download(svc, view["issuance_id"])

        assert doc["文件类型"] == "合同签发证据文件"
        assert doc["结果标识"] == view["result_id"]
        assert doc["签发标识"] == view["issuance_id"]
        scope = doc["签发范围"]
        assert scope["分类计数"] == {
            "复核降级": 1,
            "高风险": 1,
            "未知风险": 1,
            "缺原文": 1,
        }
        assert len(doc["证据条目"]) == 4
        # 未知与缺原文分别成账。
        assert [e["采用标识"] for e in doc["未知风险记录"]] == ["ADOPT-S11-UNKNOWN"]
        assert [e["采用标识"] for e in doc["缺失原文记录"]] == ["ADOPT-S11-MISS"]
        # 正在重算的下一项只进范围、不产生采用标识。
        assert doc["重算中记录"][0]["评估编号"] == "RISK-S11-RECOMP"
        assert "不引用" in doc["重算中记录"][0]["处置"]

    def test_each_entry_has_location_version_opinion_and_reason(self, svc: IssuanceEvidenceService):
        view = svc.create_issuance()
        doc = _download(svc, view["issuance_id"])
        for entry in doc["证据条目"]:
            assert entry["采用标识"]
            assert entry["采用原因"].strip()
            assert entry["评估编号"].startswith("RISK-S11-")
            assert entry["评估版本标识"].startswith("EVV-")
            assert entry["依据标识"].startswith("BASIS-")
            loc = entry["原文位置"]
            assert loc["文档编号"] and loc["条款编号"] and loc["页码"]
            if entry["记录类别"] == "缺原文":
                assert loc["原文可核对"] is False
                assert loc["缺失说明"]
            else:
                assert loc["原文可核对"] is True
                start, end = loc["字符区间"]
                clause = fixture.CLAUSE_BY_NO[
                    fixture.EVAL_CLAUSE[entry["评估编号"]]
                ]
                assert clause["正文"][start:end] == loc["原文摘录"]
        down = next(e for e in doc["证据条目"] if e["采用标识"] == "ADOPT-S11-DOWN")
        assert down["风险等级"] == "中风险"
        assert down["置信程度"] == 0.86
        assert down["复核编号"] == "REVI-S11-DOWN"
        assert "降级" in down["确认意见"]
        high = next(e for e in doc["证据条目"] if e["采用标识"] == "ADOPT-S11-HIGH")
        assert high["风险等级"] == "高风险"
        assert high["置信程度"] == 0.94
        assert high["确认意见"] is None


class TestDownloadRetryEquivalence:
    def test_two_downloads_are_byte_identical_and_same_eval_refs(
        self, svc: IssuanceEvidenceService
    ):
        view = svc.create_issuance(simulate_interrupt_after=2)
        assert view["status"] == "interrupted"
        view = svc.resume_pack(view["issuance_id"])
        assert view["status"] == "sealed"

        first, _, hash1, _ = svc.get_evidence_artifact(issuance_id=view["issuance_id"])
        second, _, hash2, row = svc.get_evidence_artifact(result_id=view["result_id"])
        assert first == second
        assert hash1 == hash2 == row["artifact_sha256"]
        doc_a = json.loads(first)
        doc_b = json.loads(second)
        assert _eval_ids(doc_a) == _eval_ids(doc_b)
        assert _eval_ids(doc_a) == {
            "RISK-S11-DOWN",
            "RISK-S11-RECOMP",
            "RISK-S11-HIGH",
            "RISK-S11-UNKNOWN",
            "RISK-S11-MISS",
        }
        # 正文哈希可独立复算。
        body = {k: v for k, v in doc_a.items() if k != "完整性"}
        assert sha256_text(canonical_json(body)) == doc_a["完整性"]["正文哈希"]


class TestVerifySameBasis:
    def test_verify_reports_all_consistent_and_basis_unity(self, svc: IssuanceEvidenceService):
        view = svc.create_issuance()
        report = svc.verify_issuance(view["issuance_id"])
        assert report["ok"] is True, json.dumps(report, ensure_ascii=False, indent=2)
        assert report["hash_checks"] == {"下载件全文哈希一致": True, "正文哈希一致": True}
        basis = report["复核依据同一性"]
        assert basis["采用标识"] == "ADOPT-S11-DOWN"
        assert basis["依据标识"] == "BASIS-S11-DOWN-R2"
        assert basis["等级/置信/意见同源"] is True
        for item in report["条目核对"]:
            assert item["consistent"] is True, item["问题"]


class TestRerunLineage:
    def test_rerun_appends_version_and_old_file_keeps_old_conclusion(
        self, svc: IssuanceEvidenceService
    ):
        view = svc.create_issuance()
        iid = view["issuance_id"]
        old_bytes, _, old_hash, _ = svc.get_evidence_artifact(issuance_id=iid)
        old_doc = json.loads(old_bytes)
        old_high = next(e for e in old_doc["证据条目"] if e["采用标识"] == "ADOPT-S11-HIGH")
        assert old_high["风险等级"] == "高风险"
        assert old_high["评估版本标识"] == "EVV-S11-HIGH-1"

        trace = svc.rerun_classification("RISK-S11-HIGH")
        assert trace["当前结论"]["版本标识"] == "EVV-S11-HIGH-2"
        assert trace["当前结论"]["等级"] == "中风险"
        chain = trace["版本链"]
        assert [v["version_id"] for v in chain] == ["EVV-S11-HIGH-1", "EVV-S11-HIGH-2"]
        assert chain[0]["下一版本标识"] == "EVV-S11-HIGH-2"
        assert chain[1]["上一版本标识"] == "EVV-S11-HIGH-1"
        assert "EVV-S11-HIGH-2" in [v["version_id"] for v in chain]

        # 旧证据文件逐字节不变，仍能凭旧版本标识定位当时的高风险结论。
        new_bytes, _, new_hash, _ = svc.get_evidence_artifact(issuance_id=iid)
        assert new_bytes == old_bytes
        assert new_hash == old_hash
        old_trace = svc.risk_trace("RISK-S11-HIGH")
        old_version = next(v for v in old_trace["版本链"] if v["version_id"] == "EVV-S11-HIGH-1")
        assert old_version["grade"] == "高风险"
        assert old_version["confidence"] == 0.94
        assert old_version["下一版本标识"] == "EVV-S11-HIGH-2"
        # 旧签发单出现在该评估的被引用列表中。
        assert iid in old_trace["被签发引用"]
        # 核对仍然通过：历史冻结依据在签发时点有效。
        assert svc.verify_issuance(iid)["ok"] is True


class TestLateJudgmentSeparateSource:
    def test_late_judgment_has_own_source_and_does_not_change_old_scope(
        self, svc: IssuanceEvidenceService
    ):
        view = svc.create_issuance()
        iid = view["issuance_id"]
        before = _eval_ids(_download(svc, iid))
        before_bytes, _, _, _ = svc.get_evidence_artifact(issuance_id=iid)

        result = svc.add_late_judgment(fixture.CONTRACT_NO, {"eval_no": "RISK-S11-RECOMP"})
        assert result["created"] is True
        judgment = result["judgment"]
        assert judgment["version_id"] == "EVV-S11-RECOMP-2"
        assert judgment["source_id"] == "SRC-DOC-SUPP-S11-01"
        assert result["source"]["source_id"] == "SRC-DOC-SUPP-S11-01"
        assert judgment["grade"] == "高风险"
        # 独立来源不同于正文来源与复核来源。
        assert judgment["source_id"] != "SRC-DOC-HT-S11-01"
        assert judgment["source_id"] != "SRC-REVI-S11-DOWN"

        after_bytes, _, _, _ = svc.get_evidence_artifact(issuance_id=iid)
        assert after_bytes == before_bytes
        assert _eval_ids(json.loads(after_bytes)) == before
        # 新判断可经版本链单独取回。
        trace = svc.risk_trace("RISK-S11-RECOMP")
        assert trace["当前结论"]["版本标识"] == "EVV-S11-RECOMP-2"
        assert trace["版本链"][-1]["source_id"] == "SRC-DOC-SUPP-S11-01"


class TestIdempotencyAndRouting:
    def test_idempotency_key_returns_same_issuance(self, svc: IssuanceEvidenceService):
        first = svc.create_issuance(idempotency_key="KEY-1")
        second = svc.create_issuance(idempotency_key="KEY-1")
        assert first["issuance_id"] == second["issuance_id"]
        assert first["result_id"] == second["result_id"]

    def test_router_routes_registered(self):
        from app.main import app

        # 新版 Starlette 把 include_router 的结果包成懒加载 _IncludedRouter，
        # 以 OpenAPI 路径表为准核验路由注册。
        paths = set(app.openapi()["paths"].keys())
        for expected in [
            "/api/issuance",
            "/api/issuance/scenario",
            "/api/issuance/{issuance_id}",
            "/api/issuance/{issuance_id}/evidence",
            "/api/issuance/{issuance_id}/verify",
            "/api/issuance/{issuance_id}/pack",
            "/api/issuance/results/{result_id}/evidence",
            "/api/issuance/risk-evaluations/{eval_no}",
            "/api/issuance/risk-evaluations/{eval_no}/rerun",
            "/api/report/issuance-evidence",
            "/api/report/issuance",
        ]:
            assert expected in paths, f"缺少路由 {expected}"
