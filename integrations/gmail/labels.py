import httpx


class GmailLabelService:
    @staticmethod
    async def list_user_labels(access_token: str) -> list[dict]:
        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/labels",
                headers=headers,
            )
            res.raise_for_status()
            labels = res.json().get("labels", [])
            return [
                {"id": lbl["id"], "name": lbl["name"], "type": lbl.get("type", "user")}
                for lbl in labels
                if lbl.get("type") == "user" or lbl["id"] in {"INBOX", "IMPORTANT"}
            ]