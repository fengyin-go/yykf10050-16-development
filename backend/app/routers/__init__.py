"""业务路由汇总：签发证据专用路由优先，通用资源路由按模块 key 分派。"""
from __future__ import annotations

from app.routers import issuance, resource

# 顺序即匹配顺序：issuance 提供 /api/issuance/* 与 /api/report/issuance*
# 等更具体的路径，必须先于含 /api/{module}/{entry_id} 的通用资源路由注册。
ROUTERS = [issuance, resource]
