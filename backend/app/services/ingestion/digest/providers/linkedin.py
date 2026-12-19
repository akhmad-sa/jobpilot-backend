from bs4 import BeautifulSoup
from integrations.directories.linkedin.adapter import LinkedInGuestAdapter
from integrations.directories.schema import NormalizedJobItem
from ..base import BaseDigestProvider


class LinkedInDigestProvider(BaseDigestProvider):
    provider_name = "linkedin_digest"
    _IGNORED_ANCHOR_TEXTS = {"view job", "see all jobs", "apply"}

    @classmethod
    def matches(cls, sender: str, subject: str, html: str) -> bool:
        s = sender.lower()
        return "linkedin.com" in s or "linkedin.com/comm/jobs" in html.lower()

    @classmethod
    def _canonicalize_linkedin_url(cls, href: str) -> tuple[str | None, str]:
        ext_id, canonical_url = LinkedInGuestAdapter._canonicalize_job_url(href)
        if ext_id:
            return ext_id, canonical_url
        return None, BaseDigestProvider.unwrap_url(href)

    @classmethod
    def parse(
        cls,
        html: str,
        subject: str,
        sender: str,
        message_id: str | None = None,
    ) -> list[NormalizedJobItem]:
        """Parse email digest LinkedIn menjadi daftar headline lowongan."""
        soup = BeautifulSoup(html or "", "html.parser")
        items: list[NormalizedJobItem] = []
        seen_urls: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if "/jobs/view/" not in href:
                continue

            ext_id, canonical_url = cls._canonicalize_linkedin_url(href)
            if not canonical_url or canonical_url in seen_urls:
                continue

            title = " ".join(anchor.get_text(" ", strip=True).split())
            if len(title) < 4 or title.lower() in cls._IGNORED_ANCHOR_TEXTS:
                continue

            card = anchor.find_parent(["td", "div", "tr"]) or anchor
            lines = [ln.strip() for ln in card.get_text("\n").splitlines() if ln.strip()]

            company = "Company on LinkedIn"
            location = None
            for ln in lines:
                if ln == title:
                    continue
                if "·" in ln:
                    parts = [p.strip() for p in ln.split("·", 1)]
                    company = parts[0] or company
                    location = parts[1] if len(parts) > 1 else None
                    break
                if company == "Company on LinkedIn" and len(ln) <= 80:
                    company = ln
                elif location is None and len(ln) <= 80:
                    location = ln

            seen_urls.add(canonical_url)
            items.append(
                cls.build_item(
                    title=title,
                    company=company,
                    location=location,
                    source_url=canonical_url,
                    external_id=ext_id,
                    message_id=message_id,
                    snippet=" · ".join(lines[:4]),
                )
            )

        return items

    @classmethod
    def parse_job_detail(
        cls,
        html: str,
        source_url: str,
        message_id: str | None = None,
    ) -> dict:
        """Delegasikan parsing halaman detail LinkedIn ke LinkedInGuestAdapter."""
        return LinkedInGuestAdapter.parse_job_detail(
            html=html,
            source_url=source_url,
            message_id=message_id,
            provider_name=cls.provider_name,
        )