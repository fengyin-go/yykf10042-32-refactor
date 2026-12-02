"""业务路由汇总：交接固定路由先注册，模块动态路由随后，避免路径抢占。"""
from __future__ import annotations

from app.routers import handover, resource

ROUTERS = [handover, resource]
