from bs4 import BeautifulSoup
from .content_extractor import extract_structured_text, select_content_root
from .dom_rules import strip_noise_elements
from .keyword_rules import (
    DEFAULT_EXCLUDE_KEYWORDS,
    DEFAULT_INCLUDE_KEYWORDS,
    matches_keyword_rules,
    normalize_keywords,
)
from .text_rules import sanitize_text


def extract_clean_job_text(raw_html: str) -> str:
    """Pipeline lengkap: bersihkan DOM -> isolasi kontainer utama -> ekstrak & sanitasi teks."""
    if not raw_html:
        return ""

    # Jika input sudah berupa plain text tanpa tag HTML, langsung sanitasi teksnya
    if "<" not in raw_html or ">" not in raw_html:
        return sanitize_text(raw_html)

    soup = BeautifulSoup(raw_html, "html.parser")
    strip_noise_elements(soup)
    root = select_content_root(soup)
    structured = extract_structured_text(root)
    return sanitize_text(structured)


def clean_plain_text(raw_text: str) -> str:
    """Sanitasi teks polos tanpa parsing ulang DOM HTML."""
    return sanitize_text(raw_text)


__all__ = [
    "extract_clean_job_text",
    "clean_plain_text",
    "strip_noise_elements",
    "select_content_root",
    "extract_structured_text",
    "sanitize_text",
    "DEFAULT_INCLUDE_KEYWORDS",
    "DEFAULT_EXCLUDE_KEYWORDS",
    "normalize_keywords",
    "matches_keyword_rules",
]