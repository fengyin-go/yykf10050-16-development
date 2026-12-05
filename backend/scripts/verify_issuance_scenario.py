#!/usr/bin/env python3
"""S11 签发证据端到端核对脚本（仅用标准库，对运行中的后端发 HTTP 请求）。

完整复现任务验收叙述：
  1. 对含高风险 / 未知 / 缺原文各一条（另含复核降级项）的合同发起签发；
  2. 打包在第一项（复核降级项）之后模拟中断，再续包到封存；
  3. 模拟一次下载中断（只取前若干字节即断开），随后两次完整领取同一签发证据；
  4. 逐条核对采用标识、原因、原文位置、评估版本与确认意见，并调用 /verify
     确认等级、置信程度、意见同属一份有效依据；
  5. 对照两个完整下载件引用的全部评估编号与 SHA-256；
  6. 触发风险评估重跑分类，凭旧文件中的版本标识定位当时结论并核对新旧谱系；
  7. 登记迟到原文补件带来的新增判断，确认其独立来源且不改写旧签发范围；
  8. 经审核报告导出别名 /api/report/issuance-evidence 领取同一证据。

用法：
    python scripts/verify_issuance_scenario.py [--base-url http://127.0.0.1:8000]
                                               [--out /workspace/verify-output]
退出码 0 表示全部核对通过。
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any


class CheckBook:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"name": name, "ok": bool(ok), "detail": detail})
        flag = "PASS" if ok else "FAIL"
        print(f"[{flag}] {name}" + (f" — {detail}" if detail else ""))
        return ok

    @property
    def failed(self) -> list[dict[str, Any]]:
        return [c for c in self.checks if not c["ok"]]


class Client:
    def __init__(self, base_url: str) -> None:
        parsed = urllib.parse.urlparse(base_url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 80
        self.prefix = parsed.path.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 30,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        data = None
        hdrs = dict(headers or {})
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json; charset=utf-8")
        try:
            conn.request(method, self.prefix + path, body=data, headers=hdrs)
            resp = conn.getresponse()
            payload = resp.read()
            # HTTP 头名称大小写不敏感，统一转小写便于核对。
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, payload
        finally:
            conn.close()

    def partial_get(self, path: str, n: int = 256) -> tuple[int, bytes]:
        """只读取前 n 字节即断开，模拟下载中途中断。"""
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        try:
            conn.request("GET", self.prefix + path, headers={"Accept": "application/json"})
            resp = conn.getresponse()
            chunk = resp.read(n)
            return resp.status, chunk
        finally:
            conn.close()

    def json(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        status, _headers, payload = self.request(method, path, body)
        if status >= 400:
            raise RuntimeError(f"{method} {path} -> {status}: {payload.decode('utf-8', 'replace')}")
        return json.loads(payload.decode("utf-8"))


def eval_ids(node: Any) -> set[str]:
    ids: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "评估编号" and isinstance(item, str):
                    ids.add(item)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(node)
    return ids


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wait_health(client: Client, book: CheckBook, tries: int = 40) -> None:
    for _ in range(tries):
        try:
            status, _h, payload = client.request("GET", "/api/health")
            if status == 200 and json.loads(payload).get("ok"):
                book.check("后端健康检查", True, payload.decode())
                return
        except OSError:
            pass
        time.sleep(0.5)
    book.check("后端健康检查", False, "服务未在预期时间内就绪")
    raise SystemExit(1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "verify-output"))
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    client = Client(args.base_url)
    book = CheckBook()
    wait_health(client, book)

    # 0. 场景图谱：确认合同含三类必核风险。
    # 注意：场景概览的“当前等级”会被后续重跑改变；三类必核身份以追加式
    # 版本链中的基线版本为准（基线不可变），这样脚本在已演练过的库上也可重跑。
    scenario = client.json("GET", "/api/issuance/scenario")
    print("\n=== 场景合同 ===")
    print(json.dumps(scenario["合同"], ensure_ascii=False, indent=2))

    def baseline_grade(eval_no: str, version_id: str | None = None) -> str:
        versions = client.json(
            "GET", f"/api/issuance/risk-evaluations/{eval_no}/versions"
        )["versions"]
        target = next((v for v in versions if v["version_id"] == version_id), versions[0])
        return target["grade"]

    high_base = baseline_grade("RISK-S11-HIGH", "EVV-S11-HIGH-1")
    unknown_base = baseline_grade("RISK-S11-UNKNOWN", "EVV-S11-UNKNOWN-1")
    miss_base = baseline_grade("RISK-S11-MISS", "EVV-S11-MISS-1")
    down_reviewed = baseline_grade("RISK-S11-DOWN", "EVV-S11-DOWN-2")
    book.check("场景基线含高风险一条（EVV-S11-HIGH-1）", high_base == "高风险", high_base)
    book.check("场景基线含未知风险一条（EVV-S11-UNKNOWN-1）", unknown_base == "未知", unknown_base)
    book.check("场景基线含缺原文一条（EVV-S11-MISS-1）", miss_base == "缺原文", miss_base)
    book.check("场景基线含复核降级项（EVV-S11-DOWN-2 中风险）", down_reviewed == "中风险", down_reviewed)

    # 1. 发起签发，打包第一项（复核降级项）后模拟中断。
    print("\n=== 发起签发（打包第 1 项后模拟中断）===")
    created = client.json(
        "POST",
        "/api/issuance",
        {"contract_no": "HT-2026-S11-001", "simulate_interrupt_after": 1},
    )
    iid = created["issuance_id"]
    rid = created["result_id"]
    print(json.dumps({k: created[k] for k in ("issuance_id", "result_id", "status", "packed_steps", "adoption_ids")},
                     ensure_ascii=False, indent=2))
    book.check("中断后签发状态为 interrupted", created["status"] == "interrupted", created["status"])
    book.check("中断时仅打包完第一项", created["packed_steps"] == ["down"], str(created["packed_steps"]))
    book.check("第一项是复核降级采用标识", created["adoption_ids"] == ["ADOPT-S11-DOWN"],
               str(created["adoption_ids"]))

    # 中断态领取应被拒绝（409）。
    status, _h, _p = client.request("GET", f"/api/issuance/{iid}/evidence")
    book.check("未封存时领取证据返回 409", status == 409, f"HTTP {status}")

    # 2. 续包完成。
    print("\n=== 重试/续包同一签发 ===")
    resumed = client.json("POST", f"/api/issuance/{iid}/pack", {})
    book.check("续包后状态 sealed", resumed["status"] == "sealed", resumed["status"])
    book.check("续包检查点覆盖全部 5 个打包步骤",
               resumed["packed_steps"] == ["down", "recomp", "high", "unknown", "miss"],
               str(resumed["packed_steps"]))
    book.check("封存后产生 4 个采用标识", len(resumed["adoption_ids"]) == 4, str(resumed["adoption_ids"]))

    evidence_path = f"/api/issuance/{iid}/evidence"

    # 3. 先做一次“下载中断”模拟：只读 256 字节即断开。
    print("\n=== 模拟下载中断（部分读取后断开）===")
    partial_status, partial_chunk = client.partial_get(evidence_path, n=256)
    book.check("中断请求得到 200 但只取得片段", partial_status == 200 and len(partial_chunk) <= 256,
               f"status={partial_status}, bytes={len(partial_chunk)}")
    (out_dir / "download-interrupted-partial.bin").write_bytes(partial_chunk)

    # 4. 中断后重试，两次完整领取同一签发证据（“两个下载件”）。
    print("\n=== 中断后两次完整下载同一签发证据 ===")
    st1, h1, bytes_a = client.request("GET", evidence_path)
    st2, h2, bytes_b = client.request("GET", evidence_path)
    book.check("两次完整下载均为 200", st1 == 200 and st2 == 200, f"{st1}/{st2}")
    book.check("两个下载件逐字节一致", bytes_a == bytes_b,
               f"shaA={sha256_bytes(bytes_a)[:16]} shaB={sha256_bytes(bytes_b)[:16]}")
    book.check("响应头结果标识与文件一致",
               h1.get("x-result-id") == rid and h2.get("x-result-id") == rid,
               f"{h1.get('x-result-id')} / {h2.get('x-result-id')}")
    etag = h1.get("etag", "").strip('"')
    book.check("ETag 等于产物 SHA-256", etag == sha256_bytes(bytes_a), f"etag={etag[:16]}")

    # 条件请求 304。
    st3, _h3, _b3 = client.request("GET", evidence_path, headers={"If-None-Match": f'"{etag}"'})
    book.check("If-None-Match 命中返回 304", st3 == 304, f"HTTP {st3}")

    file_a = out_dir / "download-A.json"
    file_b = out_dir / "download-B.json"
    file_a.write_bytes(bytes_a)
    file_b.write_bytes(bytes_b)
    doc_a = json.loads(bytes_a.decode("utf-8"))
    doc_b = json.loads(bytes_b.decode("utf-8"))
    ids_a, ids_b = eval_ids(doc_a), eval_ids(doc_b)
    book.check("两个下载件引用的评估编号集合完全相同", ids_a == ids_b,
               f"A={sorted(ids_a)} | B={sorted(ids_b)}")
    expected_ids = {
        "RISK-S11-DOWN", "RISK-S11-RECOMP", "RISK-S11-HIGH",
        "RISK-S11-UNKNOWN", "RISK-S11-MISS",
    }
    book.check("引用评估编号覆盖高/未知/缺原文/降级/重算五项", ids_a == expected_ids, sorted(ids_a))

    # 5. 逐条核对采用标识与原因（打印核对表）。
    print("\n=== 逐条核对采用标识与原因 ===")
    table_rows = []
    for entry in doc_a["证据条目"]:
        loc = entry["原文位置"]
        row = {
            "采用标识": entry["采用标识"],
            "类别": entry["记录类别"],
            "评估编号": entry["评估编号"],
            "评估版本": f"{entry['评估版本']}({entry['评估版本标识']})",
            "等级": entry["风险等级"],
            "置信": entry["置信程度"],
            "意见": (entry["确认意见"] or "—")[:42] + ("…" if entry["确认意见"] and len(entry["确认意见"]) > 42 else ""),
            "原文位置": f"{loc['文档编号']} {loc['条款编号']} {loc['页码']} 段{loc['段落序号']}"
                       + ("" if loc["原文可核对"] else "（缺页不可核对）"),
            "依据": entry["依据标识"],
            "原因": entry["采用原因"][:60] + "…",
        }
        table_rows.append(row)
        print(json.dumps(row, ensure_ascii=False, indent=2))
        book.check(
            f"条目 {entry['采用标识']} 要素齐全",
            bool(entry["采用标识"] and entry["采用原因"] and entry["评估版本标识"]
                 and loc["文档编号"] and entry["依据标识"]),
        )
    # 三类必核条目逐条断言。
    by_adoption = {e["采用标识"]: e for e in doc_a["证据条目"]}
    high = by_adoption["ADOPT-S11-HIGH"]
    unknown = by_adoption["ADOPT-S11-UNKNOWN"]
    miss = by_adoption["ADOPT-S11-MISS"]
    down = by_adoption["ADOPT-S11-DOWN"]
    book.check("高风险条采用标识/原因/版本齐备且等级=高风险",
               high["风险等级"] == "高风险" and high["采用原因"] and high["评估版本标识"] == "EVV-S11-HIGH-1")
    book.check("未知条单独记录且等级=未知",
               unknown["风险等级"] == "未知" and unknown in doc_a["未知风险记录"]
               and unknown["原文位置"]["原文可核对"] is True)
    book.check("缺原文条单独记录且位置标记不可核对",
               miss["记录类别"] == "缺原文" and miss in doc_a["缺失原文记录"]
               and miss["原文位置"]["原文可核对"] is False)
    book.check("复核降级条文件等级=中风险（非高风险）", down["风险等级"] == "中风险")

    # 6. 服务端复核：等级/置信/意见同一份有效依据。
    print("\n=== 调用 /verify 完成同依据复核 ===")
    report = client.json("POST", f"/api/issuance/{iid}/verify", {})
    (out_dir / "verify-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    book.check("verify 总体通过", report["ok"] is True, report.get("核对结论", ""))
    book.check("哈希校验通过",
               all(report["hash_checks"].values()), str(report["hash_checks"]))
    unity = report["复核依据同一性"]
    book.check("降级条等级/置信/意见同源 BASIS-S11-DOWN-R2",
               unity["依据标识"] == "BASIS-S11-DOWN-R2" and unity["等级/置信/意见同源"] is True,
               str(unity))
    for item in report["条目核对"]:
        book.check(f"核对条目 {item['采用标识']} 一致", item["consistent"], ";".join(item["问题"]))

    # 7. 审核报告导出别名领取同一证据。
    print("\n=== 审核报告导出别名 /api/report/issuance-evidence ===")
    st_r, h_r, bytes_r = client.request(
        "GET", f"/api/report/issuance-evidence?issuance_id={iid}"
    )
    book.check("报告别名按 issuance_id 领取 200", st_r == 200, f"HTTP {st_r}")
    book.check("报告别名产物与签发证据逐字节一致", bytes_r == bytes_a,
               sha256_bytes(bytes_r)[:16])
    st_r2, _h_r2, bytes_r2 = client.request("GET", "/api/report/issuance-evidence")
    book.check("报告别名无参领取最近封存签发", st_r2 == 200 and json.loads(bytes_r2)["结果标识"] == rid,
               f"status={st_r2}")

    # 8. 风险评估后来重跑分类：旧文件定位当时结论 + 新旧关系。
    print("\n=== 风险评估重跑分类（RISK-S11-HIGH）===")
    before_chain = client.json(
        "GET", "/api/issuance/risk-evaluations/RISK-S11-HIGH/versions"
    )["versions"]
    before_ids = [v["version_id"] for v in before_chain]
    rerun = client.json("POST", "/api/issuance/risk-evaluations/RISK-S11-HIGH/rerun", {})
    chain = rerun["版本链"]
    new_version = chain[-1]
    print("版本链：")
    for v in chain:
        print(f"  {v['version_id']} {v['grade']} conf={v['confidence']} "
              f"parent={v['上一版本标识']} next={v['下一版本标识']}")
    book.check(
        "重跑仅追加一个新版本且历史版本不被覆盖",
        len(chain) == len(before_ids) + 1
        and [v["version_id"] for v in chain[: len(before_ids)]] == before_ids,
        f"before={before_ids} new={new_version['version_id']}",
    )
    book.check("新版本挂接在原最新版本之后", new_version["上一版本标识"] == before_ids[-1])
    book.check("新版当前结论为中风险",
               rerun["当前结论"]["等级"] == "中风险"
               and rerun["当前结论"]["版本标识"] == new_version["version_id"])
    v1 = next(v for v in chain if v["version_id"] == "EVV-S11-HIGH-1")
    v2 = next(v for v in chain if v["version_id"] == "EVV-S11-HIGH-2")
    book.check("旧版 v1 仍可定位且为高风险 0.94",
               v1["grade"] == "高风险" and v1["confidence"] == 0.94)
    book.check("新旧谱系双向链接（v1 高风险 → v2 中风险）",
               v1["下一版本标识"] == "EVV-S11-HIGH-2"
               and v2["上一版本标识"] == "EVV-S11-HIGH-1")

    # 从已保存的旧下载件（磁盘上的“旧文件”）出发定位当时结论。
    old_high = next(e for e in doc_a["证据条目"] if e["采用标识"] == "ADOPT-S11-HIGH")
    book.check("旧下载件仍冻结 EVV-S11-HIGH-1 高风险结论",
               old_high["评估版本标识"] == "EVV-S11-HIGH-1" and old_high["风险等级"] == "高风险")
    versions_resp = client.json("GET", "/api/issuance/risk-evaluations/RISK-S11-HIGH/versions")
    old_v1 = next(v for v in versions_resp["versions"] if v["version_id"] == "EVV-S11-HIGH-1")
    book.check("凭旧文件版本标识回到风险评估取到当时结论",
               old_v1["grade"] == "高风险" and old_v1["下一版本标识"] == "EVV-S11-HIGH-2")
    # 重跑后再次领取旧证据，字节不变。
    _st, _h, bytes_after_rerun = client.request("GET", evidence_path)
    book.check("重跑后旧签发证据文件保持不变", bytes_after_rerun == bytes_a)

    # 9. 迟到补件的新增判断：独立来源，旧范围不变。
    print("\n=== 迟到原文补件重算完成（新增判断、独立来源）===")
    late = client.json(
        "POST",
        "/api/issuance/contracts/HT-2026-S11-001/late-judgments",
        {"eval_no": "RISK-S11-RECOMP"},
    )
    if late.get("created"):
        judgment = late["judgment"]
        late_source = late.get("source") or {}
        print(json.dumps({"judgment": judgment, "source": late_source}, ensure_ascii=False, indent=2))
        book.check("迟到判断生成新版本 EVV-S11-RECOMP-2",
                   judgment["version_id"] == "EVV-S11-RECOMP-2" and judgment["grade"] == "高风险")
        book.check("迟到判断使用独立补件来源 SRC-DOC-SUPP-S11-01",
                   judgment["source_id"] == "SRC-DOC-SUPP-S11-01"
                   and late_source.get("source_id") == "SRC-DOC-SUPP-S11-01")
    else:
        # 脚本重复运行时该判断已由前次运行登记，接口幂等返回既有版本链。
        judgment = late["trace"]["版本链"][-1]
        print("迟到判断已存在（幂等）：", judgment["version_id"], judgment["grade"])
        book.check("迟到判断版本 EVV-S11-RECOMP-2 仍为高风险",
                   judgment["version_id"] == "EVV-S11-RECOMP-2" and judgment["grade"] == "高风险")
        book.check("迟到判断使用独立补件来源 SRC-DOC-SUPP-S11-01",
                   judgment["source_id"] == "SRC-DOC-SUPP-S11-01")
    _st, _h, bytes_after_late = client.request("GET", evidence_path)
    doc_after_late = json.loads(bytes_after_late.decode("utf-8"))
    book.check("新增判断后旧签发文件字节与评估引用集合不变",
               bytes_after_late == bytes_a and eval_ids(doc_after_late) == ids_a)
    recomp_trace = client.json("GET", "/api/issuance/risk-evaluations/RISK-S11-RECOMP")
    book.check("迟到判断可经风险评估版本链单独取回",
               recomp_trace["当前结论"]["版本标识"] == "EVV-S11-RECOMP-2"
               and recomp_trace["当前结论"]["依据标识"] == "BASIS-S11-RECOMP-V2-SUPP")

    # 10. 结果标识反查（审计人拿文件上的结果标识领取）。
    _st, _h, bytes_by_result = client.request("GET", f"/api/issuance/results/{rid}/evidence")
    book.check("凭文件上的结果标识可领取同一证据", bytes_by_result == bytes_a)

    # 汇总报告。
    passed = len(book.checks) - len(book.failed)
    summary = {
        "base_url": args.base_url,
        "issuance_id": iid,
        "result_id": rid,
        "downloads": {"A": str(file_a), "B": str(file_b), "sha256": sha256_bytes(bytes_a)},
        "total": len(book.checks),
        "passed": passed,
        "failed": len(book.failed),
        "checks": book.checks,
        "item_table": table_rows,
    }
    (out_dir / "checks.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    md = ["# 签发证据端到端核对报告", "",
          f"- 后端：`{args.base_url}`",
          f"- 签发标识：`{iid}`",
          f"- 结果标识：`{rid}`",
          f"- 证据文件 SHA-256：`{sha256_bytes(bytes_a)}`",
          f"- 核对结果：**{passed}/{len(book.checks)} 通过**", ""]
    md += ["## 逐条采用标识与原因", "",
           "| 采用标识 | 类别 | 评估编号/版本 | 等级 | 置信 | 原文位置 | 依据标识 |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in table_rows:
        md.append(
            f"| {r['采用标识']} | {r['类别']} | {r['评估编号']} {r['评估版本']} | "
            f"{r['等级']} | {r['置信']} | {r['原文位置']} | {r['依据']} |"
        )
    md += ["", "## 检查明细", ""]
    for c in book.checks:
        md.append(f"- {'✅' if c['ok'] else '❌'} **{c['name']}**" + (f"：{c['detail']}" if c["detail"] else ""))
    md += ["", "## 两个下载件对照", "",
           f"- `download-A.json` 与 `download-B.json` 逐字节一致：`{sha256_bytes(bytes_a)}`",
           f"- 引用评估编号：{', '.join(sorted(ids_a))}",
           "- 中断片段留存：`download-interrupted-partial.bin`",
           "", "## 版本谱系", ""]
    for v in chain:
        md.append(f"- `{v['version_id']}` {v['eval_no']} {v['version']} {v['grade']} "
                  f"conf={v['confidence']} → 下一版 `{v['下一版本标识']}`")
    (out_dir / "签发证据核对报告.md").write_text("\n".join(md), encoding="utf-8")

    print(f"\n=== 核对完成：{passed}/{len(book.checks)} 通过 ===")
    print(f"报告已写入：{out_dir / '签发证据核对报告.md'}")
    if book.failed:
        print("失败项：", json.dumps(book.failed, ensure_ascii=False, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
