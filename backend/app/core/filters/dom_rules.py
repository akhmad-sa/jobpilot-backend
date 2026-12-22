from bs4 import BeautifulSoup, Comment

# Tag HTML yang hampir selalu berupa skrip, gaya, navigasi, atau kontrol UI
REMOVE_TAGS = (
    "script",
    "style",
    "noscript",
    "head",
    "meta",
    "link",
    "svg",
    "iframe",
    "header",
    "footer",
    "nav",
    "aside",
    "form",
    "button",
    "select",
    "input",
    "textarea",
)

# Selector CSS umum untuk menyaring noise UI lintas situs lowongan
REMOVE_SELECTORS = (
    ".d-print-none",
    ".print-hidden",
    ".visually-hidden",
    ".sr-only",
    ".skip-link",
    ".dropdown-menu",
    ".mobile-nav",
    ".header-toolbar",
    ".site-notification",
    ".breadcrumb",
    ".cookie-banner",
    "#Cookiebot",
    "[id*='cookie' i]",
    "[class*='cookie' i]",
    "[id*='CybotCookiebot' i]",
    "[aria-hidden='true']",
    "[hidden]",
    "[style*='display: none' i]",
    "[style*='display:none' i]",
    "[style*='visibility: hidden' i]",
    "[style*='visibility:hidden' i]",
)


def strip_noise_elements(soup: BeautifulSoup) -> BeautifulSoup:
    """Hapus komentar HTML, tag non-konten, dan elemen UI/tersembunyi dari DOM."""
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        comment.extract()

    for tag in soup.find_all(REMOVE_TAGS):
        tag.decompose()

    for selector in REMOVE_SELECTORS:
        for el in soup.select(selector):
            # Hindari error jika elemen sudah terhapus bersama induknya
            if el.attrs is not None:
                el.decompose()

    return soup