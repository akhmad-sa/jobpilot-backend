import re
from bs4 import BeautifulSoup
from integrations.directories.schema import NormalizedJobItem
from .base import BaseDigestProvider

JOB_URL_PATTERN = re.compile(r"/(jobs?|careers?|vacanc(y|ies)|position|opening|lowongan|view)/", re.I)
SKIP_TEXT = {"unsubscribe", "view all", "see more", "privacy policy", "terms", "help", "apply"}


class GenericDigestProvider(BaseDigestProvider):
    provider_name = "email_digest"

    @classmethod
    def matches(cls, sender: str, subject: str, html: str) -> bool:
        return True

    @classmethod
    def parse(
        cls,
        html: str,
        subject: str,
        sender: str,
        message_id: str | None = None,
    ) -> list[NormalizedJobItem]:
        soup = BeautifulSoup(html or "", "html.parser")
        items: list[NormalizedJobItem] = []
        seen_urls: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            raw_href = anchor["href"].strip()
            if not raw_href.startswith(("http://", "https://")):
                continue

            clean_url = cls.unwrap_url(raw_href)
            if not JOB_URL_PATTERN.search(clean_url) or clean_url in seen_urls:
                continue

            title = " ".join(anchor.get_text(" ", strip=True).split())
            if len(title) < 5 or title.lower() in SKIP_TEXT:
                continue

            card = anchor.find_parent(["td", "div", "li", "tr"]) or anchor
            lines = [ln.strip() for ln in card.get_text("\n").splitlines() if ln.strip()]
            company = sender.split("<")[0].strip() or "Unknown Company"
            location = None

            for ln in lines:
                if ln == title:
                    continue
                if "·" in ln:
                    parts = [p.strip() for p in ln.split("·", 1)]
                    company = parts[0] or company
                    location = parts[1] if len(parts) > 1 else None
                    break

            seen_urls.add(clean_url)
            items.append(
                cls.build_item(
                    title=title,
                    company=company,
                    location=location,
                    source_url=clean_url,
                    message_id=message_id,
                    snippet=" · ".join(lines[:4]),
                )
            )

        # Hanya anggap sebagai digest jika ditemukan >= 2 kandidat tautan lowongan
        return items if len(items) >= 2 else []