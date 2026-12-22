import hashlib
import html
from urllib.parse import urlparse
import httpx
from ..schema import NormalizedJobItem
from app.core.filters import clean_plain_text, matches_keyword_rules


class WorkInFinlandAdapter:
    DEFAULT_API_URL = "https://www.workinfinland.com/api/jobs/"

    @staticmethod
    def _build_external_id(url: str) -> str:
        parsed = urlparse(url)
        tail = parsed.path.rstrip("/").split("/")[-1]
        if tail and len(tail) >= 6:
            return f"wif-{tail}"[:250]
        return f"wif-{hashlib.sha256(url.encode('utf-8')).hexdigest()[:24]}"

    @classmethod
    async def fetch_jobs(
        cls,
        api_url: str | None = None,
        include_keywords: list[str] | None = None,
        exclude_keywords: list[str] | None = None,
        remote_only: bool = False,
        limit: int = 25,
        page: int = 1,
    ) -> list[NormalizedJobItem]:
        base_url = (api_url or cls.DEFAULT_API_URL).strip()
        inc = [k.strip() for k in (include_keywords or []) if k.strip()]
        exc = [k.strip().lower() for k in (exclude_keywords or []) if k.strip()]

        # Jika ada include_keywords, manfaatkan parameter `query` bawaan API (maks 5 kata kunci teratas)
        queries = inc[:5] if inc else [""]
        per_query_limit = max(limit, 12)

        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; JobPilotBot/1.0; +https://jobpilot.nys.co.id)",
            "Accept": "application/json",
        }

        raw_jobs: list[dict] = []
        seen_urls: set[str] = set()

        async with httpx.AsyncClient(timeout=20.0, headers=headers, follow_redirects=True) as client:
            for q in queries:
                params: dict[str, str | int] = {
                    "limit": per_query_limit,
                    "page": page,
                }
                if q:
                    params["query"] = q

                res = await client.get(base_url, params=params)
                res.raise_for_status()
                payload = res.json()

                for job in payload.get("jobs", []):
                    ext_url = (job.get("externalUrl") or "").strip()
                    if not ext_url or ext_url in seen_urls:
                        continue
                    seen_urls.add(ext_url)
                    raw_jobs.append(job)

        results: list[NormalizedJobItem] = []

        for job in raw_jobs:
            title = clean_plain_text(job.get("title") or "")
            if not title:
                continue

            employer = job.get("employer") or {}
            company = clean_plain_text(employer.get("name") or "Employer in Finland")
            city = clean_plain_text(employer.get("city") or "")
            location = f"{city}, Finland" if city else "Finland"
            ext_url = (job.get("externalUrl") or "").strip()
            expire_date = job.get("expireDate")
            logo_url = (employer.get("imageUrl") or "").strip() or None

            combined = f"{title} {company} {location}"
            is_remote = "remote" in combined.lower()

            if remote_only and not is_remote:
                continue
            if not matches_keyword_rules(combined, exclude_keywords=exclude_keywords):
                continue

            summary_desc = f"{title} — {company} ({location})."
            if expire_date:
                summary_desc += f" Application deadline: {expire_date[:10]}."

            results.append(
                {
                    "external_id": cls._build_external_id(ext_url),
                    "title": title[:250],
                    "company": company[:250],
                    "location": location[:250],
                    "country_code": "FI",
                    "is_remote": is_remote,
                    "source_url": ext_url,
                    "raw_description": summary_desc,
                    "normalized_data": {
                        "provider": "workinfinland",
                        "country": "Finland",
                        "city": city or None,
                        "expire_date": expire_date,
                        "employer_logo": logo_url,
                        "enrichment_status": "PENDING_URL_FETCH",
                    },
                }
            )
            if len(results) >= limit:
                break

        return results