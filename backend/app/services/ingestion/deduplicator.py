import hashlib


def compute_dedup_hash(company: str, title: str, snippet: str) -> str:
    normalized = f"{company.strip().lower()}|{title.strip().lower()}|{snippet[:120].strip().lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()