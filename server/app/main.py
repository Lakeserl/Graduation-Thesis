import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

# Load .env from server/ directory regardless of where uvicorn is launched from
load_dotenv(Path(__file__).parent.parent / '.env')

from app.observability import RequestMetricsMiddleware, configure_logging, metrics
from app.pipelines.inference import get_model_registry
from app.pipelines.preprocess import is_rust_available
from app.routers.vsl_v1 import router as vsl_v1_router, SERVER_VERSION
from app.routers.vsl_ws import router as vsl_router
from app.routers.enrollment import router as enrollment_router
from app.routers.enrollment_ws import router as enrollment_ws_router

configure_logging()
logger = logging.getLogger(__name__)

app = FastAPI(
    title       = 'VSL AI Server',
    description = 'Vietnamese Sign Language Recognition API (SignConnect v1 + Legacy)',
    version     = SERVER_VERSION,
)

raw_origins = os.getenv('ALLOWED_ORIGINS', 'http://localhost:3000,http://127.0.0.1:3000')
ALLOWED_ORIGINS = [origin.strip() for origin in raw_origins.split(',') if origin.strip()]
ALLOW_CREDENTIALS = '*' not in ALLOWED_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ALLOWED_ORIGINS,
    allow_credentials = ALLOW_CREDENTIALS,
    allow_methods     = ['*'],
    allow_headers     = ['*'],
)
app.add_middleware(RequestMetricsMiddleware)

# Register canonical v1 + legacy routers
app.include_router(vsl_v1_router)
app.include_router(vsl_router)
app.include_router(enrollment_router)
app.include_router(enrollment_ws_router)


@app.get('/health')
def health():
    return {
        'status': 'ok',
        'version': SERVER_VERSION,
        'rust_core_enabled': is_rust_available(),
    }


@app.get('/api/models/status')
def models_status():
    registry = get_model_registry()
    return {
        'models': registry.status(),
        'rust_core_enabled': is_rust_available(),
    }


@app.get('/metrics', include_in_schema=False)
def prometheus_metrics():
    return Response(
        content=metrics.render_prometheus(),
        media_type='text/plain; version=0.0.4; charset=utf-8',
    )
