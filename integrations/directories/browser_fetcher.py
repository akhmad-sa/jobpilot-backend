import asyncio
import logging

logger = logging.getLogger(__name__)

# Pastikan tidak ada dua instance Chromium berjalan bersamaan
_BROWSER_SEMAPHORE = asyncio.Semaphore(1)

_BLOCKED_RESOURCE_TYPES = {"image", "media", "font", "stylesheet"}
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

class CloudflareChallengeError(RuntimeError):
    """Dilempar ketika halaman tertahan di Cloudflare managed challenge."""


_CF_MARKERS = (
    "<title>just a moment...</title>",
    "cf-browser-verification",
    "attention required! | cloudflare",
    "checking your browser before accessing",
)


def is_cloudflare_challenge(html: str) -> bool:
    head = (html or "")[:4000].lower()
    return any(marker in head for marker in _CF_MARKERS)


async def BrowserFetcher(
    url: str,
    timeout_ms: int = 25000,
    wait_after_load_ms: int = 2500,
) -> str:
    """
    Mengambil HTML yang sudah dirender menggunakan Chromium headless (on-demand).
    Hanya dipanggil sebagai fallback terakhir ketika httpx terkena 403/JS challenge.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright belum terpasang di kontainer. "
            "Tambahkan playwright ke requirements.txt dan jalankan 'playwright install chromium'."
        ) from exc

    async with _BROWSER_SEMAPHORE:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                ],
            )
            try:
                context = await browser.new_context(
                    user_agent=_USER_AGENT,
                    viewport={"width": 1280, "height": 800},
                )
                page = await context.new_page()

                # Blokir aset non-esensial agar hemat RAM & lebih cepat
                await page.route(
                    "**/*",
                    lambda route: route.abort()
                    if route.request.resource_type in _BLOCKED_RESOURCE_TYPES
                    else route.continue_(),
                )

                await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                await page.wait_for_timeout(wait_after_load_ms)
                html = await page.content()
                if is_cloudflare_challenge(html):
                    raise CloudflareChallengeError("Cloudflare challenge detected")
                return html
            finally:
                await browser.close()