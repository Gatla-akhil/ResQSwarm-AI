from typing import Any, Dict, Iterable, Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from sqlalchemy.orm import Session, joinedload
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.models import AuditLog, Role, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

ROLES = {
    "SUPER_ADMIN": [
        "*",
    ],
    "EMERGENCY_COORDINATOR": [
        "incidents:read", "incidents:write", "incidents:request",
        "agents:read", "agents:trigger",
        "approvals:read", "approvals:decide",
        "inventory:read", "inventory:write",
        "suppliers:read", "suppliers:write",
        "purchase_orders:read", "purchase_orders:confirm",
        "fleet:read", "fleet:write",
        "routes:read", "routes:write",
        "deliveries:read", "deliveries:write", "deliveries:confirm",
        "communications:read", "communications:write",
        "analytics:read", "simulation:control",
    ],
    "WAREHOUSE_MANAGER": [
        "incidents:read", "inventory:read", "inventory:write",
        "deliveries:read", "suppliers:read", "fleet:read", "routes:read",
        "agents:read", "analytics:read", "communications:read",
    ],
    "SUPPLIER": [
        "incidents:read", "suppliers:read", "suppliers:write",
        "purchase_orders:read", "purchase_orders:confirm",
        "communications:read", "analytics:read",
    ],
    "FLEET_MANAGER": [
        "incidents:read", "fleet:read", "fleet:write",
        "routes:read", "routes:write",
        "deliveries:read", "deliveries:write", "analytics:read",
        "agents:read", "communications:read",
    ],
    "RELIEF_CENTRE": [
        "incidents:read", "incidents:write", "incidents:request",
        "deliveries:read", "deliveries:confirm",
        "inventory:read", "suppliers:read", "fleet:read", "routes:read",
        "agents:read", "analytics:read",
        "communications:read", "communications:write",
    ],
    "VIEWER": [
        "incidents:read", "inventory:read", "suppliers:read",
        "fleet:read", "routes:read", "deliveries:read",
        "agents:read", "analytics:read", "communications:read",
    ],
}


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        sub = payload.get("sub")
        if sub is None:
            raise credentials_exception
        user_id = int(sub)
    except (jwt.PyJWTError, ValueError, TypeError):
        raise credentials_exception

    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.id == user_id)
        .first()
    )
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def has_permission(user: User, permission: str) -> bool:
    if not user.role:
        return False
    perms = user.role.permissions or []
    return "*" in perms or permission in perms


def require_roles(allowed_roles: Iterable[str]):
    allowed_set = set(allowed_roles)

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        role_name = current_user.role.name if current_user.role else ""
        if role_name != "SUPER_ADMIN" and role_name not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role_name}' is not authorized for this action",
            )
        return current_user

    return _dependency


def require_permission(permission: str):
    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if not has_permission(current_user, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission}",
            )
        return current_user

    return _dependency


def record_audit_log(
    db: Session,
    *,
    user: Optional[User],
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> AuditLog:
    ip = request.client.host if (request and request.client) else None
    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else "system",
        user_role=user.role.name if (user and user.role) else "SYSTEM",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=details or {},
        ip_address=ip,
    )
    db.add(entry)
    return entry
