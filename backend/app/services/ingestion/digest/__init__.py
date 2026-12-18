from integrations.directories.schema import NormalizedJobItem
from .base import BaseDigestProvider
from .generic import GenericDigestProvider
from .providers.linkedin import LinkedInDigestProvider
from .providers.seek import SeekDigestProvider

PROVIDERS: list[type[BaseDigestProvider]] = [
    LinkedInDigestProvider,
    SeekDigestProvider,
    # Tambahkan provider lain di sini nanti (IndeedDigestProvider, JobStreetDigestProvider, dll.)
]


class DigestSplitterService:
    @classmethod
    def split(
        cls,
        html: str,
        subject: str,
        sender: str,
        message_id: str | None = None,
    ) -> list[NormalizedJobItem]:
        """Memilih parser provider yang cocok; fallback ke GenericDigestProvider."""
        if not html or "<a" not in html.lower():
            return []

        for provider in PROVIDERS:
            if provider.matches(sender, subject, html):
                parsed = provider.parse(html, subject, sender, message_id=message_id)
                if parsed:
                    return parsed

        return GenericDigestProvider.parse(html, subject, sender, message_id=message_id)


__all__ = [
    "DigestSplitterService",
    "BaseDigestProvider",
    "GenericDigestProvider",
    "LinkedInDigestProvider",
    "SeekDigestProvider",
]