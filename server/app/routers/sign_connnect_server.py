import asyncio
import json
import logging
import secrets
from datetime import datetime
from typing import Dict, List
import websockets
from app.config.config import Config
from app.config.constant import OpCode
from app.config.db import logger
from app.models.RoomData import RoomData
from app.models.user_session import UserSession
from app.config.websocket import ServerProtocol
from app.utils.send_message import send_message, send_error
from app.config.security.jwtHandler import decode_token
import os
import httpx
from clerk_backend_api import Clerk
from clerk_backend_api.models import AuthenticateRequestOptions
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from app.services.ai_inference import AIInferenceService


class SignConnectServer:
    def __init__(self):
        self.config = Config()
        self.sessions: Dict[str, UserSession] = {}
        self.rooms: Dict[str, RoomData] = {}
        self.rate_limits: Dict[str, List[datetime]] = {}
        self.ai_engine = AIInferenceService()

    async def start(self):
        logger.info(f"Server starting on {self.config.HOST}:{self.config.PORT}")
        asyncio.create_task(self.cleanup_expired_sessions())

        async with websockets.serve(
                self.handle_client,
                self.config.HOST,
                self.config.PORT,
                ping_interval=30,
                ping_timeout=10
        ):
            logger.info(f"Server running on ws://{self.config.HOST}:{self.config.PORT}")
            await asyncio.Future()

    async def handle_client(self, websocket: ServerProtocol):
        temp_id = secrets.token_urlsafe(16)
        session = None

        try:
            await send_message(websocket, OpCode.AUTH_REQUEST, {

                "message": "No auth detected. Log in within 5 seconds or get kicked.",
                "vsl_data_processor.py session_id": session_id,
            })

            try:
                raw_message = await asyncio.wait_for(websocket.recv(), timeout=5.0)
                data = json.loads(raw_message)

                if data.get("op") != OpCode.AUTH_REQUEST:
                    await send_error(websocket, OpCode.ERROR_UNAUTHORIZED, "Expected auth request")
                    await websocket.close(1008, "Auth Required")
                    return

                access_token = data.get("d", {}).get("access_token")
                if not access_token:
                    await send_error(websocket, OpCode.ERROR_UNAUTHORIZED, "Missing access_token")
                    await websocket.close(1008, "Missing Token")
                    return

                try:
                    clerk = Clerk(bearer_auth=os.getenv("CLERK_SECRET_KEY"))
                    req = httpx.Request("GET", "http://localhost", headers={"Authorization": f"Bearer {access_token}"})
                    auth_state = await clerk.authenticate_request_async(
                        request=req,
                        options=AuthenticateRequestOptions()
                    )
                    
                    if not auth_state.is_signed_in:
                        await send_error(websocket, OpCode.AUTH_FAILED, "Invalid or expired clerk token")
                        await websocket.close(1008, "Invalid Token")
                        return

                    user_id = auth_state.to_auth().user_id
                    email = "unknown@clerk.dev" # Clerk Auth payload doesn't expose email directly in basic verify without API call
                except Exception as e:
                    await send_error(websocket, OpCode.AUTH_FAILED, f"Clerk verification failed: {e}")
                    await websocket.close(1008, "Invalid Token")
                    return

                session_id = secrets.token_urlsafe(16)
                session = UserSession(
                    user_id=user_id,
                    session_id=session_id,
                    websocket=websocket,
                    authenticated=True,
                    connected_at=datetime.now(),
                    last_activity=datetime.now(),
                    username=email.split('@')[0] if email else f"User_{user_id}"
                )

                self.sessions[user_id] = session

                await send_message(websocket, OpCode.AUTH_SUCCESS, {
                    "status": "ok",
                    "session": session.to_dict()
                })

                logging.info(f"✅ User authenticated: {user_id} ({email})")

            except asyncio.TimeoutError:
                logging.warning(f"Auth timeout for temp_id: {temp_id}")
                await send_error(websocket, OpCode.ERROR_UNAUTHORIZED, "Auth timeout: 5s")
                await websocket.close(1008, "Authentication Timeout")
                return
            except json.JSONDecodeError:
                await send_error(websocket, OpCode.ERROR_INVALID_PAYLOAD, "Invalid JSON")
                await websocket.close(1008, "Invalid JSON")
                return

            if session and session.authenticated:
                async for message in websocket:
                    await self.handle_message(session.user_id, message)

        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as e:
            logging.error(f"❌ Error handling client: {e}", exc_info=True)
        finally:
            if session:
                await self.handle_disconnect(session.user_id)

    async def handle_disconnect(self, user_id: str):
        if user_id not in self.sessions:
            return

        session = self.sessions[user_id]

        if session.room_id and session.room_id in self.rooms:
            room = self.rooms[session.room_id]
            room.participants.discard(user_id)

            await self.broadcast_to_room(session.room_id, OpCode.NOTIFY_USER_LEFT, {"user_id": user_id})

            if not room.participants:
                del self.rooms[session.room_id]

        del self.sessions[user_id]
        self.ai_engine.remove_session(user_id)
        logging.info(f"Disconnected: {user_id}")

    async def handle_message(self, user_id: str, raw_message: str):
        session = self.sessions.get(user_id)
        if not session: return

        try:
            data = json.loads(raw_message)
            opcode = data.get("op")
            payload = data.get("d", {})

            if opcode is None:
                await send_error(session.websocket, OpCode.ERROR_INVALID_PAYLOAD, "Missing opcode")
                return

            session.update_activity()

            if not self.check_rate_limit(user_id):
                await send_error(session.websocket, OpCode.ERROR_RATE_LIMIT, "Slow down!")
                return

            if opcode != OpCode.AUTH_REQUEST and not session.authenticated:
                await send_error(session.websocket, OpCode.ERROR_UNAUTHORIZED, "Not authenticated")
                return

            await self.route_to_handler(user_id, opcode, payload)

        except json.JSONDecodeError:
            await send_error(session.websocket, OpCode.ERROR_INVALID_PAYLOAD, "Invalid JSON")

    async def route_to_handler(self, user_id: str, opcode: int, payload: dict):
        session = self.sessions.get(user_id)

        handlers = {
            OpCode.AUTH_REFRESH: self.handle_auth_refresh,
            OpCode.AI_LANDMARKS_STREAM: self.handle_ai_stream,
            # OpCode.ROOM_CREATE: self.handle_room_create,
            # OpCode.ROOM_JOIN: self.handle_room_join,
        }

        handler = handlers.get(opcode)

        if handler:
            await handler(user_id, payload)
        else:
            await self.handle_todo(user_id, opcode, payload)

    async def handle_todo(self, user_id, opcode, payload):
        session = self.sessions.get(user_id)
        logging.info(f"🛠 TODO: Opcode {opcode} called by {user_id}")
        await send_message(session.websocket, opcode, {
            "coordinate": 1,
            "status": "ok",
            "message": "Feature pending implementation"
        })

    async def handle_ai_stream(self, user_id: str, payload: dict):
        session = self.sessions[user_id]
        region = payload.get("region", "all")
        result = self.ai_engine.process_stream(user_id, payload, region)
        
        if result:
            if result.get("completed"):
                await send_message(session.websocket, OpCode.AI_TEXT_RESULT, result)
            elif result.get("status") == "signing_started":
                await send_message(session.websocket, OpCode.AI_GESTURE_START, {})
            elif result.get("status") == "calibrating":
                pass
            elif "error" in result:
                await send_message(session.websocket, OpCode.AI_ERROR, result)

    async def handle_auth_refresh(self, user_id: str, payload: dict):
        session = self.sessions[user_id]
        if session.authenticated:
            session.update_activity()
            await send_message(session.websocket, OpCode.AUTH_REFRESH, {
                "message": "Session refreshed",
                "session": session.to_dict()
            })
        else:
            await send_error(
                session.websocket,
                OpCode.ERROR_UNAUTHORIZED,
                "Invalid session"
            )

    def check_rate_limit(self, user_id: str) -> bool:
        now = datetime.now()
        if user_id not in self.rate_limits:
            self.rate_limits[user_id] = []

        self.rate_limits[user_id] = [t for t in self.rate_limits[user_id]
                                     if (now - t).seconds < self.config.RATE_LIMIT_WINDOW]

        if len(self.rate_limits[user_id]) >= self.config.RATE_LIMIT_MAX_REQUESTS:
            return False

        self.rate_limits[user_id].append(now)
        return True

    async def broadcast_to_room(self, room_id, opcode, data, exclude=None):
        if room_id not in self.rooms: return
        exclude = exclude or set()
        for uid in self.rooms[room_id].participants:
            if uid not in exclude and uid in self.sessions:
                await send_message(self.sessions[uid].websocket, opcode, data)

    async def cleanup_expired_sessions(self):
        while True:
            await asyncio.sleep(60)
            now = datetime.now()
            expired = [uid for uid, sess in self.sessions.items()
                       if sess.is_expired(self.config.SESSION_TIMEOUT)]
            for uid in expired:
                logging.info(f"Cleanup expired: {uid}")
                await self.handle_disconnect(uid)