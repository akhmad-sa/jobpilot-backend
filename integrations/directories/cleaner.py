import html
import warnings
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)


def clean_html(raw_text: str | None) -> str:
    text = (raw_text or "").strip()
    if not text:
        return ""

    # Unescape bertahap (maks 3x) untuk menangani HTML ter-escape ganda (&lt;p&gt;, &amp;quot;)
    for _ in range(3):
        unescaped = html.unescape(text)
        if unescaped == text:
            break
        text = unescaped

    if "<" not in text or ">" not in text:
        return " ".join(text.replace("\xa0", " ").split())

    soup = BeautifulSoup(text, "html.parser")
    for tag in soup(["script", "style", "head", "meta", "noscript"]):
        tag.decompose()

    return " ".join(soup.get_text(separator=" ").replace("\xa0", " ").split())