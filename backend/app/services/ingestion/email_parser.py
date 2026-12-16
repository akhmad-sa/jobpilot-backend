import re
from integrations.directories import NormalizedJobItem


def parse_email_to_job_item(
    msg: dict,
    source_type: str,
    include_keywords: list[str],
    exclude_keywords: list[str],
    strict_label_only: bool = False,
) -> NormalizedJobItem | None:
    subject = msg.get("subject", "")
    sender = msg.get("sender", "")
    clean_body = msg.get("clean_body", "")
    matched_labels = msg.get("matched_labels", [])

    combined = f"{subject} {clean_body[:400]}".lower()

    if any(bad in combined for bad in exclude_keywords):
        return None

    if not (strict_label_only and bool(matched_labels)):
        if include_keywords and not any(kw in combined for kw in include_keywords):
            return None

    title = subject.strip()[:250] or "Tech / Professional Role"
    company_match = re.search(r"(?:at|@|-)\s+([A-Za-z0-9\s.&]+)", subject)
    company = (
        company_match.group(1).strip()[:200]
        if company_match
        else (sender.split("<")[0].strip() or "Unknown Company")
    )
    url_match = re.search(r"https?://[^\s<>\"']+", clean_body)
    is_remote = "remote" in combined or any("remote" in lbl.lower() for lbl in matched_labels)

    return {
        "external_id": msg.get("external_id"),
        "title": title,
        "company": company,
        "location": "Remote" if is_remote else None,
        "country_code": None,
        "is_remote": is_remote,
        "source_url": url_match.group(0) if url_match else None,
        "raw_description": clean_body or subject,
        "normalized_data": {
            "provider": source_type,
            "sender": sender,
            "user_labels": matched_labels,
        },
    }