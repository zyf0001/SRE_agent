import hmac

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings

_bearer = HTTPBearer(auto_error=False)


def _tokens(role: str) -> dict[str, str]:
    # 客户端（告警系统、CI/CD、评测运行器）负责发起工作；审批人负责授权动作。
    return {"client": settings.api_tokens, "approver": settings.approver_tokens}[role]


def _identify(credentials: HTTPAuthorizationCredentials | None, tokens: dict[str, str]) -> str | None:
    if not credentials:
        return None
    presented = credentials.credentials.encode()
    for identity, token in tokens.items():
        if hmac.compare_digest(presented, token.encode()):
            return identity
    return None


def require(*roles: str):
    """依赖项，从对 `roles` 之一有效的 bearer token 中解析调用方身份。

    身份只来自 token，绝不会取自请求体。
    """
    def dependency(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
        configured = [_tokens(role) for role in roles if _tokens(role)]
        if not configured:
            # fail-closed：未配置 token 的部署不得向任何人提供这些路由。
            raise HTTPException(503, f"disabled: no {' or '.join(roles)} tokens configured")
        for tokens in configured:
            if identity := _identify(credentials, tokens):
                return identity
        raise HTTPException(401, "valid bearer token required", headers={"WWW-Authenticate": "Bearer"})

    return dependency


authenticated_client = require("client")
authenticated_reader = require("client", "approver")
authenticated_approver = require("approver")
