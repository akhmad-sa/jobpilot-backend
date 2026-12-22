import warnings
from bs4 import MarkupResemblesLocatorWarning

from app.core.filters import clean_plain_text, extract_clean_job_text

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)


def clean_html(raw_text: str | None) -> str:
    """Bersihkan HTML/teks mentah lowongan menggunakan pipeline app.core.filters."""
    text = (raw_text or "").strip()
    if not text:
        return ""

    if "<" not in text or ">" not in text:
        return clean_plain_text(text)

    return extract_clean_job_text(text)