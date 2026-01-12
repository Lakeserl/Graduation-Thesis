from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator
from app.config.constant import Gender

class UpdateProfileRequest(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=50)
    last_name: Optional[str] = Field(None, min_length=1, max_length=50)
    phone_number: Optional[str] = Field(None, max_length=20)
    gender: Optional[Gender] = None
    about: Optional[str] = Field(None, max_length=500)
    avatar_url: Optional[str] = Field(None, max_length=500)

    @field_validator('phone_number')
    @classmethod
    def validate_phone(cls, v):
        if v and not v.replace('+', '').replace('-', '').replace(' ', '').isdigit():
            raise ValueError('Invalid phone number format')
        return v

    model_config = {
        "json_schema_extra": {
            "example": {
                "first_name": "Jane",
                "last_name": "Doe",
                "phone_number": "+84987654321",
                "gender": "female",
                "about": "I love sign language!"
            }
        }
    }

class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=8, max_length=100)

    @field_validator('new_password')
    @classmethod
    def validate_password(cls, v):
        if not any(char.isdigit() for char in v):
            raise ValueError('Password must contain at least one digit')
        if not any(char.isupper() for char in v):
            raise ValueError('Password must contain at least one uppercase letter')
        return v

    @field_validator('new_password')
    @classmethod
    def passwords_different(cls, v, info):
        if 'old_password' in info.data and v == info.data['old_password']:
            raise ValueError('New password must be different from old password')
        return v

    model_config = {
        "json_schema_extra": {
            "example": {
                "old_password": "OldPass123",
                "new_password": "NewSecurePass456"
            }
        }
    }

class UserResponse(BaseModel):
    user_id: int
    email: EmailStr
    first_name: str
    last_name: str
    full_name: str
    phone_number: Optional[str] = None
    gender: Gender
    about: Optional[str] = None
    avatar_url: Optional[str] = None
    is_active: bool
    is_online: bool = False
    last_login: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {
        "from_attributes": True,
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "email": "user@example.com",
                "first_name": "John",
                "last_name": "Doe",
                "full_name": "John Doe",
                "phone_number": "+84123456789",
                "gender": "male",
                "about": "Hello world!",
                "avatar_url": "https://example.com/avatar.jpg",
                "is_active": True,
                "is_online": False,
                "last_login": "2024-01-01T00:00:00",
                "created_at": "2024-01-01T00:00:00",
                "updated_at": "2024-01-01T00:00:00"
            }
        }
    }

class UserListResponse(BaseModel):
    user_id: int
    first_name: str
    last_name: str
    full_name: str
    avatar_url: Optional[str] = None
    is_online: bool = False
    gender: Gender

    model_config = {
        "from_attributes": True
    }