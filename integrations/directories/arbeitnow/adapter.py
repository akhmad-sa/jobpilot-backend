import httpx
from bs4 import BeautifulSoup
from ..schema import NormalizedJobItem


class ArbeitnowAdapter:
    DEFAULT_API_URL = "https://www.arbeitnow.com/api/job-board-api"

    @classmethod
    async def fetch_jobs(
        cls,
        api_url: str | None = None,
        include_keywords: list[str] | None = None,
        exclude_keywords: list[str] | None = None,
        remote_only: bool = False,
        limit: int = 25,
    ) -> list[NormalizedJobItem]:
        url = (api_url or "").strip()
        if not url.startswith(("http://", "https://")):
            url = cls.DEFAULT_API_URL
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.get(url)
            res.raise_for_status()
            payload = res.json().get("data", [])

        results: list[NormalizedJobItem] = []
        inc = [k.lower() for k in (include_keywords or [])]
        exc = [k.lower() for k in (exclude_keywords or [])]

        for item in payload:
            is_remote = bool(item.get("remote", False))
            if remote_only and not is_remote:
                continue

            title = (item.get("title") or "").strip()
            company = (item.get("company_name") or "Unknown Company").strip()
            raw_html = item.get("description") or ""
            clean_desc = " ".join(BeautifulSoup(raw_html, "html.parser").get_text(" ").split())
            combined = f"{title} {clean_desc[:500]}".lower()

            if exc and any(bad in combined for bad in exc):
                continue
            if inc and not any(kw in combined for kw in inc):
                continue

            location = item.get("location") or ("Remote" if is_remote else None)
            results.append({
                "external_id": item.get("slug"),
                "title": title[:250],
                "company": company[:250],
                "location": location[:250] if location else None,
                "country_code": "DE" if location and "germany" in location.lower() else None,
                "is_remote": is_remote,
                "source_url": item.get("url"),
                "raw_description": clean_desc or title,
                "normalized_data": {
                    "provider": "arbeitnow",
                    "tags": item.get("tags", []),
                    "employment_type": ", ".join(item.get("job_types", [])) or None,
                    "posted_at": item.get("created_at"),
                },
            })
            if len(results) >= limit:
                break

        return results