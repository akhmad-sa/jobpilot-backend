import httpx
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

class GmailFetcherService:
    @staticmethod
    async def fetch_messages(
        access_token: str,
        watch_labels: list[str] | None = None,
        include_keywords: list[str] | None = None,
        max_results: int = 15,
    ) -> list[dict]:
        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=20.0) as client:
            if watch_labels:
                label_q = " OR ".join(f'label:"{lbl}"' for lbl in watch_labels if lbl.strip())
                query = f"({label_q}) newer_than:14d"
            else:
                kw_list = (include_keywords or ["job", "hiring", "lowongan", "career"])[:8]
                kw_q = " OR ".join(f'"{kw}"' for kw in kw_list)
                query = f"({kw_q}) newer_than:7d"

            list_res = await client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                headers=headers,
                params={"q": query, "maxResults": max_results},
            )
            list_res.raise_for_status()
            messages = list_res.json().get("messages", [])

            labels_res = await client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/labels",
                headers=headers,
            )
            id_to_name = {l["id"]: l["name"] for l in labels_res.json().get("labels", [])}

            results = []
            for item in messages:
                msg_res = await client.get(
                    f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}",
                    headers=headers,
                    params={"format": "full"},
                )
                if msg_res.status_code != 200:
                    continue
                data = msg_res.json()
                msg_headers = {h["name"].lower(): h["value"] for h in data.get("payload", {}).get("headers", [])}
                msg_label_names = [id_to_name.get(lid, lid) for lid in data.get("labelIds", [])]
                matched = [n for n in msg_label_names if n in (watch_labels or [])]

                # Di dalam loop parsing pesan:
                raw_date = msg_headers.get("date")
                email_received_at = None
                if raw_date:
                    try:
                        email_received_at = parsedate_to_datetime(raw_date).astimezone(timezone.utc)
                    except Exception:
                        pass
                if not email_received_at and data.get("internalDate"):
                    email_received_at = datetime.fromtimestamp(int(data["internalDate"]) / 1000, tz=timezone.utc)

                results.append({
                    "external_id": data["id"],
                    "subject": msg_headers.get("subject", "(Tanpa Subjek)"),
                    "sender": msg_headers.get("from", ""),
                    "body": data.get("snippet", ""),
                    "matched_labels": matched,
                    "email_received_at": email_received_at,
                })
            return results