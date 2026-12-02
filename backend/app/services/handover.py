"""交接接班领域服务。

覆盖航次核对、交接签认（留存当时航次快照）、航次/航段更正、接班领取、
码头现场签收独立留档与补登、清单暂扣/放行、按交接编号重发旧清单。

业务模块记录（vessel/route 等）仍走各自资源接口；本服务只维护交接台账，
所有写操作都在单张台账事务内完成，保证同一路线不会被两人领取、补登只有一笔。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException

from app.services.csv_export import render_module_csv
from app.services import service_for
from app.store import (
    HANDOVER_LEDGER,
    HOLD_LEDGER,
    RECEIPT_LEDGER,
    ROUTE_STATE_LEDGER,
    store,
)

VESSEL_MODULE = "vessel"
ROUTE_MODULE = "route"


def _split_segments(value: Any) -> list[str]:
    """航段字段允许用逗号、顿号、分号、斜杠或空白分隔。"""
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    for sep in ("，", "、", ";", "；", "/", "|", ",", " "):
        text = text.replace(sep, "\n")
    return [part.strip() for part in text.split("\n") if part.strip()]


def _route_segments(route_row: dict[str, Any]) -> list[str]:
    return _split_segments(route_row.get("包含航段"))


def _vessel_segments(vessel_row: dict[str, Any]) -> list[str]:
    return _split_segments(vessel_row.get("途经航段"))


class HandoverService:
    # ------------------------------------------------------------------
    # 基础读取
    # ------------------------------------------------------------------
    def _vessel_service(self):
        return service_for(VESSEL_MODULE)

    def _find_route(self, route_ref: Any) -> dict[str, Any] | None:
        rows = store.rows(ROUTE_MODULE)
        if str(route_ref).isdigit():
            matched = next((row for row in rows if row["id"] == int(route_ref)), None)
            if matched:
                return matched
        text = str(route_ref)
        return next(
            (row for row in rows if str(row.get("路线名称")) == text),
            None,
        )

    # ------------------------------------------------------------------
    # 覆盖核对：航次实际经过哪些路线的航段
    # ------------------------------------------------------------------
    def current_coverage(
        self,
        route_refs: list[Any] | None = None,
        vessel_filters: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """按当前 vessel/route 数据计算每条路线的实际航次覆盖。

        vessel_filters 只接受船舶轨迹模块自己的筛选字段，与列表/下载同一套核定。
        """
        vessel_service = self._vessel_service()
        allowed = set(vessel_service.LIST_FIELDS)
        unknown = [key for key in (vessel_filters or {}) if key not in allowed]
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=f"筛选字段「{'、'.join(unknown)}」不在船舶轨迹可接受条件内",
            )
        vessels, _ = vessel_service.list_entries(
            filters={k: str(v) for k, v in (vessel_filters or {}).items()},
            page=1,
            size=1_000_000,
        )
        route_rows = store.rows(ROUTE_MODULE)
        if route_refs:
            wanted = []
            for ref in route_refs:
                route = self._find_route(ref)
                if route is None:
                    raise HTTPException(
                        status_code=404, detail=f"巡检路线 {ref} 不存在"
                    )
                wanted.append(route)
            route_rows = wanted

        coverage: list[dict[str, Any]] = []
        for route in route_rows:
            segments = _route_segments(route)
            matched_voyages: list[dict[str, Any]] = []
            covered_segments: set[str] = set()
            for vessel in vessels:
                passed = [
                    segment
                    for segment in segments
                    if segment in _vessel_segments(vessel)
                ]
                if passed:
                    covered_segments.update(passed)
                    matched_voyages.append(
                        {
                            "航次id": vessel["id"],
                            "船舶名称": vessel.get("船舶名称", ""),
                            "登记编号": vessel.get("登记编号", ""),
                            "轨迹时间": vessel.get("轨迹时间", ""),
                            "途经航段": vessel.get("途经航段", ""),
                            "命中航段": passed,
                        }
                    )
            missing = [segment for segment in segments if segment not in covered_segments]
            coverage.append(
                {
                    "路线id": route["id"],
                    "路线名称": route.get("路线名称", ""),
                    "包含航段": segments,
                    "命中航次": matched_voyages,
                    "命中航次数": len(matched_voyages),
                    "已覆盖航段": sorted(covered_segments),
                    "未覆盖航段": missing,
                    "全部覆盖": not missing and bool(segments),
                    "可接班": bool(matched_voyages) and not missing,
                }
            )
        return coverage

    # ------------------------------------------------------------------
    # 交接签认
    # ------------------------------------------------------------------
    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _next_handover_no(self, rows: list[dict[str, Any]]) -> str:
        day = datetime.now().strftime("%Y%m%d")
        prefix = f"JH-{day}-"
        seq = (
            max(
                (
                    int(row["交接编号"].rsplit("-", 1)[1])
                    for row in rows
                    if str(row.get("交接编号", "")).startswith(prefix)
                    and str(row["交接编号"]).rsplit("-", 1)[1].isdigit()
                ),
                default=0,
            )
            + 1
        )
        return f"{prefix}{seq:03d}"

    def _snapshot_vessel_rows(self, coverage: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
        ids = {item["航次id"] for c in coverage for item in c["命中航次"]}
        return {
            row["id"]: dict(row)
            for row in store.rows(VESSEL_MODULE)
            if row["id"] in ids
        }

    def _snapshot_route_rows(self, coverage: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
        ids = {item["路线id"] for item in coverage}
        return {
            row["id"]: dict(row)
            for row in store.rows(ROUTE_MODULE)
            if row["id"] in ids
        }

    def create_handover(self, payload: dict[str, Any]) -> dict[str, Any]:
        operator = str(payload.get("交班人") or "").strip()
        if not operator:
            raise HTTPException(status_code=400, detail="缺少交班人，无法签认交接")
        route_refs = payload.get("路线") or []
        if isinstance(route_refs, (str, int)):
            route_refs = [route_refs]
        if not route_refs:
            raise HTTPException(status_code=400, detail="缺少交接路线，无法签认交接")
        vessel_filters = payload.get("航次筛选") or {}

        with store.edit_ledger(HANDOVER_LEDGER):
            handover_rows = store.ledger_rows(HANDOVER_LEDGER)
            handover_no = str(payload.get("交接编号") or "").strip() or self._next_handover_no(
                handover_rows
            )
            if any(row["交接编号"] == handover_no for row in handover_rows):
                raise HTTPException(status_code=409, detail=f"交接编号 {handover_no} 已存在")

            coverage = self.current_coverage(
                route_refs=route_refs, vessel_filters=vessel_filters
            )
            vessel_snapshot = self._snapshot_vessel_rows(coverage)
            route_snapshot = self._snapshot_route_rows(coverage)
            record = {
                "交接编号": handover_no,
                "交班人": operator,
                "接班人": payload.get("接班人") or None,
                "签认时间": self._now(),
                "航次筛选": vessel_filters,
                "路线": [
                    {
                        "路线id": item["路线id"],
                        "路线名称": item["路线名称"],
                        "包含航段": item["包含航段"],
                        "命中航次": item["命中航次"],
                        "已覆盖航段": item["已覆盖航段"],
                        "未覆盖航段": item["未覆盖航段"],
                        "全部覆盖": item["全部覆盖"],
                        "可接班": item["可接班"],
                    }
                    for item in coverage
                ],
                "航次快照": vessel_snapshot,
                "路线快照": route_snapshot,
                "快照是否过期": False,
                "状态": "已签认",
            }
            handover_rows.append(record)
        return record

    def list_handovers(self) -> list[dict[str, Any]]:
        return store.ledger_rows(HANDOVER_LEDGER)

    def get_handover(self, handover_no: str) -> dict[str, Any]:
        record = store.find_ledger(HANDOVER_LEDGER, "交接编号", handover_no)
        if record is None:
            raise HTTPException(status_code=404, detail=f"交接编号 {handover_no} 不存在")
        return record

    # ------------------------------------------------------------------
    # 航次/航段更正
    # ------------------------------------------------------------------
    def correct_record(self, payload: dict[str, Any]) -> dict[str, Any]:
        module = str(payload.get("模块") or "").strip()
        if module not in (VESSEL_MODULE, ROUTE_MODULE):
            raise HTTPException(
                status_code=400, detail="只允许更正船舶轨迹(vessel)或巡检路线(route)"
            )
        entry_id = payload.get("id")
        if entry_id is None:
            raise HTTPException(status_code=400, detail="缺少更正记录 id")
        changes = payload.get("changes") or {}
        if not changes:
            raise HTTPException(status_code=400, detail="缺少更正内容 changes")

        service = service_for(module)
        unknown_fields = [key for key in changes if key not in service.LIST_FIELDS]
        if unknown_fields:
            raise HTTPException(
                status_code=400,
                detail=f"字段「{'、'.join(unknown_fields)}」不属于{module}可更正范围",
            )

        affected_route_ids: set[int] = set()
        with store.edit(module):
            row = store.find(module, int(entry_id))
            if row is None:
                raise HTTPException(
                    status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档"
                )
            before = dict(row)
            for key, value in changes.items():
                row[key] = value
            if module == ROUTE_MODULE:
                affected_route_ids.add(row["id"])
            else:
                before_segments = set(_split_segments(before.get("途经航段")))
                after_segments = set(_vessel_segments(row))
                if before_segments != after_segments:
                    for route in store.rows(ROUTE_MODULE):
                        route_segments = set(_route_segments(route))
                        if (before_segments | after_segments) & route_segments:
                            affected_route_ids.add(route["id"])
            corrected = dict(row)

        # 交接快照与当前范围发生冲突：只标记实际受影响路线所在的交接。
        # 仅改名称等不涉及航段的更正不会改变覆盖范围，不让旧快照过期。
        stale_handovers: list[str] = []
        if affected_route_ids:
            with store.edit_ledger(HANDOVER_LEDGER):
                for handover in store.ledger_rows(HANDOVER_LEDGER):
                    covered_ids = {item["路线id"] for item in handover["路线"]}
                    if covered_ids & affected_route_ids:
                        handover["快照是否过期"] = True
                        stale_handovers.append(handover["交接编号"])

        with store.edit_ledger(ROUTE_STATE_LEDGER):
            states = store.ledger_rows(ROUTE_STATE_LEDGER)
            for route_id in affected_route_ids:
                state = next((s for s in states if s["路线id"] == route_id), None)
                if state is None:
                    route = self._find_route(route_id)
                    state = {
                        "路线id": route_id,
                        "路线名称": route.get("路线名称", "") if route else str(route_id),
                        "待重新核对": False,
                        "办理人": None,
                        "办理依据": None,
                        "现场签收编号": None,
                    }
                    states.append(state)
                state["待重新核对"] = True

        return {
            "已更正": corrected,
            "受影响路线": sorted(affected_route_ids),
            "过期交接编号": stale_handovers,
        }

    # ------------------------------------------------------------------
    # 路线状态与待核对清单
    # ------------------------------------------------------------------
    def route_statuses(self) -> list[dict[str, Any]]:
        states = {s["路线id"]: dict(s) for s in store.ledger_rows(ROUTE_STATE_LEDGER)}
        result = []
        for route in store.rows(ROUTE_MODULE):
            state = states.get(
                route["id"],
                {
                    "路线id": route["id"],
                    "路线名称": route.get("路线名称", ""),
                    "待重新核对": False,
                    "办理人": None,
                    "办理依据": None,
                    "现场签收编号": None,
                },
            )
            coverage = self.current_coverage(route_refs=[route["id"]])[0]
            state["当前命中航次数"] = coverage["命中航次数"]
            state["可接班"] = coverage["可接班"]
            state["未覆盖航段"] = coverage["未覆盖航段"]
            result.append(state)
        return result

    def pending_review(self) -> list[dict[str, Any]]:
        return [
            state
            for state in self.route_statuses()
            if state["待重新核对"] and not state["办理人"]
        ]

    def _get_state(self, states: list[dict[str, Any]], route_id: int) -> dict[str, Any]:
        state = next((s for s in states if s["路线id"] == route_id), None)
        if state is None:
            route = self._find_route(route_id)
            state = {
                "路线id": route_id,
                "路线名称": route.get("路线名称", "") if route else str(route_id),
                "待重新核对": False,
                "办理人": None,
                "办理依据": None,
                "现场签收编号": None,
            }
            states.append(state)
        return state

    # ------------------------------------------------------------------
    # 接班领取
    # ------------------------------------------------------------------
    def takeover(self, payload: dict[str, Any]) -> dict[str, Any]:
        operator = str(payload.get("接班人") or "").strip()
        if not operator:
            raise HTTPException(status_code=400, detail="缺少接班人，无法提交接班")
        route_refs = payload.get("路线") or []
        if isinstance(route_refs, (str, int)):
            route_refs = [route_refs]
        if not route_refs:
            raise HTTPException(status_code=400, detail="缺少接班路线")

        results: list[dict[str, Any]] = []
        # 签收台账这里只读，先在事务外取快照，避免与路线状态台账同时持有写锁。
        active_receipts = {
            r["路线id"]: dict(r)
            for r in store.ledger_rows(RECEIPT_LEDGER)
            if r["状态"] == "已签收"
        }
        with store.edit_ledger(ROUTE_STATE_LEDGER):
            states = store.ledger_rows(ROUTE_STATE_LEDGER)
            for ref in route_refs:
                route = self._find_route(ref)
                if route is None:
                    results.append(
                        {"路线": ref, "ok": False, "message": "巡检路线不存在"}
                    )
                    continue
                route_id = route["id"]
                state = self._get_state(states, route_id)
                coverage = self.current_coverage(route_refs=[route_id])[0]

                # 现场已经签收并开始值守：只能按现场签收补登，不能再交给另一人。
                receipt = active_receipts.get(route_id)
                if receipt is not None:
                    if state["办理人"] == receipt["签收人"]:
                        results.append(
                            {
                                "路线id": route_id,
                                "路线名称": route.get("路线名称", ""),
                                "ok": True,
                                "message": "现场签收已补登，无需重复领取",
                                "办理人": state["办理人"],
                                "依据": "现场签收",
                                "现场签收编号": receipt["签收编号"],
                            }
                        )
                    else:
                        results.append(
                            {
                                "路线id": route_id,
                                "路线名称": route.get("路线名称", ""),
                                "ok": False,
                                "message": (
                                    f"该路线已由现场台 {receipt['签收人']} 签收并开始值守，"
                                    "不能再交给另一人"
                                ),
                                "现场签收编号": receipt["签收编号"],
                            }
                        )
                    continue

                # 同一路线不能被两人领取。
                if state["办理人"] and state["办理人"] != operator:
                    results.append(
                        {
                            "路线id": route_id,
                            "路线名称": route.get("路线名称", ""),
                            "ok": False,
                            "message": f"该路线已由 {state['办理人']} 领取，不能重复领取",
                            "办理人": state["办理人"],
                        }
                    )
                    continue

                # 没人可用过期清单接走没有覆盖的区段：当前必须仍有命中航次且航段全覆盖。
                # 待重新核对标记由航次/航段更正产生，接班被拒不擅自扩大其范围。
                if not coverage["可接班"]:
                    results.append(
                        {
                            "路线id": route_id,
                            "路线名称": route.get("路线名称", ""),
                            "ok": False,
                            "message": "当前无符合筛选条件的航次或存在未覆盖航段，需重新核对后再接班",
                            "待重新核对": state["待重新核对"],
                            "命中航次数": coverage["命中航次数"],
                            "未覆盖航段": coverage["未覆盖航段"],
                        }
                    )
                    continue

                if state["办理人"] == operator:
                    results.append(
                        {
                            "路线id": route_id,
                            "路线名称": route.get("路线名称", ""),
                            "ok": True,
                            "message": "该路线已由本人领取，无需重复办理",
                            "办理人": operator,
                        }
                    )
                    continue

                state["办理人"] = operator
                state["办理依据"] = "路线工作台接班"
                state["待重新核对"] = False
                results.append(
                    {
                        "路线id": route_id,
                        "路线名称": route.get("路线名称", ""),
                        "ok": True,
                        "message": "接班已领取",
                        "办理人": operator,
                        "命中航次数": coverage["命中航次数"],
                        "命中航次": coverage["命中航次"],
                        "待重新核对": False,
                    }
                )

        return {"ok": all(item["ok"] for item in results), "办理结果": results}

    # ------------------------------------------------------------------
    # 码头现场签收（独立留档）与补登
    # ------------------------------------------------------------------
    def _next_receipt_no(self, rows: list[dict[str, Any]]) -> str:
        prefix = "QS-"
        seq = (
            max(
                (
                    int(str(row["签收编号"])[len(prefix):])
                    for row in rows
                    if str(row.get("签收编号", "")).startswith(prefix)
                    and str(row["签收编号"])[len(prefix):].isdigit()
                ),
                default=0,
            )
            + 1
        )
        return f"{prefix}{seq:04d}"

    def field_sign(self, payload: dict[str, Any]) -> dict[str, Any]:
        signer = str(payload.get("签收人") or "").strip()
        if not signer:
            raise HTTPException(status_code=400, detail="缺少签收人，无法现场签收")
        route_ref = payload.get("路线")
        if route_ref is None:
            raise HTTPException(status_code=400, detail="缺少签收路线")
        route = self._find_route(route_ref)
        if route is None:
            raise HTTPException(status_code=404, detail=f"巡检路线 {route_ref} 不存在")
        route_id = route["id"]

        # 同一路线不能被两人领取：路线工作台已有人领取时，现场台不能再签收给别人。
        existing_state = store.find_ledger(ROUTE_STATE_LEDGER, "路线id", route_id)
        if existing_state and existing_state.get("办理人") and existing_state["办理人"] != signer:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"该路线已由路线工作台 {existing_state['办理人']} 领取，"
                    "现场台不能再签收给另一人"
                ),
            )

        with store.edit_ledger(RECEIPT_LEDGER):
            receipts = store.ledger_rows(RECEIPT_LEDGER)
            active = next(
                (r for r in receipts if r["路线id"] == route_id and r["状态"] == "已签收"),
                None,
            )
            if active is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"该路线已有现场签收 {active['签收编号']}，不能重复签收",
                )
            receipt_no = str(payload.get("签收编号") or "").strip() or self._next_receipt_no(
                receipts
            )
            if any(r["签收编号"] == receipt_no for r in receipts):
                raise HTTPException(status_code=409, detail=f"签收编号 {receipt_no} 已存在")

            coverage = self.current_coverage(route_refs=[route_id])[0]
            record = {
                "签收编号": receipt_no,
                "路线id": route_id,
                "路线名称": route.get("路线名称", ""),
                "签收人": signer,
                "签收时间": self._now(),
                "状态": "已签收",
                "值守已开始": True,
                "签收时覆盖": coverage["命中航次"],
                "签收时航段": coverage["已覆盖航段"],
            }
            receipts.append(record)
        return record

    def list_receipts(self) -> list[dict[str, Any]]:
        return store.ledger_rows(RECEIPT_LEDGER)

    def get_receipt(self, receipt_no: str) -> dict[str, Any]:
        record = store.find_ledger(RECEIPT_LEDGER, "签收编号", receipt_no)
        if record is None:
            raise HTTPException(status_code=404, detail=f"签收编号 {receipt_no} 不存在")
        return record

    def backfill_from_receipt(self, payload: dict[str, Any]) -> dict[str, Any]:
        """路线工作台补登：认现场签收的人和当时覆盖，不认更正后的航次。"""
        receipt_no = str(payload.get("签收编号") or "").strip()
        if not receipt_no:
            raise HTTPException(status_code=400, detail="缺少签收编号，无法补登")

        receipt = self.get_receipt(receipt_no)
        route_id = receipt["路线id"]
        with store.edit_ledger(ROUTE_STATE_LEDGER):
            states = store.ledger_rows(ROUTE_STATE_LEDGER)
            state = self._get_state(states, route_id)

            if state["办理人"] and state["办理人"] != receipt["签收人"]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"该路线已由 {state['办理人']} 领取，"
                        f"不能改挂到现场签收人 {receipt['签收人']}"
                    ),
                )

            already = state["办理人"] == receipt["签收人"] and state["现场签收编号"] == receipt_no
            state["办理人"] = receipt["签收人"]
            state["办理依据"] = "现场签收补登"
            state["现场签收编号"] = receipt_no
            # 补登认的是签收当时的覆盖；航次更正不重写旧依据，只挂重新核对标记。
            state["待重新核对"] = False
            return {
                "ok": True,
                "补登": not already,
                "message": "现场签收已补登" if not already else "补登结果仍只有一笔",
                "路线id": route_id,
                "路线名称": receipt["路线名称"],
                "办理人": receipt["签收人"],
                "现场签收编号": receipt_no,
                "签收时覆盖": receipt["签收时覆盖"],
                "签收时航段": receipt["签收时航段"],
            }

    # ------------------------------------------------------------------
    # 清单暂扣 / 放行
    # ------------------------------------------------------------------
    def hold_checklist(self, module: str, reason: str | None = None) -> dict[str, Any]:
        if service_for(module) is None:
            raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
        with store.edit_ledger(HOLD_LEDGER):
            holds = store.ledger_rows(HOLD_LEDGER)
            existing = next((row for row in holds if row["模块"] == module), None)
            if existing:
                existing["暂扣时间"] = self._now()
                existing["原因"] = reason or existing.get("原因")
                return existing
            record = {
                "模块": module,
                "暂扣": True,
                "暂扣时间": self._now(),
                "原因": reason or "清单按旧范围暂扣，等待范围核对",
            }
            holds.append(record)
            return record

    def release_checklist(self, module: str) -> dict[str, Any]:
        with store.edit_ledger(HOLD_LEDGER):
            holds = store.ledger_rows(HOLD_LEDGER)
            existing = next((row for row in holds if row["模块"] == module), None)
            if existing is None:
                return {"模块": module, "暂扣": False, "message": "该模块清单未被暂扣"}
            holds.remove(existing)
            return {"模块": module, "暂扣": False, "放行时间": self._now()}

    def checklist_holds(self) -> list[dict[str, Any]]:
        return store.ledger_rows(HOLD_LEDGER)

    def is_checklist_held(self, module: str) -> bool:
        return any(row["模块"] == module for row in store.ledger_rows(HOLD_LEDGER))

    # ------------------------------------------------------------------
    # 按交接编号重发旧清单（用签认当时的快照，不把新航次套回昨天）
    # ------------------------------------------------------------------
    def reissue_checklist(self, module: str, handover_no: str) -> dict[str, Any]:
        if module not in (VESSEL_MODULE, ROUTE_MODULE):
            raise HTTPException(
                status_code=400, detail="交接清单只支持 vessel（船舶轨迹）或 route（巡检路线）"
            )
        handover = self.get_handover(handover_no)
        service = service_for(module)
        if module == VESSEL_MODULE:
            rows = list(handover["航次快照"].values())
        else:
            # 路线清单同样重发签认当时的快照；旧数据没有路线快照时才退回当前行。
            snapshot = handover.get("路线快照")
            if snapshot:
                rows = list(snapshot.values())
            else:
                route_ids = {item["路线id"] for item in handover["路线"]}
                rows = [
                    dict(row)
                    for row in store.rows(ROUTE_MODULE)
                    if row["id"] in route_ids
                ]
        csv_text = render_module_csv(module, service.LIST_FIELDS, rows)
        return {
            "模块": module,
            "交接编号": handover_no,
            "列名": ["id", *service.LIST_FIELDS, "status"],
            "csv": csv_text,
            "快照是否过期": handover["快照是否过期"],
            "行数": len(rows),
        }


handover_service = HandoverService()
