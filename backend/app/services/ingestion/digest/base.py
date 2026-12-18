from abc import ABC, abstractmethod
from urllib.parse import parse_qs, unquote, urlparse, urlunparse
from bs4 import BeautifulSoup
from integrations.directories.schema import NormalizedJobItem


class BaseDigestProvider(ABC):
    """Kontrak dasar untuk setiap parser email digest provider."""
    provider_name: str = "generic"

    @classmethod
    @abstractmethod
    def matches(cls, sender: str, subject: str, html: str) -> bool:
        """Mengembalikan True jika email cocok dengan karakteristik provider ini."""

    @classmethod
    @abstractmethod
    def parse(
        cls,
        html: str,
        subject: str,
        sender: str,
        message_id: str | None = None,
    ) -> list[NormalizedJobItem]:
        """Memecah HTML email menjadi daftar NormalizedJobItem."""

    @staticmethod
    def unwrap_url(raw_url: str) -> str:
        """Membuka tautan redirect umum (?url=... / ?u=...) dan membuang UTM/tracking."""
        if not raw_url:
            return ""
        url = raw_url.strip()
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)

        # Buka redirect wrapper umum jika ada
        for param in ("url", "u", "redirect", "target", "dest"):
            if param in qs and qs[param]:
                candidate = unquote(qs[param][0])
                if candidate.startswith(("http://", "https://")):
                    parsed = urlparse(candidate)
                    qs = parse_qs(parsed.query)
                    break

        # Hapus parameter tracking umum
        tracking_prefixes = ("utm_", "ref", "tracking", "trk", "mid", "lipi")
        clean_query_items = [
            f"{k}={v[0]}"
            for k, v in qs.items()
            if not k.lower().startswith(tracking_prefixes)
        ]
        return urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path.rstrip("/"),
            "",
            "&".join(clean_query_items),
            "",
        ))

    @classmethod
    def build_item(
        cls,
        title: str,
        company: str,
        location: str | None,
        source_url: str,
        external_id: str | None = None,
        message_id: str | None = None,
        snippet: str = "",
    ) -> NormalizedJobItem:
        combined = f"{title} {location or ''} {snippet}".lower()
        return {
            "external_id": (external_id or source_url)[:250],
            "title": title.strip()[:250],
            "company": (company or "Unknown Company").strip()[:250],
            "location": location.strip()[:250] if location else None,
            "country_code": None,
            "is_remote": any(w in combined for w in ("remote", "work from home", "wfh")),
            "source_url": source_url,
            "raw_description": snippet.strip() or f"{title} — {company} ({location or 'Unspecified'})",
            "normalized_data": {
                "provider": cls.provider_name,
                "is_digest_item": True,
                "digest_message_id": message_id,
                "enrichment_status": "PENDING_URL_FETCH",
                "enrichment_attempts": 0,
            },
        }