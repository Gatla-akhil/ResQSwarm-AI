from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload
from app.core.config import get_settings
from app.core.permissions import (
    get_current_user,
    record_audit_log,
    require_roles,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.database.session import get_db
from app.models.models import AuditLog, Role, User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    RoleOut,
    TokenResponse,
    UpdateLanguageRequest,
    UpdateUserRoleRequest,
    UserOut,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication & Users"])
settings = get_settings()


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.email == payload.email.lower().strip())
        .first()
    )
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    user.last_login = datetime.now(timezone.utc)
    record_audit_log(
        db,
        user=user,
        action="USER_LOGIN",
        resource_type="user",
        resource_id=str(user.id),
        details={"email": user.email, "role": user.role.name},
        request=request,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(
        data={"sub": str(user.id), "email": user.email, "role": user.role.name}
    )
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email is already registered")

    # Public self-registration allows operational roles (never SUPER_ADMIN)
    public_allowed = {
        "EMERGENCY_COORDINATOR",
        "WAREHOUSE_MANAGER",
        "FLEET_MANAGER",
        "RELIEF_CENTRE",
        "SUPPLIER",
        "VIEWER",
    }
    requested_role = payload.role_name.upper()
    if requested_role not in public_allowed:
        raise HTTPException(
            status_code=403,
            detail=f"Self-registration is permitted only for roles: {', '.join(sorted(public_allowed))}",
        )

    role = db.query(Role).filter(Role.name == requested_role).first()
    if not role:
        raise HTTPException(status_code=400, detail="Invalid role")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role_id=role.id,
        preferred_language=payload.preferred_language,
        organization=payload.organization,
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit_log(
        db,
        user=user,
        action="USER_REGISTER",
        resource_type="user",
        resource_id=str(user.id),
        details={"role": role.name},
        request=request,
    )
    db.commit()
    db.refresh(user)
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user.id).first()
    return UserOut.model_validate(user)


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.patch("/me/language", response_model=UserOut)
def update_my_language(
    payload: UpdateLanguageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    current_user.preferred_language = payload.preferred_language
    db.commit()
    db.refresh(current_user)
    return UserOut.model_validate(current_user)


@router.get("/roles", response_model=List[RoleOut])
def list_roles(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return [RoleOut.model_validate(r) for r in db.query(Role).order_by(Role.id).all()]


@router.get("/users", response_model=List[UserOut])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["SUPER_ADMIN", "EMERGENCY_COORDINATOR"])),
):
    users = db.query(User).options(joinedload(User.role)).order_by(User.id).all()
    return [UserOut.model_validate(u) for u in users]


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UpdateUserRoleRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["SUPER_ADMIN"])),
):
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    role = db.query(Role).filter(Role.name == payload.role_name.upper()).first()
    if not role:
        raise HTTPException(status_code=400, detail="Invalid role name")

    old_role = user.role.name if user.role else None
    user.role_id = role.id
    if payload.is_active is not None:
        user.is_active = payload.is_active

    record_audit_log(
        db,
        user=current_user,
        action="USER_ROLE_UPDATED",
        resource_type="user",
        resource_id=str(user.id),
        details={"old_role": old_role, "new_role": role.name, "is_active": user.is_active},
        request=request,
    )
    db.commit()
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user.id).first()
    return UserOut.model_validate(user)


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["SUPER_ADMIN", "EMERGENCY_COORDINATOR"])),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).all()
    return [
        {
            "id": l.id,
            "user_id": l.user_id,
            "user_email": l.user_email,
            "user_role": l.user_role,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "details": l.details,
            "ip_address": l.ip_address,
            "created_at": l.created_at.isoformat() if l.created_at else None,
        }
        for l in logs
    ]
