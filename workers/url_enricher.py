import asyncio
import logging
import random
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.core.database import AsyncSessionLocal
from app.models import JobListing
from integrations.directories import LinkedInGuestAdapter, SingleJobUrlParser, SeekAdapter, BrowserFetcher, CloudflareChallengeError, is_cloudflare_challenge

logger = logging.getLogger(__name__)

BATCH_SIZE = 5
MAX_ATTEMPTS = 2
MIN_DESCRIPTION_LENGTH = 200

DEFAULT_JITTER_SECONDS = (2.0, 5.0)
LINKEDIN_JITTER_SECONDS = (10.0, 25.0)
LINKEDIN_MAX_PER_BATCH = 2
LINKEDIN_COOLDOWN_SECONDS = 1800  # 30 menit

BROWSER_FALLBACK_ENABLED = True
BROWSER_MAX_PER_BATCH = 2

# State cooldown di memori worker (per domain)
_domain_cooldown_until: dict[str, datetime] = {}


def _is_linkedin_domain(domain: str) -> bool:
    return "linkedin.com" in domain.lower()


def _is_rate_limit_error(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None:
        return exc.response.status_code in {429, 999}
    msg = str(exc)
    return "429" in msg or "999" in msg or "Too Many Requests" in msg


def _is_domain_cooling_down(domain: str) -> tuple[bool, int]:
    key = "linkedin.com" if _is_linkedin_domain(domain) else domain
    until = _domain_cooldown_until.get(key)
    if not until:
        return False, 0
    now = datetime.now(timezone.utc)
    if until > now:
        return True, int((until - now).total_seconds())
    _domain_cooldown_until.pop(key, None)
    return False, 0

def _activate_domain_cooldown(domain: str, seconds: int = LINKEDIN_COOLDOWN_SECONDS) -> None:
    key = "linkedin.com" if _is_linkedin_domain(domain) else domain
    _domain_cooldown_until[key] = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    logger.warning(
        "Domain '%s' terkena rate limit. Cooldown diaktifkan selama %s menit.",
        key,
        max(1, seconds // 60),
    )

async def _resolve_final_url(url: str) -> str:
    """Mengikuti redirect (mis. tracking link SendGrid SEEK) untuk mendapatkan URL tujuan."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        async with httpx.AsyncClient(
            timeout=15.0, headers=headers, follow_redirects=True
        ) as client:
            res = await client.head(url)
            if res.status_code >= 400:
                res = await client.get(url)
            return str(res.url)
    except Exception:
        return url

async def _fetch_linkedin_detail(url: str) -> dict:
    """Mengambil halaman guest LinkedIn lalu mem-parse lewat LinkedInGuestAdapter."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    async with httpx.AsyncClient(
        timeout=20.0, headers=headers, follow_redirects=True
    ) as client:
        res = await client.get(url)
        res.raise_for_status()
        return LinkedInGuestAdapter.parse_job_detail(
            html=res.text,
            source_url=url,
        )

def _parse_html_by_domain(html: str, target_url: str, is_linkedin: bool) -> dict:
    if is_linkedin:
        return LinkedInGuestAdapter.parse_job_detail(html=html, source_url=target_url)
    if any(dom in target_url.lower() for dom in ("seek.co.nz", "seek.com.au", "jobstreet.com")):
        return SeekAdapter.parse_job_detail(html=html, source_url=target_url)
    # Fallback umum dari HTML yang sudah dirender browser
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()
    text = "\n".join(
        " ".join(ln.split())
        for ln in soup.get_text(separator="\n").splitlines()
        if ln.strip()
    )
    return {"raw_description": text, "normalized_data": {}}

async def run_enrichment_batch(batch_size: int = BATCH_SIZE) -> dict[str, int]:
    """
    Mengambil batch kecil job_listings berstatus PENDING_URL_FETCH,
    mengekstrak deskripsi lengkap via SingleJobUrlParser, lalu menyimpan hasilnya.
    """
    stats = {
        "fetched": 0,
        "enriched": 0,
        "retried": 0,
        "fallback": 0,
        "skipped_cooldown": 0,
    }

    async with AsyncSessionLocal() as db:
        stmt = (
            select(JobListing)
            .where(
                JobListing.source_url.is_not(None),
                JobListing.normalized_data["enrichment_status"].astext == "PENDING_URL_FETCH",
            )
            .order_by(JobListing.discovered_at.asc())
            .limit(batch_size * 2)  # Ambil lebih sedikit cadangan jika ada domain cooldown
        )
        jobs = (await db.execute(stmt)).scalars().all()
        stats["fetched"] = len(jobs)

        if not jobs:
            return stats

        processed_count = 0
        linkedin_count = 0
        seen_domains: set[str] = set()

        for job in jobs:
            browser_count = 0
            if processed_count >= batch_size:
                break

            meta = dict(job.normalized_data or {})
            attempts = int(meta.get("enrichment_attempts", 0))
            target_url = (job.source_url or "").strip()

            if not target_url:
                meta["enrichment_status"] = "FALLBACK_HEADLINE"
                job.normalized_data = meta
                flag_modified(job, "normalized_data")
                stats["fallback"] += 1
                processed_count += 1
                continue

            domain = urlparse(target_url).netloc.lower()
            is_linkedin = _is_linkedin_domain(domain)

            # 1. Lewati jika domain sedang dalam masa cooldown
            cooling, remaining_sec = _is_domain_cooling_down(domain)
            if cooling:
                stats["skipped_cooldown"] += 1
                logger.debug(
                    "Melewati job %s (%s) — domain sedang cooldown (%ss tersisa).",
                    job.id,
                    domain,
                    remaining_sec,
                )
                continue

            # 2. Batasi jumlah URL LinkedIn per siklus
            if is_linkedin and linkedin_count >= LINKEDIN_MAX_PER_BATCH:
                stats["skipped_cooldown"] += 1
                continue

            # 3. Terapkan jeda acak lebih panjang khusus LinkedIn
            if processed_count > 0 or domain in seen_domains:
                jitter = LINKEDIN_JITTER_SECONDS if is_linkedin else DEFAULT_JITTER_SECONDS
                await asyncio.sleep(random.uniform(*jitter))

            seen_domains.add(domain)
            processed_count += 1
            if is_linkedin:
                linkedin_count += 1

            try:
                if meta.get("is_tracking_redirect"):
                    final_url = await _resolve_final_url(target_url)
                    if final_url and final_url != target_url:
                        target_url = final_url
                        job.source_url = final_url.split("?")[0]
                        meta["is_tracking_redirect"] = False

                if is_linkedin:
                    parsed = await _fetch_linkedin_detail(target_url)
                else:
                    parsed = await SingleJobUrlParser.parse_url(target_url)
                desc = (parsed.get("raw_description") or "").strip()

                if len(desc) >= MIN_DESCRIPTION_LENGTH:
                    if is_cloudflare_challenge(desc):
                        raise CloudflareChallengeError("Cloudflare challenge detected")
                    job.raw_description = desc
                    if parsed.get("location") and not job.location:
                        job.location = parsed["location"]
                    if parsed.get("country_code") and not job.country_code:
                        job.country_code = parsed["country_code"]
                    if parsed.get("is_remote"):
                        job.is_remote = True

                    # Salin metadata terstruktur LinkedIn tanpa menimpa provider/digest_message_id
                    parsed_meta = parsed.get("normalized_data") or {}
                    for key in (
                        "employment_type",
                        "seniority_level",
                        "job_function",
                        "industries",
                    ):
                        if parsed_meta.get(key) and not meta.get(key):
                            meta[key] = parsed_meta[key]

                    meta["enrichment_status"] = "ENRICHED"
                    meta["enrichment_attempts"] = attempts + 1
                    stats["enriched"] += 1
                    logger.info("Enriched job %s (%s)", job.id, job.title[:50])
                else:
                    raise ValueError(
                        f"Deskripsi terlalu pendek ({len(desc)} karakter) — kemungkinan login wall."
                    )
                desc = (parsed.get("raw_description") or "").strip()

                if len(desc) >= MIN_DESCRIPTION_LENGTH:
                    job.raw_description = desc
                    if parsed.get("location") and not job.location:
                        job.location = parsed["location"]
                    if parsed.get("country_code") and not job.country_code:
                        job.country_code = parsed["country_code"]
                    if parsed.get("is_remote"):
                        job.is_remote = True

                    meta["enrichment_status"] = "ENRICHED"
                    meta["enrichment_attempts"] = attempts + 1
                    stats["enriched"] += 1
                    logger.info("Enriched job %s (%s)", job.id, job.title[:50])
                else:
                    raise ValueError(
                        f"Deskripsi terlalu pendek ({len(desc)} karakter) — kemungkinan login wall."
                    )

            except Exception as exc:
                if is_linkedin and _is_rate_limit_error(exc):
                    _activate_domain_cooldown(domain, LINKEDIN_COOLDOWN_SECONDS)
                    # Jangan tambah attempts saat kena 429/999 agar bisa dicoba lagi setelah cooldown
                    meta["last_enrichment_error"] = str(exc)[:300]
                    stats["retried"] += 1
                else:
                    attempts += 1
                    meta["enrichment_attempts"] = attempts
                    meta["last_enrichment_error"] = str(exc)[:300]

                    if attempts >= MAX_ATTEMPTS:
                        # Upaya terakhir: headless browser (hanya jika kuota batch masih tersedia)
                        if (
                            BROWSER_FALLBACK_ENABLED
                            and browser_count < BROWSER_MAX_PER_BATCH
                            and target_url
                        ):
                            browser_count += 1
                            try:
                                logger.info(
                                    "Mencoba headless browser fallback untuk job %s (%s)",
                                    job.id,
                                    target_url,
                                )
                                rendered_html = await BrowserFetcher(target_url)
                                if is_cloudflare_challenge(rendered_html):
                                    raise CloudflareChallengeError("Cloudflare challenge detected")

                                parsed_b = _parse_html_by_domain(rendered_html, target_url, is_linkedin)
                                desc_b = (parsed_b.get("raw_description") or "").strip()

                                if len(desc_b) >= MIN_DESCRIPTION_LENGTH and not is_cloudflare_challenge(desc_b):
                                    job.raw_description = desc_b
                                    if parsed_b.get("location") and not job.location:
                                        job.location = parsed_b["location"]
                                    if parsed_b.get("country_code") and not job.country_code:
                                        job.country_code = parsed_b["country_code"]
                                    if parsed_b.get("is_remote"):
                                        job.is_remote = True

                                    meta["enrichment_status"] = "ENRICHED"
                                    meta["enriched_via"] = "headless_browser"
                                    stats["enriched"] += 1
                                    job.normalized_data = meta
                                    flag_modified(job, "normalized_data")
                                    continue
                            except CloudflareChallengeError as cf_exc:
                                # Langsung fallback tanpa menimpa job.raw_description + cooldown domain
                                _activate_domain_cooldown(domain, LINKEDIN_COOLDOWN_SECONDS)
                                meta["fallback_reason"] = "cloudflare_challenge"
                                meta["last_browser_error"] = str(cf_exc)
                                logger.warning(
                                    "Cloudflare challenge untuk job %s (%s) — mempertahankan deskripsi awal.",
                                    job.id,
                                    domain,
                                )
                            except Exception as b_exc:
                                meta["last_browser_error"] = str(b_exc)[:300]
                                logger.warning(
                                    "Headless browser fallback gagal untuk job %s: %s",
                                    job.id,
                                    b_exc,
                                )
                        meta["enrichment_status"] = "FALLBACK_HEADLINE"
                        stats["fallback"] += 1
                        logger.warning(
                            "Job %s mencapai batas percobaan (%s), fallback ke headline: %s",
                            job.id,
                            attempts,
                            exc,
                        )
                    else:
                        stats["retried"] += 1
                        logger.info(
                            "Job %s gagal enrich (percobaan %s/%s): %s",
                            job.id,
                            attempts,
                            MAX_ATTEMPTS,
                            exc,
                        )

            job.normalized_data = meta
            flag_modified(job, "normalized_data")

        await db.commit()

    return stats