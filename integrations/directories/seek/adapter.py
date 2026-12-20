import json
import logging
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ..schema import NormalizedJobItem
from .countries import SEEK_COUNTRIES, SeekCountryConfig, resolve_country_by_url

logger = logging.getLogger(__name__)

_JOB_ID_RE = re.compile(r"/job/(\d+)")


class SeekAdapter:
    """Adapter terpadu untuk ekosistem SEEK Group (ID/JobStreet, NZ, AU)."""

    @staticmethod
    def _build_slug(keyword: str) -> str:
        clean = re.sub(r"[^A-Za-z0-9\s]+", " ", keyword.strip())
        return "-".join(clean.split())

    @classmethod
    def build_search_url(
        cls,
        country: str,
        include_keywords: list[str] | None = None,
        remote_only: bool = False,
        location: str = "",
        page: int = 1,
    ) -> str:
        cfg = SEEK_COUNTRIES.get(country.lower(), SEEK_COUNTRIES["nz"])
        base = cfg["base_url"].rstrip("/")
        slugs = [cls._build_slug(k) for k in (include_keywords or []) if cls._build_slug(k)]

        if not slugs:
            url = f"{base}/jobs"
        elif len(slugs) == 1:
            url = f"{base}/{slugs[0]}-jobs"
        else:
            # Pola multi-keyword SEEK/JobStreet: /kw1,-kw2,-kw3-jobs
            url = f"{base}/{',-'.join(slugs[:4])}-jobs"

        if location.strip():
            loc_slug = cls._build_slug(location)
            if loc_slug:
                url = f"{url}/in-{loc_slug}"

        params: list[str] = []
        if remote_only:
            params.append("workarrangement=3")  # 3 umumnya Remote di platform SEEK
        if page > 1:
            params.append(f"page={page}")
        if params:
            url = f"{url}?{'&'.join(params)}"
        return url

    @staticmethod
    def _canonicalize_job_url(
        raw_href: str, cfg: SeekCountryConfig
    ) -> tuple[str | None, str]:
        if not raw_href:
            return None, ""
        full_url = urljoin(cfg["base_url"] + "/", raw_href.strip())
        match = _JOB_ID_RE.search(full_url)
        if match:
            job_id = match.group(1)
            prefix = cfg["country_code"].lower()
            return f"seek-{prefix}-{job_id}", f"{cfg['base_url'].rstrip('/')}/job/{job_id}"
        parsed = urlparse(full_url)
        return None, f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

    @staticmethod
    def _build_headers(cfg: SeekCountryConfig) -> dict[str, str]:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": cfg["accept_language"],
            "Referer": cfg["base_url"] + "/",
        }

    @classmethod
    async def fetch_jobs(
        cls,
        api_url: str | None = None,
        include_keywords: list[str] | None = None,
        exclude_keywords: list[str] | None = None,
        remote_only: bool = False,
        location: str = "",
        country: str = "nz",
        limit: int = 20,
    ) -> list[NormalizedJobItem]:
        cfg = SEEK_COUNTRIES.get(country.lower(), SEEK_COUNTRIES["nz"])
        target_url = (api_url or "").strip()
        if not target_url or target_url.rstrip("/") == cfg["base_url"].rstrip("/"):
            target_url = cls.build_search_url(
                country=country,
                include_keywords=include_keywords,
                remote_only=remote_only,
                location=location,
            )

        exc = [k.strip().lower() for k in (exclude_keywords or []) if k.strip()]

        try:
            async with httpx.AsyncClient(
                timeout=20.0,
                headers=cls._build_headers(cfg),
                follow_redirects=True,
            ) as client:
                res = await client.get(target_url)
                if res.status_code in (403, 429, 999):
                    logger.warning(
                        "SEEK (%s) diblokir/rate-limited (HTTP %s) untuk %s.",
                        cfg["country_code"],
                        res.status_code,
                        target_url,
                    )
                    return []
                res.raise_for_status()
                html_text = res.text
        except httpx.HTTPError as exc_err:
            logger.warning(
                "Gagal mengambil data SEEK (%s): %s", cfg["country_code"], exc_err
            )
            return []

        soup = BeautifulSoup(html_text, "html.parser")
        cards = soup.select(
            "article[data-automation='normalJob'], article[data-automation='premiumJob']"
        )
        if not cards:
            cards = soup.select("article")

        results: list[NormalizedJobItem] = []
        seen_urls: set[str] = set()

        for card in cards:
            title_el = card.select_one("a[data-automation='jobTitle']")
            if not title_el:
                continue

            company_el = card.select_one("a[data-automation='jobCompany']")
            loc_el = card.select_one("a[data-automation='jobLocation'], span[data-automation='jobLocation']")
            salary_el = card.select_one("span[data-automation='jobSalary']")
            snippet_el = card.select_one("span[data-automation='jobShortDescription']")
            date_el = card.select_one("span[data-automation='jobListingDate']")

            title = " ".join(title_el.get_text(" ", strip=True).split())
            company = (
                " ".join(company_el.get_text(" ", strip=True).split())
                if company_el
                else cfg["default_company_label"]
            )
            job_loc = (
                " ".join(loc_el.get_text(" ", strip=True).split())
                if loc_el
                else (location or cfg["brand"])
            )
            salary = (
                " ".join(salary_el.get_text(" ", strip=True).split())
                if salary_el
                else None
            )
            snippet = (
                " ".join(snippet_el.get_text(" ", strip=True).split())
                if snippet_el
                else ""
            )
            posted_at = (
                " ".join(date_el.get_text(" ", strip=True).split())
                if date_el
                else None
            )

            ext_id, canonical_url = cls._canonicalize_job_url(
                title_el.get("href") or "", cfg
            )
            if not canonical_url or canonical_url in seen_urls:
                continue
            seen_urls.add(canonical_url)

            combined = f"{title} {company} {job_loc} {snippet}".lower()
            if exc and any(bad in combined for bad in exc):
                continue

            is_remote = remote_only or any(
                w in combined for w in ("remote", "work from home", "wfh", "jarak jauh")
            )

            desc_parts = [f"{title} — {company} ({job_loc})."]
            if salary:
                desc_parts.append(f"Salary: {salary}.")
            if snippet:
                desc_parts.append(snippet)

            results.append(
                {
                    "external_id": (ext_id or canonical_url)[:250],
                    "title": title[:250],
                    "company": company[:250],
                    "location": job_loc[:250],
                    "country_code": cfg["country_code"],
                    "is_remote": is_remote,
                    "source_url": canonical_url,
                    "raw_description": " ".join(desc_parts),
                    "normalized_data": {
                        "provider": cfg["provider_key"],
                        "site_key": cfg["site_key"],
                        "currency": cfg["currency"],
                        "salary": salary,
                        "posted_at": posted_at,
                        "enrichment_status": "PENDING_URL_FETCH",
                    },
                }
            )
            if len(results) >= limit:
                break

        return results

    @classmethod
    def parse_job_detail(
        cls,
        html: str,
        source_url: str,
        country: str | None = None,
    ) -> dict:
        """Parse halaman detail lowongan SEEK/JobStreet (ID, NZ, AU)."""
        cfg = (
            SEEK_COUNTRIES.get(country.lower())
            if country
            else resolve_country_by_url(source_url)
        ) or SEEK_COUNTRIES["nz"]

        soup = BeautifulSoup(html or "", "html.parser")
        ext_id, canonical_url = cls._canonicalize_job_url(source_url, cfg)

        title = ""
        company = ""
        location = None
        salary = None
        work_type = None
        raw_description = ""

        # 1. Coba atribut data-automation SEEK/JobStreet
        title_el = soup.select_one("h1[data-automation='job-detail-title']")
        company_el = soup.select_one("span[data-automation='advertiser-name']")
        loc_el = soup.select_one("span[data-automation='job-detail-location']")
        salary_el = soup.select_one("span[data-automation='job-detail-salary']")
        work_type_el = soup.select_one("span[data-automation='job-detail-work-type']")
        desc_el = soup.select_one("div[data-automation='jobAdDetails']")

        if title_el:
            title = title_el.get_text(" ", strip=True)
        if company_el:
            company = company_el.get_text(" ", strip=True)
        if loc_el:
            location = loc_el.get_text(" ", strip=True)
        if salary_el:
            salary = salary_el.get_text(" ", strip=True)
        if work_type_el:
            work_type = work_type_el.get_text(" ", strip=True)
        if desc_el:
            for li in desc_el.find_all("li"):
                txt = " ".join(li.get_text(" ", strip=True).split())
                if txt:
                    li.clear()
                    li.string = f"- {txt}"
            lines = [
                " ".join(ln.split())
                for ln in desc_el.get_text(separator="\n").splitlines()
            ]
            raw_description = "\n".join(ln for ln in lines if ln).strip()

        # 2. Fallback ke Schema.org JSON-LD jika elemen HTML tidak lengkap
        if not raw_description:
            for script in soup.find_all("script", type="application/ld+json"):
                try:
                    data = json.loads(script.string or "{}")
                    if isinstance(data, list):
                        data = next(
                            (d for d in data if d.get("@type") == "JobPosting"), {}
                        )
                    if data.get("@type") == "JobPosting":
                        title = title or (data.get("title") or "")
                        org = data.get("hiringOrganization") or {}
                        company = company or (
                            org.get("name") if isinstance(org, dict) else str(org)
                        )
                        desc_html = data.get("description") or ""
                        raw_description = BeautifulSoup(
                            desc_html, "html.parser"
                        ).get_text(separator="\n", strip=True)
                        break
                except Exception:
                    continue

        combined = f"{raw_description} {work_type or ''} {location or ''}".lower()

        return {
            "external_id": ext_id,
            "title": title,
            "company": company,
            "location": location,
            "country_code": cfg["country_code"],
            "is_remote": any(
                w in combined for w in ("remote", "work from home", "wfh", "jarak jauh")
            ),
            "source_url": canonical_url,
            "raw_description": raw_description,
            "normalized_data": {
                "provider": cfg["provider_key"],
                "site_key": cfg["site_key"],
                "currency": cfg["currency"],
                "salary": salary,
                "employment_type": work_type,
                "enrichment_status": (
                    "ENRICHED" if len(raw_description) >= 200 else "FALLBACK_HEADLINE"
                ),
            },
        }