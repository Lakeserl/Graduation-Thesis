import logging

try:
    import websockets
    from websockets.server import ServerProtocol
except ImportError:
    print("❌ Please install: pip install websockets")
    raise

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)