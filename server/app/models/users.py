

class User(BaseModel):
    __tablename__ = 'users'

    user_id = Column(Integer, primary_key=True, autoincrement=True)

