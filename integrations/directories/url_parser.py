from urllib.parse import urlparse
import httpx
from .schema import NormalizedJobItem
from .url_pool import URL_PARSER_POOL


class SingleJobUrlParser:
    DEFAULT_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }

    @classmethod
    async def parse_url(cls, url: str) -> NormalizedJobItem:
        domain = urlparse(url).netloc.replace("www.", "").lower()

        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            for handler in URL_PARSER_POOL:
                if not handler.matches(url, domain):
                    continue
                result = await handler.parse(url, client, cls.DEFAULT_HEADERS)
                if result:
                    return result

        raise ValueError(f"Tidak ada handler yang berhasil mem-parsing URL: {url}")