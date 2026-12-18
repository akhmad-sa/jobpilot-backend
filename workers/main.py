import asyncio
import logging
from workers.url_enricher import run_enrichment_batch

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("jobpilot-worker")

POLL_INTERVAL_SECONDS = 90


async def worker_loop() -> None:
    logger.info("jobpilot-worker aktif (Lazy URL Enricher interval: %ss)", POLL_INTERVAL_SECONDS)
    while True:
        try:
            stats = await run_enrichment_batch()
            if stats["fetched"] > 0:
                logger.info(
                    "Siklus enrich selesai — fetched=%s enriched=%s retried=%s fallback=%s",
                    stats["fetched"],
                    stats["enriched"],
                    stats["retried"],
                    stats["fallback"],
                )
        except Exception:
            logger.exception("Terjadi error pada siklus jobpilot-worker")

        await asyncio.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(worker_loop())