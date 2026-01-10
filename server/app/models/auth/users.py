from sqlalchemy import String, Column, Integer, DateTime, Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import TIMESTAMP

from app.models.base import Base

users_table_name ="users"
roles_table_name ="roles"
permissions_table_name ="permissions"

class User(Base):
    __tablename__ = users_table_name

    user_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    email = Column(String, nullable=False, unique=True, index=True)
    password_hashed = Column(String(255), nullable=True)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    # full_name = Column(String, nullable=True)
    phone_number = Column(String, nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=True) # Use DateTime type if needed
    updated_at = Column(TIMESTAMP(timezone=True), nullable=True) # Use DateTime type if needed
    is_active = Column(Boolean, nullable=True, default=1) # DÙNG BOOLEAN
    last_login = Column(TIMESTAMP(timezone=True), nullable=True)
    refresh_token = Column(String(1000), nullable=True)
    # signup_date = Column(DateTime, TIMESTAMP(timezone=True), default=datetime.now(UTC), nullable = False)
    # gender = Column(Gender, nullable=False, default=Gender.MALE.value)
    about = Column(String, nullable=True, default = None)
    avatar_url = Column(String, nullable=True)
    is_deleted = Column(Boolean, server_default="false", nullable=True)

    def __repr__(self):
        return f"<User(user_id={self.user_id}, email={self.email}, full_name={self.full_name})>"



