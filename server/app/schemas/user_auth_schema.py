import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field
from config.settings import ACCESS_TOKEN_EXPIRE_MINUTES


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone_number: str
    disability_type: Optional[str] = Field(None, description="hearing, none")

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = ACCESS_TOKEN_EXPIRE_MINUTES * 60

class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    user_id: int
    email: str
    first_name: str
    last_name: str
    full_name: str
    phone_number: Optional[str]
    disability_type: Optional[str]
    avatar_url: Optional[str]
    is_active: bool
    created_at: datetime

    model_config= {
        "from_attributes": True
    }

class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=8, max_length=100)

class UpdateProfileRequest(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone_number: Optional[str] = Field(None, max_length=20)
    about: Optional[str] = Field(None, max_length=1000)
    disability_type: Optional[str] = None
