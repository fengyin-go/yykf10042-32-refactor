"""列表与下载共用的筛选条件核定。

船舶轨迹、巡检路线等模块的列表查询和清单下载共用同一套记录查询，
两个入口的可接受筛选条件都只能是该模块自己的 LIST_FIELDS。
条件核定统一在此处完成，路由层不再各写一份白名单推导。
"""
from __future__ import annotations

from fastapi import HTTPException, Request

# 通用查询参数：所有模块都保留的分页/关键词/状态参数，不属于业务筛选字段。
RESERVED_PARAMS = frozenset({"keyword", "status", "page", "size"})


def accepted_filters(request: Request, list_fields: list[str]) -> dict[str, str]:
    """从请求中核定可接受的筛选条件。

    - 仅保留模块自身 LIST_FIELDS 中的参数，普通查询不会吃到别的模块字段；
    - 出现任何非本模块字段（含其他模块字段、拼写错误字段）直接拒绝；
    - 空白值忽略，有效值做首尾空白裁剪，与历史行为保持一致。
    """
    allowed = set(list_fields)
    filters: dict[str, str] = {}
    for key, raw in request.query_params.multi_items():
        if key in RESERVED_PARAMS:
            continue
        if key not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"筛选字段「{key}」不在本模块可接受条件内",
            )
        value = raw.strip()
        if value and key not in filters:
            filters[key] = value
    return filters
