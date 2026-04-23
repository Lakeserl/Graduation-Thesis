import asyncio
from app.config.sign_connect_server import SignConnectServer

if __name__ == "__main__":
    server = SignConnectServer()
    asyncio.run(server.start())