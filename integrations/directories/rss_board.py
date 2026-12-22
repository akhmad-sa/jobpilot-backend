import xml.etree.ElementTree as ET
import httpx

from app.core.filters import (
    clean_plain_text,
    extract_clean_job_text,
    matches_keyword_rules,
)
from .schema import NormalizedJobItem


class RssJobBoardAdapter:
    @staticmethod
    async def fetch_feed(
        feed_url: str,
        provider_name: str = "rss",
        default_country_code: str | None = None,
        include_keywords: list[str] | None = None,
        exclude_keywords: list[str] | None = None,
        limit: int = 25,
    ) -> list[NormalizedJobItem]:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            res = await client.get(feed_url, headers={"User-Agent": "JobPilotBot/1.0"})
            res.raise_for_status()
            xml_text = res.text

        root = ET.fromstring(xml_text)
        items = root.findall(".//item") or root.findall(
            ".//{http://www.w3.org/2005/Atom}entry"
        )

        results: list[NormalizedJobItem] = []

        for entry in items:
            title_el = (
                entry.find("title")
                if entry.find("title") is not None
                else entry.find("{http://www.w3.org/2005/Atom}title")
            )
            link_el = (
                entry.find("link")
                if entry.find("link") is not None
                else entry.find("{http://www.w3.org/2005/Atom}link")
            )
            desc_el = (
                entry.find("description")
                if entry.find("description") is not None
                else entry.find("{http://www.w3.org/2005/Atom}summary")
            )
            guid_el = (
                entry.find("guid")
                if entry.find("guid") is not None
                else entry.find("{http://www.w3.org/2005/Atom}id")
            )

            raw_title = (
                clean_plain_text(title_el.text or "") if title_el is not None else ""
            )
            link = (
                (link_el.attrib.get("href") or link_el.text or "").strip()
                if link_el is not None
                else None
            )
            raw_desc = (desc_el.text or "").strip() if desc_el is not None else ""
            clean_desc = extract_clean_job_text(raw_desc)

            combined = f"{raw_title} {clean_desc[:500]}"
            if not matches_keyword_rules(
                combined,
                include_keywords=include_keywords,
                exclude_keywords=exclude_keywords,
            ):
                continue

            # Pemisahan pola umum RSS "Company: Job Title" atau "Job Title at Company"
            company = provider_name.title()
            title = raw_title
            if ": " in raw_title:
                parts = raw_title.split(": ", 1)
                company, title = clean_plain_text(parts[0]), clean_plain_text(parts[1])
            elif " at " in raw_title:
                parts = raw_title.rsplit(" at ", 1)
                title, company = clean_plain_text(parts[0]), clean_plain_text(parts[1])

            guid_text = (guid_el.text or "").strip() if guid_el is not None else ""
            external_id = (guid_text or link or raw_title)[:250]
            is_remote = "remote" in combined.lower()

            results.append(
                {
                    "external_id": external_id,
                    "title": title[:250] or "Role from RSS",
                    "company": company[:250],
                    "location": default_country_code or ("Remote" if is_remote else None),
                    "country_code": default_country_code,
                    "is_remote": is_remote,
                    "source_url": link,
                    "raw_description": clean_desc or raw_title,
                    "normalized_data": {
                        "provider": provider_name,
                        "feed_url": feed_url,
                    },
                }
            )
            if len(results) >= limit:
                break

        return results