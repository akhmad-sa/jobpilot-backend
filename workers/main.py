import asyncio
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("jobpilot.worker")


async def run_worker():
    logger.info("JobPilot Background Worker initialized and waiting for tasks...")
    while True:
        await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(run_worker())