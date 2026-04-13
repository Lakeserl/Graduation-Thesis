import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    DATA_DIR = os.path.join(BASE_DIR, "data")

    MODEL_PATH = os.path.join(DATA_DIR, "sign_encoder_best.pth")
    INDEX_PATH = os.path.join(DATA_DIR, "sign_vector_store.index")
    METADATA_PATH = os.path.join(DATA_DIR, "metadata.pkl")

    INPUT_DIM = 201
    EMBEDDING_DIM = 128

    SEQUENCE_LENGTH = 60
    CONFIDENCE_THRESHOLD = 0.75
    SMOOTHING_WINDOW = 5

    API_KEY = os.getenv("JWT_SECRET_KEY")
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", 8765))
    RATE_LIMIT_WINDOW = 60
    RATE_LIMIT_MAX_REQUESTS = 100
    SESSION_TIMEOUT = 3600
    LANDMARKS_BUFFER_SIZE = 30
    AI_CONFIDENCE_THRESHOLD = 0.75

settings = Config()