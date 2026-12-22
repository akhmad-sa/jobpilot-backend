import html
import re

# Baris pendek sisa tombol, aksesibilitas, atau navigasi UI (dicocokkan utuh / case-insensitive)
BOILERPLATE_EXACT = {
    "apply",
    "apply now",
    "apply for the job",
    "add to favourites",
    "add to favorites",
    "remove from favourites",
    "save job",
    "share",
    "print",
    "menu",
    "login",
    "log in",
    "sign in",
    "search",
    "close search",
    "skip to content",
    "skip to main content",
    "opens in a new tab",
    "report a job posting",
    "report an inappropriate job posting",
    "back to top",
    "show more",
    "show less",
}

# Pola regex untuk baris boilerplate dinamis
BOILERPLATE_PATTERNS = (
    re.compile(r"^(valitse kieli|välj språk|choose language)\b", re.IGNORECASE),
    re.compile(r"^opens in a new (window|tab)\.?$", re.IGNORECASE),
    re.compile(r"^[|\-–—•·*/\\]+$"),
)


def _is_boilerplate_line(line: str) -> bool:
    low = line.lower().strip(" :·|-•")
    if not low:
        return False
    if low in BOILERPLATE_EXACT:
        return True
    return any(pattern.search(low) for pattern in BOILERPLATE_PATTERNS)


def sanitize_text(raw_text: str) -> str:
    """Bersihkan entitas HTML, baris boilerplate UI, duplikat berurutan, dan spasi berlebih."""
    if not raw_text:
        return ""

    text = html.unescape(raw_text).replace("\xa0", " ")
    cleaned_lines: list[str] = []
    prev_non_empty: str | None = None

    for raw_line in text.splitlines():
        line = re.sub(r"[ \t\r\f\v]+", " ", raw_line).strip()

        if not line:
            # Sisakan maksimal satu baris kosong berurutan
            if cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
            continue

        if _is_boilerplate_line(line):
            continue

        # Hindari pengulangan baris identik berturut-turut (mis. heading/label dobel)
        if prev_non_empty and line.lower() == prev_non_empty.lower():
            continue

        cleaned_lines.append(line)
        prev_non_empty = line

    return "\n".join(cleaned_lines).strip()