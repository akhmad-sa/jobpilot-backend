import json
import re
import httpx
from bs4 import BeautifulSoup

from app.core.filters import extract_clean_job_text
from ..schema import NormalizedJobItem
from .base import BaseUrlHandler


class GenericHtmlUrlHandler(BaseUrlHandler):
    name = "generic_html"

    @classmethod
    def matches(cls, url: str, domain: str) -> bool:
        # Selalu cocok sebagai handler terakhir di URL_PARSER_POOL
        return True

    @classmethod
    async def parse(
        cls,
        url: str,
        client: httpx.AsyncClient,
        headers: dict[str, str],
    ) -> NormalizedJobItem | None:
        res = await client.get(url, headers=headers)
        res.raise_for_status()
        html = res.text

        soup = BeautifulSoup(html, "html.parser")
        domain = url.split("/")[2].replace("www.", "").lower() if "://" in url else ""

        title = None
        company = None
        location = None
        country_code = None
        description = None

        # 1. Prioritaskan Schema.org JSON-LD (JobPosting)
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "{}")
                if isinstance(data, list):
                    data = next(
                        (
                            d
                            for d in data
                            if isinstance(d, dict) and d.get("@type") == "JobPosting"
                        ),
                        {},
                    )
                if isinstance(data, dict) and data.get("@type") == "JobPosting":
                    title = data.get("title")
                    org = data.get("hiringOrganization") or {}
                    company = org.get("name") if isinstance(org, dict) else str(org)
                    loc = data.get("jobLocation") or {}
                    if isinstance(loc, list) and loc:
                        loc = loc[0]
                    addr = loc.get("address") if isinstance(loc, dict) else {}
                    if isinstance(addr, dict):
                        location = addr.get("addressLocality") or addr.get(
                            "addressCountry"
                        )
                        country_raw = str(addr.get("addressCountry", "")).strip()
                        country_code = (
                            country_raw if 0 < len(country_raw) <= 3 else None
                        )
                    raw_desc = data.get("description") or ""
                    description = extract_clean_job_text(raw_desc)[:12000]
                    break
            except Exception:
                continue

        # 2. Fallback ke OpenGraph / HTML Title & Pipeline app.core.filters
        if not title:
            og_title = soup.find("meta", property="og:title")
            title = (
                og_title["content"]
                if og_title and og_title.get("content")
                else (soup.title.string if soup.title else "Imported Job")
            ).strip()

        if not company:
            og_site = soup.find("meta", property="og:site_name")
            company = (
                og_site["content"]
                if og_site and og_site.get("content")
                else domain.split(".")[0].title()
            ).strip()

        if not description:
            description = extract_clean_job_text(html)[:12000]

        enrichment_status = (
            "ENRICHED" if len(description.strip()) >= 120 else "NEEDS_JS_RENDER"
        )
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
                "enrichment_status": enrichment_status,
            },
        }