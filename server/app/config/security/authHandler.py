import jwt
from decouple import config
import time
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, HTTPException, status, Header
from config.db import get_db

from typing import Annotated, Union

JWT_SECRET = config("JWT_SECRET")
JWT_ALGORITHM = config("JWT_ALGORITHM")
AUTH_PREFIX = "Bearer "

class AuthHandler(object):
    @staticmethod
    def sign_jwt(user) -> str:
        payload = {
            "user": user,
            "exp": time.time() + 7200  # 2 hours
        }
        token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        return token

    @staticmethod
    def update_jwt(existing_token: str, updated_user: dict) -> str:
        try:
            payload = jwt.decode(existing_token, JWT_SECRET, algorithms=[JWT_ALGORITHM], options={"verify_exp": False})
            payload["user"] = updated_user
            updated_token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
            return updated_token
        except jwt.ExpiredSignatureError:
            raise ValueError("Token has already expired and cannot be updated.")
        except jwt.InvalidTokenError:
            raise ValueError("Invalid token.")

    @staticmethod
    def decode_jwt(token: str) -> str:
        try:
            decode_token = jwt.decode(token, JWT_SECRET, algorithms=JWT_ALGORITHM)
            return decode_token if decode_token['exp'] >= time.time() else None
        except Exception as e:
            print(e)

    @staticmethod
    def sign_jwt_refresh_ID(user_id: int) -> str:
        payload = {
            "user_id": user_id,
            "exp": time.time() + 86400
        }
        refresh_token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        return refresh_token

    @staticmethod
    def sign_jwt_refresh(user) -> str:
        payload = {
            "user": user,
            "exp": time.time() + 86400
        }

        refresh_token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        return refresh_token

    @staticmethod
    def update_jwt_refresh(existing_refresh_token: str, updated_user: dict) -> str:
        try:
            payload = jwt.decode(
                existing_refresh_token,
                JWT_SECRET,
                algorithms=[JWT_ALGORITHM],
                options={"verify_exp": False}
            )
            payload["user"] = updated_user
            updated_refresh_token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
            return updated_refresh_token
        except jwt.ExpiredSignatureError:
            raise ValueError("Refresh token has already expired and cannot be updated.")
        except jwt.InvalidTokenError:
            raise ValueError("Invalid refresh token.")

    @staticmethod
    async def get_current_user(crud: AsyncSession = Depends(get_db),
                               authorization: Annotated[Union[str, None], Header()] = None):
        from services.user_auth_service import UserAuthService

        auth_exception = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials"
        )

        if not authorization:
            raise auth_exception
        if not authorization.startswith(AUTH_PREFIX):
            raise auth_exception

        payload = AuthHandler.decode_jwt(token=authorization[len(AUTH_PREFIX):])
        if payload and payload['user']['user_id']:
            try:

                user = await UserAuthService(db=crud).get_user_by_id(user_id=payload['user']['user_id'])

                if user:
                    return user.user_id
                else:
                    raise HTTPException(status_code=404, detail="User not found")

            except Exception as e:
                raise HTTPException(status_code=500, detail=f"An error occurred while authenticating user: {str(e)}")

        else:
            raise HTTPException(status_code=401, detail="Unauthorized")
