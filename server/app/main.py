import os
import logging
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Load .env from server/ directory regardless of where uvicorn is launched from
load_dotenv(Path(__file__).parent.parent / '.env')

from app.routers.vsl_ws import router as vsl_router
from app.routers.vsl_ws_skeleton import router as vsl_skeleton_router
from app.routers.enrollment import router as enrollment_router
from app.routers.enrollment_ws import router as enrollment_ws_router
 
logging.basicConfig(
    level   = logging.INFO,
    format  = '%(asctime)s [%(levelname)s] %(name)s - %(message)s',
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title       = 'VSL AI Server',
    description = 'Vietnamese Sign Language Recognition API',
    version     = '3.0.0',
)

ALLOWED_ORIGINS = os.getenv('ALLOWED_ORIGINS', '*').split(',')

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ALLOWED_ORIGINS,
    allow_credentials = True,
    allow_methods     = ['*'],
    allow_headers     = ['*'],
)

# Register all routers
app.include_router(vsl_router)
app.include_router(vsl_skeleton_router)
app.include_router(enrollment_router)
app.include_router(enrollment_ws_router)

@app.get('/health')
def health():
    return {'status': 'ok', 'version': '3.0.0'}

@app.get('/api/models/status')
def models_status():
    from app.routers.vsl_ws import _base_engines
    from pathlib import Path

    status = {}
    for region in ('bac', 'nam', 'trung'):
        model_path = Path(f'app/models/vsl_bilstm_{region}_best.pth')
        status[region] = {
            'model_exists': model_path.exists(),
            'loaded'      : region in _base_engines,
        }

    return {'models': status}