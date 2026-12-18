import re
from bs4 import BeautifulSoup
from integrations.directories.schema import NormalizedJobItem
from ..base import BaseDigestProvider

SEEK_SKIP_TEXT = {
    "seek",
    "logo",
    "explore now",
    "view all",
    "see all jobs",
    "unsubscribe",
    "privacy",
    "terms",
    "nz.seek.com",
    "seek.co.nz",
    "seek.com.au",
    "help",
}

SEEK_JOB_URL_HINT = re.compile(r"url\.s\.seek\.|seek\.co\.nz|seek\.com\.au", re.I)


class SeekDigestProvider(BaseDigestProvider):
    provider_name = "seek_digest"

    @classmethod
    def matches(cls, sender: str, subject: str, html: str) -> bool:
        s = sender.lower()
        h = (html or "").lower()
        return (
            "seek.co.nz" in s
            or "seek.com.au" in s
            or "url.s.seek." in h
            or "seek job alerts" in s
        )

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
        seen_keys: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if not SEEK_JOB_URL_HINT.search(href):
                continue

            # Lewati tautan logo/gambar kosong
            title = " ".join(anchor.get_text(" ", strip=True).split())
            if not title or len(title) < 4:
                continue
            if title.lower() in SEEK_SKIP_TEXT or title.lower().startswith("http"):
                continue

            # Ambil blok kolom MJML / sel tabel terdekat untuk membaca company & location
            card = anchor.find_parent(["td", "div", "tr"]) or anchor
            lines = [ln.strip() for ln in card.get_text("\n").splitlines() if ln.strip()]

            # Buang teks noise/duplikat judul
            meta_lines = [
                ln for ln in lines
                if ln != title and ln.lower() not in SEEK_SKIP_TEXT and len(ln) <= 100
            ]

            company = meta_lines[0] if len(meta_lines) >= 1 else "Company on SEEK"
            location = meta_lines[1] if len(meta_lines) >= 2 else None

            # Gunakan kunci komposit title|company|location untuk deduplikasi internal
            # karena URL tracking SendGrid (url.s.seek.*) unik per email
            dedup_key = f"{company.lower()}|{title.lower()}|{(location or '').lower()}"
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            item = cls.build_item(
                title=title,
                company=company,
                location=location,
                source_url=href,
                external_id=None,
                message_id=message_id,
                snippet=" · ".join([title, company, location or ""]).strip(" ·"),
            )
            # Penanda agar sync.py memakai title+company+location untuk dedup_hash
            # dan worker mengikuti redirect SendGrid saat enrichment
            item["normalized_data"]["is_tracking_redirect"] = True
            items.append(item)

        return items