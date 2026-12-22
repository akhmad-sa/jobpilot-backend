from collections.abc import Iterable

# Default global untuk filtrasi relevansi email / lowongan
DEFAULT_INCLUDE_KEYWORDS: list[str] = [
    "job",
    "hiring",
    "vacancy",
    "role",
    "lowongan",
    "karir",
    "career",
]

DEFAULT_EXCLUDE_KEYWORDS: list[str] = [
    "unsubscribe",
    "receipt",
    "invoice",
    "password reset",
    "otp",
    "verification code",
    "thank you for applying",
    "update on your application",
    "application received",
    "application status",
    "interview schedule",
    "interview invitation",
    "interview confirmation",
    "interview feedback",
    "hired near you",
    "open to work",
]


def normalize_keywords(keywords: Iterable[str] | None) -> list[str]:
    """Rapikan daftar keyword: strip spasi, lowercase, buang kosong & duplikat."""
    if not keywords:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for kw in keywords:
        item = kw.strip().lower()
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


def matches_keyword_rules(
    text: str,
    include_keywords: Iterable[str] | None = None,
    exclude_keywords: Iterable[str] | None = None,
    matched_labels: Iterable[str] | None = None,
    strict_label_only: bool = False,
) -> bool:
    """Evaluasi apakah teks lolos aturan exclude & include keyword."""
    haystack = (text or "").lower()
    inc = normalize_keywords(include_keywords)
    exc = normalize_keywords(exclude_keywords)

    # Exclude selalu diprioritaskan agar email transaksional/spam tetap terbuang
    if exc and any(bad in haystack for bad in exc):
        return False

    # Jika strict_label_only aktif dan email cocok label pantauan, lewati cek include
    if strict_label_only and bool(list(matched_labels or [])):
        return True

    if inc and not any(kw in haystack for kw in inc):
        return False

    return True