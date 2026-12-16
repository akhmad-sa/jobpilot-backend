import html
import warnings
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)


def clean_html(raw_text: str | None) -> str:
    text = (raw_text or "").strip()
    if not text:
        return ""

    # Jika tidak mengandung tag HTML, langsung unescape entitas & rapikan spasi
    if "<" not in text or ">" not in text:
        return " ".join(html.unescape(text).split())

    soup = BeautifulSoup(text, "html.parser")
    for tag in soup(["script", "style", "head", "meta", "noscript"]):
        tag.decompose()

    cleaned = soup.get_text(separator=" ")
    return " ".join(html.unescape(cleaned).split())