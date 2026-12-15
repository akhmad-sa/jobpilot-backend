import json
import re
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from .schema import NormalizedJobItem


class SingleJobUrlParser:
    @staticmethod
    async def parse_url(url: str) -> NormalizedJobItem:
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            res = await client.get(url, headers=headers)
            res.raise_for_status()
            html = res.text

        soup = BeautifulSoup(html, "html.parser")
        domain = urlparse(url).netloc.replace("www.", "")

        title = None
        company = None
        location = None
        country_code = None
        description = None

        # 1. Prioritaskan Schema.org JSON-LD (JobPosting) yang dipakai LinkedIn, Greenhouse, Lever, dll.
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "{}")
                if isinstance(data, list):
                    data = next((d for d in data if d.get("@type") == "JobPosting"), {})
                if data.get("@type") == "JobPosting":
                    title = data.get("title")
                    org = data.get("hiringOrganization") or {}
                    company = org.get("name") if isinstance(org, dict) else str(org)
                    loc = data.get("jobLocation") or {}
                    if isinstance(loc, list) and loc:
                        loc = loc[0]
                    addr = loc.get("address") if isinstance(loc, dict) else {}
                    if isinstance(addr, dict):
                        location = addr.get("addressLocality") or addr.get("addressCountry")
                        country_code = addr.get("addressCountry") if len(str(addr.get("addressCountry", ""))) <= 3 else None
                    raw_desc = data.get("description") or ""
                    description = " ".join(BeautifulSoup(raw_desc, "html.parser").get_text(" ").split())
                    break
            except Exception:
                continue

        # 2. Fallback ke OpenGraph / HTML Title & Body
        if not title:
            og_title = soup.find("meta", property="og:title")
            title = (og_title["content"] if og_title and og_title.get("content") else (soup.title.string if soup.title else "Imported Job")).strip()

        if not company:
            og_site = soup.find("meta", property="og:site_name")
            company = (og_site["content"] if og_site and og_site.get("content") else domain.split(".")[0].title()).strip()

        if not description:
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()
            description = " ".join(soup.get_text(" ").split())[:12000]

        combined = f"{title} {description[:500]}".lower()
        ext_match = re.search(r"/(\d{6,})", url)

        return {
            "external_id": ext_match.group(1) if ext_match else url[:250],
            "title": title[:250],
            "company": company[:250],
            "location": location[:250] if location else None,
            "country_code": country_code,
            "is_remote": "remote" in combined,
            "source_url": url,
            "raw_description": description or title,
            "normalized_data": {
                "provider": domain,
                "import_method": "manual_url",
            },
        }