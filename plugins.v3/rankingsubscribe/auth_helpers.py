"""榜单订阅助手的用户身份与订阅范围辅助函数。"""

from typing import Any, Optional, Tuple


UNRESOLVED_USER_SCOPE = "__rankingsubscribe_unresolved_user__"


def is_admin_user(user: Any) -> bool:
    """只有明确标记为超级管理员的主体才可访问全局订阅范围。"""
    return bool(user is not None and getattr(user, "is_superuser", False))


def subscription_scope(user: Any) -> Tuple[Optional[str], Optional[str]]:
    """返回兼容新版与旧版宿主的 username / owner_identity 查询范围。"""
    if is_admin_user(user):
        return None, None

    username = str(getattr(user, "name", "") or "").strip() if user is not None else ""
    owner_identity = str(
        getattr(user, "notification_identity", "") or ""
    ).strip() if user is not None else ""
    if not username and not owner_identity:
        return UNRESOLVED_USER_SCOPE, UNRESOLVED_USER_SCOPE
    return username or None, owner_identity or None
