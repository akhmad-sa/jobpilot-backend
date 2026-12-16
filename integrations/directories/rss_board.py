import xml.etree.ElementTree as ET
import httpx
from bs4 import BeautifulSoup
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
        items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")

        inc = [k.lower() for k in (include_keywords or [])]
        exc = [k.lower() for k in (exclude_keywords or [])]
        results: list[NormalizedJobItem] = []

        for entry in items:
            title_el = entry.find("title") if entry.find("title") is not None else entry.find("{http://www.w3.org/2005/Atom}title")
            link_el = entry.find("link") if entry.find("link") is not None else entry.find("{http://www.w3.org/2005/Atom}link")
            desc_el = entry.find("description") if entry.find("description") is not None else entry.find("{http://www.w3.org/2005/Atom}summary")
            guid_el = entry.find("guid") if entry.find("guid") is not None else entry.find("{http://www.w3.org/2005/Atom}id")

            raw_title = (title_el.text or "").strip() if title_el is not None else ""
            link = (link_el.attrib.get("href") or link_el.text or "").strip() if link_el is not None else None
            raw_desc = (desc_el.text or "").strip() if desc_el is not None else ""
            clean_desc = " ".join(BeautifulSoup(raw_desc, "html.parser").get_text(" ").split())

            combined = f"{raw_title} {clean_desc[:500]}".lower()
            if exc and any(bad in combined for bad in exc):
                continue
            if inc and not any(kw in combined for kw in inc):
                continue

            # Pemisahan pola umum RSS "Company: Job Title" atau "Job Title at Company"
            company = provider_name.title()
            title = raw_title
            if ": " in raw_title:
                parts = raw_title.split(": ", 1)
                company, title = parts[0].strip(), parts[1].strip()
            elif " at " in raw_title:
                parts = raw_title.rsplit(" at ", 1)
                title, company = parts[0].strip(), parts[1].strip()

            results.append({
                "external_id": (guid_el.text or link)[:250] if guid_el is not None else link,
                "title": title[:250] or "Role from RSS",
                "company": company[:250],
                "location": default_country_code or ("Remote" if "remote" in combined else None),
                "country_code": default_country_code,
                "is_remote": "remote" in combined,
                "source_url": link,
                "raw_description": clean_desc or raw_title,
                "normalized_data": {
                    "provider": provider_name,
                    "feed_url": feed_url,
                },
            })
            if len(results) >= limit:
                break

        return results