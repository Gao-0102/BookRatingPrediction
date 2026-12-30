"""P4-Admin-1 管理员端 API 基础框架（仅权限基础设施，无统计实现）。

本阶段边界（任务书 §1/§10）：
- 只建立统一权限依赖 require_admin 的挂载点与基础端点；
- 不实现任何统计 SQL、不接入评估文件、不返回业务统计数据；
- 全部端点只读，绝不修改业务数据。

权限模型（与设计文档一致）：
- 管理员判定完全走 auth_api.require_admin：每次请求实时查库读 role，
  降级即失效；未登录 401，已登录非管理员 403。
- admin 角色与 INTERNAL_API_TOKEN（BX 内部身份信任域）互不授予：
  本路由不使用、不接受 X-Internal-Token。
"""
from fastapi import APIRouter, Depends

from .auth_api import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"],
                   dependencies=[Depends(require_admin)])


@router.get("/bootstrap")
def bootstrap(admin: dict = Depends(require_admin)):
    """基础框架占位端点：验证权限链路可用。

    后续阶段（P4-Admin-2+）将按已审查通过的 admin_api_design.md 逐步
    增加只读统计端点；本阶段不提供任何统计数据。
    """
    return {
        "module": "admin",
        "stage": "P4-Admin-1",
        "statistics_implemented": False,
        "admin_username": admin["username"],
    }
