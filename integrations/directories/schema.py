from typing import TypedDict


class NormalizedJobItem(TypedDict):
    external_id: str | None
    title: str
    company: str
    location: str | None
    country_code: str | None
    is_remote: bool
    source_url: str | None
    raw_description: str
    normalized_data: dict