import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Import các Router từ thư mục api/
from app.api import ai_routes, signaling

app = FastAPI(title="SignConnect Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ai_routes.router, prefix="/ai", tags=["AI Recognition"])

app.include_router(signaling.router, prefix="/rtc", tags=["WebRTC Signaling"])

@app.get("/")
def home():
    return {
        "status": "Online",
        "services": ["AI Inference", "WebRTC Signaling"]
    }

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)