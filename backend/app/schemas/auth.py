from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class RoleOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    permissions: List[str] = []

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: RoleOut
    preferred_language: str
    organization: Optional[str] = None
    supplier_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    relief_centre_id: Optional[int] = None
    is_active: bool
    created_at: datetime
    last_login: Optional[datetime] = None

    model_config = {"from_attributes": True}


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=4)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    role_name: str = Field(default="VIEWER")
    preferred_language: str = Field(default="en")
    organization: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserOut


class UpdateLanguageRequest(BaseModel):
    preferred_language: str = Field(pattern="^(en|hi|te|ta|kn|ml|bn|mr)$")


class UpdateUserRoleRequest(BaseModel):
    role_name: str
    is_active: Optional[bool] = None
