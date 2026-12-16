from bs4 import BeautifulSoup


def clean_html(raw_text: str) -> str:
    soup = BeautifulSoup(raw_text or "", "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return " ".join(soup.get_text(separator=" ").split())