from abc import ABC, abstractmethod
import httpx
from ..schema import NormalizedJobItem


class BaseUrlHandler(ABC):
    name: str = "base"

    @classmethod
    @abstractmethod
    def matches(cls, url: str, domain: str) -> bool:
        """Kembalikan True jika handler ini mampu memproses URL tersebut."""

    @classmethod
    @abstractmethod
    async def parse(
        cls,
        url: str,
        client: httpx.AsyncClient,
        headers: dict[str, str],
    ) -> NormalizedJobItem | None:
        """Ekstrak data lowongan menjadi NormalizedJobItem atau None jika fallback."""