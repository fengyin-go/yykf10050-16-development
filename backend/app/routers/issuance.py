"""签发证据接口：创建/续包/领取证据文件、逐条核对、评估版本追溯与重跑。

路由同时挂载在 ``/api/issuance/*``（签发领域）与 ``/api/report/issuance*``
（审核报告模块的导出入口别名）。本路由在 ``app.routers`` 中先于通用资源路由
注册，因此 ``/api/report/issuance-evidence`` 不会被 ``/api/{module}/{entry_id}``
抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.issuance.service import IssuanceError, issuance_service

router = APIRouter(prefix="/api", tags=["签发证据"])


class CreateIssuancePayload(BaseModel):
    contract_no: str | None = None
    # 测试/演练用：打包多少条后模拟中断（检查点逐条落库，可 /pack 续包）。
    simulate_interrupt_after: int | None = Field(default=None, ge=1, le=20)
    idempotency_key: str | None = None


class PackPayload(BaseModel):
    simulate_interrupt_after: int | None = Field(default=None, ge=1, le=20)


class RerunPayload(BaseModel):
    grade: str | None = None
    confidence: float | None = None
    model_version: str | None = None
    change_note: str | None = None
    reason: str | None = None


class LateJudgmentPayload(BaseModel):
    eval_no: str | None = None
    grade: str | None = None
    confidence: float | None = None


def _raise_service_error(exc: IssuanceError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _evidence_response(
    issuance_id: str | None = None,
    result_id: str | None = None,
    if_none_match: str | None = None,
) -> Response:
    try:
        content, filename, etag, row = issuance_service.get_evidence_artifact(
            issuance_id=issuance_id, result_id=result_id
        )
    except IssuanceError as exc:
        _raise_service_error(exc)
    assert etag
    etag_value = f'"{etag}"'
    if if_none_match and if_none_match.strip() == etag_value:
        return Response(status_code=304, headers={"ETag": etag_value})
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "ETag": etag_value,
            "Cache-Control": "private, max-age=0, must-revalidate",
            "X-Issuance-Id": row["issuance_id"],
            "X-Result-Id": row["result_id"],
            "X-Artifact-Sha256": etag,
        },
    )


# ---------------------------------------------------------------- scenario
@router.get("/issuance/scenario")
def scenario_overview() -> dict[str, Any]:
    return issuance_service.scenario_overview()


@router.get("/issuance")
def list_issuances(contract_no: str | None = Query(default=None)) -> dict[str, Any]:
    items = issuance_service.list_issuances(contract_no)
    return {"items": items, "total": len(items)}


@router.post("/issuance")
def create_issuance(payload: CreateIssuancePayload) -> dict[str, Any]:
    try:
        return issuance_service.create_issuance(
            contract_no=payload.contract_no,
            simulate_interrupt_after=payload.simulate_interrupt_after,
            idempotency_key=payload.idempotency_key,
        )
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.get("/issuance/risk-evaluations/{eval_no}")
def risk_trace(eval_no: str) -> dict[str, Any]:
    try:
        return issuance_service.risk_trace(eval_no)
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.get("/issuance/risk-evaluations/{eval_no}/versions")
def risk_versions(eval_no: str) -> dict[str, Any]:
    try:
        trace = issuance_service.risk_trace(eval_no)
    except IssuanceError as exc:
        _raise_service_error(ex)
    return {"评估编号": eval_no, "versions": trace["版本链"], "当前结论": trace["当前结论"]}


@router.post("/issuance/risk-evaluations/{eval_no}/rerun")
def rerun_risk_classification(eval_no: str, payload: RerunPayload | None = None) -> dict[str, Any]:
    try:
        return issuance_service.rerun_classification(eval_no, payload.model_dump() if payload else None)
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.post("/issuance/contracts/{contract_no}/late-judgments")
def add_late_judgment(contract_no: str, payload: LateJudgmentPayload | None = None) -> dict[str, Any]:
    try:
        return issuance_service.add_late_judgment(
            contract_no, payload.model_dump() if payload else None
        )
    except IssuanceError as exc:
        _raise_service_error(ex)


# ------------------------------------------------------------- result lookup
@router.get("/issuance/results/{result_id}/evidence")
def download_by_result(result_id: str, if_none_match: str | None = Header(default=None)) -> Response:
    return _evidence_response(result_id=result_id, if_none_match=if_none_match)


@router.get("/issuance/{issuance_id}")
def get_issuance(issuance_id: str) -> dict[str, Any]:
    try:
        return issuance_service.get_issuance(issuance_id)
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.post("/issuance/{issuance_id}/pack")
def pack_issuance(issuance_id: str, payload: PackPayload | None = None) -> dict[str, Any]:
    try:
        return issuance_service.resume_pack(
            issuance_id, simulate_interrupt_after=payload.simulate_interrupt_after if payload else None
        )
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.post("/issuance/{issuance_id}/verify")
def verify_issuance(issuance_id: str) -> dict[str, Any]:
    try:
        return issuance_service.verify_issuance(issuance_id)
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.get("/issuance/{issuance_id}/evidence")
def download_evidence(issuance_id: str, if_none_match: str | None = Header(default=None)) -> Response:
    return _evidence_response(issuance_id=issuance_id, if_none_match=if_none_match)


# ------------------------------------------- 审核报告模块的导出入口别名
@router.post("/report/issuance")
def report_create_issuance(payload: CreateIssuancePayload) -> dict[str, Any]:
    """审核报告页“签发证据”按钮对应的创建入口（与 /api/issuance 等价）。"""
    try:
        return issuance_service.create_issuance(
            contract_no=payload.contract_no,
            simulate_interrupt_after=payload.simulate_interrupt_after,
            idempotency_key=payload.idempotency_key,
        )
    except IssuanceError as exc:
        _raise_service_error(ex)


@router.get("/report/issuance-evidence")
def report_issuance_evidence(
    contract_no: str | None = Query(default=None),
    issuance_id: str | None = Query(default=None),
    result_id: str | None = Query(default=None),
    if_none_match: str | None = Header(default=None),
) -> Response:
    """审核报告的签发证据导出：

    * 带 ``issuance_id`` / ``result_id`` 时领取指定签发（下载中断重试同一标识）；
    * 否则领取该合同最近一次封存签发；若尚不存在则当场完成一轮签发并返回文件。
    """
    if issuance_id or result_id:
        return _evidence_response(
            issuance_id=issuance_id, result_id=result_id, if_none_match=if_none_match
        )
    try:
        view = issuance_service.ensure_evidence_for_report(contract_no)
    except IssuanceError as exc:
        _raise_service_error(ex)
    return _evidence_response(issuance_id=view["issuance_id"], if_none_match=if_none_match)
