import re
import httpx

from app.core.filters import clean_plain_text, extract_clean_job_text
from ..schema import NormalizedJobItem
from .base import BaseUrlHandler

_UUID_RE = re.compile(
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
    re.IGNORECASE,
)

# Pemetaan kode munisipalitas utama Finlandia (Statistics Finland / Työmarkkinatori)
_MUNICIPALITY_CODES: dict[str, str] = {
    "091": "Helsinki",
    "049": "Espoo",
    "092": "Vantaa",
    "837": "Tampere",
    "853": "Turku",
    "564": "Oulu",
    "286": "Kouvola",
    "179": "Jyväskylä",
    "297": "Kuopio",
    "398": "Lahti",
    "609": "Pori",
    "167": "Joensuu",
    "405": "Lappeenranta",
    "905": "Vaasa",
    "698": "Rovaniemi",
}

_WORK_TIME_MAP: dict[str, str] = {
    "01": "Full-time",
    "02": "Part-time",
}

_WAGE_PRINCIPLE_MAP: dict[str, str] = {
    "0101": "Monthly salary",
    "0102": "Hourly wage",
}


def _pick_localized(val, preferred: tuple[str, ...] = ("en", "fi", "sv")) -> str:
    """Ambil string dari field polos maupun objek multilokalisasi API Työmarkkinatori."""
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict):
        values = val.get("values") if isinstance(val.get("values"), dict) else val
        for lang in preferred:
            text = values.get(lang)
            if isinstance(text, str) and text.strip():
                return text.strip()
        for text in values.values():
            if isinstance(text, str) and text.strip():
                return text.strip()
    return ""


def _extract_esco_labels(items: list | None) -> list[str]:
    """Ambil prefLabel bahasa Inggris (fallback fi/sv) dari daftar okupasi/skill ESCO."""
    labels: list[str] = []
    if not isinstance(items, list):
        return labels
    for item in items:
        if not isinstance(item, dict):
            continue
        label = _pick_localized(item.get("prefLabel"))
        if label and label not in labels:
            labels.append(label)
    return labels


def _resolve_location(loc_data: dict, owner_data: dict) -> str:
    """Tentukan nama lokasi dari kode munisipalitas, workplaceName, atau officeName."""
    munis = loc_data.get("municipalities") or []
    resolved = [_MUNICIPALITY_CODES[str(code)] for code in munis if str(code) in _MUNICIPALITY_CODES]
    if resolved:
        return ", ".join(resolved)

    workplace = _pick_localized(loc_data.get("workplaceName"))
    if workplace:
        return workplace

    office_name = owner_data.get("officeName") or ""
    if "," in office_name:
        city_hint = office_name.rsplit(",", 1)[-1].strip()
        if city_hint:
            return city_hint

    return "Finland"


class TyomarkkinatoriUrlHandler(BaseUrlHandler):
    name = "tyomarkkinatori"
    API_BASE = "https://tyomarkkinatori.fi/api/jobposting-new/v1/public/jobpostings"

    @classmethod
    def matches(cls, url: str, domain: str) -> bool:
        return "tyomarkkinatori.fi" in domain and bool(_UUID_RE.search(url))

    @classmethod
    async def parse(
        cls,
        url: str,
        client: httpx.AsyncClient,
        headers: dict[str, str],
    ) -> NormalizedJobItem | None:
        match = _UUID_RE.search(url)
        if not match:
            return None

        job_id = match.group(1)
        api_url = f"{cls.API_BASE}/{job_id}"
        res = await client.get(api_url, headers={**headers, "Accept": "application/json"})
        if res.status_code != 200:
            return None

        data = res.json()
        if not isinstance(data, dict):
            return None

        application = data.get("application") or {}
        client_info = data.get("client") or {}
        loc_data = data.get("location") or {}
        metadata = data.get("metadata") or {}
        owner = data.get("owner") or {}
        position = data.get("position") or {}
        recruiter = data.get("recruiter") or {}

        title = _pick_localized(position.get("title")) or "Imported Job"
        company = (
            _pick_localized(owner.get("company"))
            or (owner.get("officeName") or "").strip()
            or "Employer in Finland"
        )
        location = _resolve_location(loc_data, owner)

        content_type = str(data.get("descriptionsContentType") or "").lower()
        raw_desc = _pick_localized(position.get("jobDescription"))
        if content_type == "markdown":
            description = clean_plain_text(raw_desc)[:12000]
        else:
            description = extract_clean_job_text(raw_desc)[:12000]

        marketing_raw = _pick_localized(position.get("marketingDescription"))
        company_overview = (
            clean_plain_text(marketing_raw)[:2000] if marketing_raw else None
        )

        # Kontak rekruter hanya diambil jika ditandai contactInfoVisible = True
        recruiter_contacts: list[dict[str, str]] = []
        if recruiter.get("contactInfoVisible"):
            for c in recruiter.get("contacts") or []:
                if not isinstance(c, dict):
                    continue
                full_name = " ".join(
                    part for part in [c.get("firstName"), c.get("lastName")] if part
                ).strip()
                email = (c.get("email") or "").strip()
                if full_name or email:
                    recruiter_contacts.append({"name": full_name, "email": email})

        work_time_code = str(position.get("workTime") or "")
        wage_code = str(position.get("wagePrinciple") or "")
        apply_url = _pick_localized(application.get("url")) or None

        occupations = _extract_esco_labels(position.get("occupations"))
        skills = _extract_esco_labels(position.get("skills"))

        combined = f"{title} {description[:500]}".lower()

        return {
            "external_id": str(metadata.get("externalId") or job_id),
            "title": title[:250],
            "company": company[:250],
            "location": location[:250],
            "country_code": "FI",
            "is_remote": "remote" in combined,
            "source_url": url,
            "raw_description": description or title,
            "posted_at": application.get("published") or metadata.get("created"),
            "normalized_data": {
                "provider": "tyomarkkinatori.fi",
                "import_method": "public_json_api",
                "api_url": api_url,
                "enrichment_status": (
                    "ENRICHED" if len(description) >= 120 else "THIN_CONTENT"
                ),
                # Jalur lamar & deadline
                "apply_url": apply_url,
                "expire_date": application.get("expires"),
                "open_positions": application.get("openPositions"),
                # Sinyal internasional & bahasa
                "extra_visibility": application.get("extraVisibility") or [],
                "listing_languages": data.get("languages") or [],
                "working_languages": position.get("workLanguages") or [],
                # Syarat praktis & tipe kerja
                "driving_licenses": position.get("drivingLicenses") or [],
                "requires_travelling": bool(loc_data.get("requiresTravelling", False)),
                "criminal_record_verification": position.get("criminalRecordVerification") or [],
                "permit_cards": position.get("permitCards") or [],
                "employment_relationship": position.get("employmentRelationship"),
                "continuity_of_work": position.get("continuityOfWork") or [],
                "work_time": _WORK_TIME_MAP.get(work_time_code, work_time_code or None),
                "wage_principle": _WAGE_PRINCIPLE_MAP.get(wage_code, wage_code or None),
                # Taksonomi ESCO untuk matching Fase 3
                "occupations": occupations,
                "skills": skills,
                # Konteks perusahaan & rekruter
                "business_id": owner.get("businessId"),
                "employer_type": owner.get("employerType"),
                "industry_code": owner.get("industryCode"),
                "office_name": owner.get("officeName"),
                "company_visible": bool(client_info.get("companyVisible", True)),
                "company_overview": company_overview,
                "recruiter_contacts": recruiter_contacts,
                # Pelacakan pembaruan
                "municipality_codes": loc_data.get("municipalities") or [],
                "last_modified": metadata.get("lastModified"),
                "job_status_code": metadata.get("status"),
            },
        }