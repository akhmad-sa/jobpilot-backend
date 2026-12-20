from typing import TypedDict


class SeekCountryConfig(TypedDict):
    country_code: str
    provider_key: str
    brand: str
    base_url: str
    job_detail_hosts: tuple[str, ...]
    email_domains: tuple[str, ...]
    currency: str
    accept_language: str
    site_key: str
    default_company_label: str


SEEK_COUNTRIES: dict[str, SeekCountryConfig] = {
    "id": {
        "country_code": "ID",
        "provider_key": "jobstreet_id",
        "brand": "JobStreet Indonesia",
        "base_url": "https://id.jobstreet.com",
        "job_detail_hosts": ("id.jobstreet.com", "jobstreet.co.id"),
        "email_domains": ("jobstreet.com", "jobstreet.co.id"),
        "currency": "IDR",
        "accept_language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
        "site_key": "ID-Main",
        "default_company_label": "Company on JobStreet",
    },
    "nz": {
        "country_code": "NZ",
        "provider_key": "seek_nz",
        "brand": "SEEK New Zealand",
        "base_url": "https://www.seek.co.nz",
        "job_detail_hosts": ("seek.co.nz", "www.seek.co.nz"),
        "email_domains": ("seek.co.nz", "url.s.seek.co.nz"),
        "currency": "NZD",
        "accept_language": "en-NZ,en;q=0.9",
        "site_key": "NZ-Main",
        "default_company_label": "Company on SEEK NZ",
    },
    "au": {
        "country_code": "AU",
        "provider_key": "seek_au",
        "brand": "SEEK Australia",
        "base_url": "https://www.seek.com.au",
        "job_detail_hosts": ("seek.com.au", "www.seek.com.au"),
        "email_domains": ("seek.com.au", "url.s.seek.com.au"),
        "currency": "AUD",
        "accept_language": "en-AU,en;q=0.9",
        "site_key": "AU-Main",
        "default_company_label": "Company on SEEK AU",
    },
}


def resolve_country_by_url(url: str) -> SeekCountryConfig | None:
    """Mencocokkan konfigurasi negara SEEK berdasarkan hostname URL."""
    u = (url or "").lower()
    for cfg in SEEK_COUNTRIES.values():
        if any(host in u for host in cfg["job_detail_hosts"]):
            return cfg
        if any(dom in u for dom in cfg["email_domains"]):
            return cfg
    return None