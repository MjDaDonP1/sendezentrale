# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
TikTok-Adapter — lädt Videos über die TikTok Content Posting API hoch
(Direct Post, FILE_UPLOAD).

Benötigt in config.json:
{
  "tiktok": {
    "access_token": "USER_ACCESS_TOKEN"   // mit Scope video.publish
  }
}

Hinweis: TikTok verlangt eine registrierte Developer-App, die den
"Content Posting API"-Zugang beantragt hat. Solange die App im Sandbox-Modus
ist, landen Posts nur als privater Entwurf. Details in SETUP.md.
"""
from pathlib import Path

import requests

API = "https://open.tiktokapis.com/v2"


def is_configured(cfg: dict, platform: str) -> bool:
    return bool(cfg.get("tiktok", {}).get("access_token"))


def readiness(cfg: dict, platform: str) -> dict:
    return {"bereit": False, "hinweise": [],
            "fehlt": ["TikTok ist in Vorbereitung — wird nach der TikTok-App-Prüfung freigeschaltet"]}


def post(cfg, platform, media_path, title, caption):
    if media_path is None:
        return {"ok": False, "message": "TikTok braucht eine Videodatei."}

    token = cfg["tiktok"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    size = Path(media_path).stat().st_size

    init = requests.post(
        f"{API}/post/publish/video/init/",
        headers={**headers, "Content-Type": "application/json"},
        json={
            "post_info": {
                "title": f"{title} {caption}".strip()[:2200],
                "privacy_level": "SELF_ONLY",  # Sandbox erlaubt nur privat;
                # nach App-Freigabe auf "PUBLIC_TO_EVERYONE" ändern
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": size,
                "total_chunk_count": 1,
            },
        },
        timeout=60,
    ).json()

    if init.get("error", {}).get("code") not in (None, "ok"):
        return {"ok": False, "message": init["error"].get("message", "TikTok-Fehler")}

    upload_url = init["data"]["upload_url"]
    with open(media_path, "rb") as f:
        up = requests.put(
            upload_url,
            headers={
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes 0-{size - 1}/{size}",
            },
            data=f,
            timeout=600,
        )
    if up.status_code not in (200, 201):
        return {"ok": False, "message": f"Upload fehlgeschlagen (HTTP {up.status_code})."}

    return {
        "ok": True,
        "message": "Hochgeladen — Verarbeitung läuft in der TikTok-App.",
        "url": None,
    }
