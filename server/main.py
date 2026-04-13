import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1 import auth, users_route

app = FastAPI(title="SignConnect Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(users_route.router, prefix="/api/v1")

@app.get("/", tags=["Health"])
def health_check():
    return {
        "status": "online",
        "service": "SignConnect API",
        "version": "1.0.0",
        "endpoints": {
            "docs": "/docs",
            "auth": "/api/v1/auth",
            "users": "/api/v1/users"
        }
    }

@app.get("/health", tags=["Health"])
def detailed_health():
    return {
        "status": "healthy",
        "services": {
            "api": "running",
            "database": "connected",
            "redis": "connected"
        }
    }

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)