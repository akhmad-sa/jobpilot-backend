import re
from bs4 import BeautifulSoup, Tag

BLOCK_TAGS = (
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "li", "main", "ol", "p", "pre", "section", "table", "tr", "ul",
)


def _find_innermost_main(soup: BeautifulSoup) -> Tag | None:
    """Ambil tag <main> terdalam jika halaman memiliki nested <main>."""
    mains = soup.find_all("main")
    if not mains:
        return None
    return next((m for m in reversed(mains) if not m.find("main")), mains[-1])


def select_content_root(soup: BeautifulSoup) -> Tag | BeautifulSoup:
    """Prioritaskan kontainer konten utama: <article>, innermost <main>, [role='main'], lalu <body>."""
    article = soup.find("article")
    if article and len(article.get_text(strip=True)) >= 120:
        return article

    inner_main = _find_innermost_main(soup)
    if inner_main and len(inner_main.get_text(strip=True)) >= 80:
        return inner_main

    role_main = soup.select_one("[role='main']")
    if role_main and len(role_main.get_text(strip=True)) >= 80:
        return role_main

    return soup.body or soup


def extract_structured_text(root: Tag | BeautifulSoup) -> str:
    """Ubah DOM menjadi teks berbaris bersih tanpa menyatukan seluruh paragraf."""
    for br in root.find_all("br"):
        br.replace_with("\n")

    for li in root.find_all("li"):
        text = li.get_text(" ", strip=True)
        if text and not text.startswith(("-", "•", "*")):
            li.insert_before("\n- ")

    for tag in root.find_all(BLOCK_TAGS):
        if tag.name != "li":
            tag.insert_before("\n")
            tag.insert_after("\n")

    raw_text = root.get_text(separator=" ")
    # Rapikan spasi di dalam tiap baris tanpa menghilangkan pemisah '\n'
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in raw_text.splitlines()]
    return "\n".join(lines)