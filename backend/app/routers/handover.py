"""交接接班路由：覆盖核对、签认、更正、接班、现场签收、清单暂扣与重发。

固定路径必须在 resource.py 的 /api/{module} 动态路由之前注册，
否则会被动态模块名抢先匹配。
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from app.routers.filters import accepted_filters
from app.services.handover import handover_service
from app.services import service_for

router = APIRouter(prefix="/api", tags=["交接接班"])


@router.get("/route-coverage")
def route_coverage(request: Request):
    """核对哪些航次实际经过各条路线的航段（按当前船舶轨迹/路线数据）。"""
    vessel_service = service_for("vessel")
    # “路线”是本接口的定位参数，其余参数走船舶轨迹自己的筛选字段核定。
    filters = accepted_filters(request, [*vessel_service.LIST_FIELDS, "路线"])
    route_refs = request.query_params.getlist("路线")
    filters.pop("路线", None)
    return {
        "items": handover_service.current_coverage(
            route_refs=route_refs or None, vessel_filters=filters
        )
    }


@router.post("/handovers")
def create_handover(payload: dict):
    """签认一份交接，留存当时实际引用的航次、航段快照。"""
    return handover_service.create_handover(payload)


@router.get("/handovers")
def list_handovers():
    return {"items": handover_service.list_handovers()}


@router.get("/handovers/{handover_no}")
def get_handover(handover_no: str):
    return handover_service.get_handover(handover_no)


@router.post("/records/correct")
def correct_record(payload: dict):
    """更正船舶轨迹的通行航段或路线航段，并让受影响的旧交接快照过期。"""
    return handover_service.correct_record(payload)


@router.get("/route-status")
def route_status():
    """各路线现在能否接班、是否待重新核对、当前有效办理人。"""
    return {"items": handover_service.route_statuses()}


@router.get("/routes/pending-review")
def pending_review():
    return {"items": handover_service.pending_review()}


@router.post("/route-takeover")
def route_takeover(payload: dict):
    """值班员从巡检路线实际提交接班，逐路线给出领取结果。"""
    return handover_service.takeover(payload)


@router.post("/field-receipts")
def field_sign(payload: dict):
    """码头现场接班台按签收编号独立留档，签收即视为值守开始。"""
    return handover_service.field_sign(payload)


@router.get("/field-receipts")
def list_receipts():
    return {"items": handover_service.list_receipts()}


@router.get("/field-receipts/{receipt_no}")
def get_receipt(receipt_no: str):
    """另一窗口按签收编号查现场签收留档。"""
    return handover_service.get_receipt(receipt_no)


@router.post("/field-receipts/backfill")
def backfill_receipt(payload: dict):
    """路线工作台补登已实际接班的路线，只认现场签收的人和当时覆盖。"""
    return handover_service.backfill_from_receipt(payload)


@router.post("/checklist/hold")
def hold_checklist(payload: dict):
    module = str(payload.get("模块") or payload.get("module") or "").strip()
    return handover_service.hold_checklist(module, payload.get("原因"))


@router.post("/checklist/release")
def release_checklist(payload: dict):
    module = str(payload.get("模块") or payload.get("module") or "").strip()
    return handover_service.release_checklist(module)


@router.get("/checklist/holds")
def checklist_holds():
    return {"items": handover_service.checklist_holds()}


@router.get("/checklist/reissue")
def reissue_checklist(module: str, handover_no: str):
    """按交接编号重发旧清单：用签认当时的快照，不把新航次套回昨天。"""
    return handover_service.reissue_checklist(module, handover_no)
