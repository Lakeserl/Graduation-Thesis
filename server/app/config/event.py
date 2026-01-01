import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Query

from services.auth_service import refresh_access_token
from services.scheduler import scheduler, setup_scheduler

# Store background tasks to prevent garbage collection
background_tasks = []


async def token_refresh_scheduler(refresh_token: str = Query(...)):
    """Continuously refresh the access token."""
    print("Starting token refresh scheduler...")
    while True:
        try:
            success = await refresh_access_token(refresh_token)
            if not success:
                print("Failed to refresh access token.")
                break
        except Exception as e:
            print(f"Error in token refresh scheduler: {e}")
            break
        await asyncio.sleep(3600)


async def unified_channels_scheduler(access_token: str = Query(...), joined=True):
    """Continuously fetch and process channels."""
    from services.channel_service import fetch_channels, process_channel

    processed_message_ids = set()
    print("Starting unified channels scheduler...")
    next_token = None

    while True:

        try:
            channels, next_token = await fetch_channels(access_token, joined, next_token)

            if channels:
                print(f"Fetched {len(channels)} channels")
                for channel in channels:
                    await process_channel(access_token, channel, processed_message_ids)
        except Exception as e:
            print(f"Error in unified channel scheduler: {e}")
            next_token = None
        await asyncio.sleep(4)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start background tasks if needed
    # refresh_task = asyncio.create_task(token_refresh_scheduler())
    # channels_task = asyncio.create_task(unified_channels_scheduler(joined=True))
    # background_tasks.extend([refresh_task, channels_task])

    setup_scheduler()
    scheduler.start()

    try:
        # App runs here
        yield
    except asyncio.CancelledError:
        # Happens on shutdown/reload; proceed to cleanup without noisy trace
        pass
    finally:
        # Stop scheduler safely
        try:
            # Non-blocking shutdown to avoid awaiting long jobs during reload
            scheduler.shutdown(wait=False)
        except Exception:
            # Ignore shutdown errors during teardown
            pass

        # Cancel and drain background tasks
        for task in background_tasks:
            if not task.done():
                task.cancel()

        if background_tasks:
            # Suppress cancellation noise while gathering
            with suppress(asyncio.CancelledError):
                await asyncio.gather(*background_tasks, return_exceptions=True)