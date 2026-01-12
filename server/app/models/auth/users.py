from sqlalchemy import String, Column, Integer, Boolean, Enum
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import TIMESTAMP

from app.models.base import Base
from app.config.constant import Gender  # Class Enum của bạn

users_table_name = "users"


class User(Base):
    __tablename__ = users_table_name

    user_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    email = Column(String, nullable=False, unique=True, index=True)
    password_hashed = Column(String(255), nullable=False)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    phone_number = Column(String, nullable=True)
    gender = Column(Enum(Gender), nullable=False, default=Gender.MALE)
    about = Column(String, nullable=True)
    avatar_url = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    is_deleted = Column(Boolean, server_default="false", default=False)
    last_login = Column(TIMESTAMP(timezone=True), nullable=True)
    refresh_token = Column(String(1000), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self):
        return f"<User(user_id={self.user_id}, email={self.email})>"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"