import logging
import re
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from ..schema import NormalizedJobItem

logger = logging.getLogger(__name__)


class LinkedInGuestAdapter:
    DEFAULT_API_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    @staticmethod
    def _canonicalize_job_url(raw_href: str) -> tuple[str | None, str]:
        """Membersihkan tracking query LinkedIn menjadi URL kanonik & mengekstrak job_id."""
        if not raw_href:
            return None, ""
        parsed = urlparse(raw_href.strip())
        clean_path = parsed.path.rstrip("/")
        match = re.search(r"-(\d+)$|/view/(\d+)", clean_path)
        job_id = (match.group(1) or match.group(2)) if match else ""
        if job_id:
            return f"wif-li-{job_id}", f"https://www.linkedin.com/jobs/view/{job_id}"
        clean_url = f"https://www.linkedin.com{clean_path}" if clean_path.startswith("/") else raw_href.split("?")[0]
        return None, clean_url

    @classmethod
    async def fetch_jobs(
        cls,
        api_url: str | None = None,
        include_keywords: list[str] | None = None,
        exclude_keywords: list[str] | None = None,
        remote_only: bool = False,
        location: str = "",
        limit: int = 15,
    ) -> list[NormalizedJobItem]:
        target_url = (api_url or cls.DEFAULT_API_URL).strip()
        inc = [k.strip() for k in (include_keywords or []) if k.strip()]
        exc = [k.strip().lower() for k in (exclude_keywords or []) if k.strip()]

        # Gabungkan maksimal 3 kata kunci teratas dengan OR agar cukup 1 HTTP request
        keywords_query = " OR ".join(f'"{k}"' if " " in k else k for k in inc[:3]) if inc else ""

        params: dict[str, str | int] = {
            "keywords": keywords_query,
            "location": location.strip(),
            "start": 0,
        }
        if remote_only:
            # Filter f_WT=2 pada LinkedIn Guest Search menandakan Remote
            params["f_WT"] = "2"

        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }

        try:
            async with httpx.AsyncClient(timeout=20.0, headers=headers, follow_redirects=True) as client:
                res = await client.get(target_url, params=params)
                if res.status_code in (429, 999):
                    logger.warning("LinkedIn Guest API rate-limited (HTTP %s). Melewati siklus ini.", res.status_code)
                    return []
                res.raise_for_status()
                html_text = res.text
        except httpx.HTTPError as exc_err:
            logger.warning("Gagal mengambil data dari LinkedIn Guest API: %s", exc_err)
            return []

        soup = BeautifulSoup(html_text, "html.parser")
        cards = soup.select("li")
        results: list[NormalizedJobItem] = []
        seen_urls: set[str] = set()

        for card in cards:
            title_el = card.select_one("h3.base-search-card__title")
            company_el = card.select_one("h4.base-search-card__subtitle")
            loc_el = card.select_one("span.job-search-card__location")
            link_el = card.select_one("a.base-card__full-link, a.base-search-card__full-link")
            time_el = card.select_one("time")

            if not title_el or not link_el:
                continue

            title = " ".join(title_el.get_text(" ").split())
            company = " ".join(company_el.get_text(" ").split()) if company_el else "Company on LinkedIn"
            job_loc = " ".join(loc_el.get_text(" ").split()) if loc_el else (location or "Remote")
            posted_at = time_el.get("datetime") if time_el else None

            ext_id, canonical_url = cls._canonicalize_job_url(link_el.get("href") or "")
            if not canonical_url or canonical_url in seen_urls:
                continue
            seen_urls.add(canonical_url)

            combined = f"{title} {company} {job_loc}".lower()
            is_remote = remote_only or any(w in combined for w in ("remote", "work from home", "wfh"))

            if exc and any(bad in combined for bad in exc):
                continue

            summary_desc = f"{title} — {company} ({job_loc})."
            if posted_at:
                summary_desc += f" Posted: {posted_at}."

            results.append(
                {
                    "external_id": (ext_id or canonical_url)[:250],
                    "title": title[:250],
                    "company": company[:250],
                    "location": job_loc[:250],
                    "country_code": "ID" if "indonesia" in job_loc.lower() else None,
                    "is_remote": is_remote,
                    "source_url": canonical_url,
                    "raw_description": summary_desc,
                    "normalized_data": {
                        "provider": "linkedin",
                        "posted_at": posted_at,
                        "enrichment_status": "PENDING_URL_FETCH",
                    },
                }
            )
            if len(results) >= limit:
                break

        return results