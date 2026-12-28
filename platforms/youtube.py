# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
YouTube-Adapter — lädt Videos (und Shorts) über die YouTube Data API v3 hoch.

Benötigt in config.json:
{
  "youtube": {
    "client_secret_file": "client_secret.json",   // aus der Google Cloud Console
    "token_file": "data/youtube_token.json",       // wird beim ersten Login erzeugt
    "privacy": "public",                           // public | unlisted | private
    "channel_id": "UC..."                          // optional: Kanalsperre
  }
}

Kanalsperre: Steht eine channel_id in der config.json, prüft der Adapter vor
JEDEM Upload, ob der angemeldete Kanal genau dieser ist. Bei einem anderen
Kanal wird nichts hochgeladen. Für diese Prüfung braucht der Login zusätzlich
das Leserecht (youtube.readonly); fehlt es im gespeicherten Token, öffnet sich
einmalig ein neuer Google-Login.

Shorts: Es gibt keinen eigenen Shorts-Endpunkt. Ein Video wird automatisch als
Short erkannt, wenn es hochformatig und max. 3 Minuten lang ist. Der Adapter
hängt zusätzlich #Shorts an den Titel, wenn die Plattform "youtube_shorts" ist.
"""
from pathlib import Path

SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READ = "https://www.googleapis.com/auth/youtube.readonly"

LOGIN_NEEDED = (
    "YouTube-Anmeldung nötig. Der Timer kann kein Login-Fenster öffnen — "
    "klicke in der Oberfläche bei YouTube einmal auf „Prüfen“ und melde dich an."
)


class LoginRequired(Exception):
    pass


def is_configured(cfg: dict, platform: str) -> bool:
    yt = cfg.get("youtube", {})
    secret = yt.get("client_secret_file")
    return bool(secret and Path(secret).exists())


def readiness(cfg: dict, platform: str) -> dict:
    yt = cfg.get("youtube", {})
    fehlt, hinweise = [], []
    secret = yt.get("client_secret_file")
    if not (secret and Path(secret).exists()):
        fehlt.append("client_secret.json hochladen (Zugänge → YouTube)")
    token_file = Path(yt.get("token_file", "data/youtube_token.json"))
    if not token_file.exists():
        fehlt.append("Einmal bei Google anmelden (Zugänge → YouTube → Bei Google anmelden)")
    elif yt.get("channel_id"):
        try:
            import json as _json
            scopes = _json.loads(token_file.read_text(encoding="utf-8")).get("scopes") or []
        except Exception:
            scopes = []
        if SCOPE_READ not in scopes:
            fehlt.append("Neu bei Google anmelden — die Kanalsperre braucht ein zusätzliches Leserecht "
                         "(Zugänge → YouTube → Bei Google anmelden)")
    if not yt.get("channel_id"):
        hinweise.append("Kanalsperre nicht aktiv — Kanal-ID in „Zugänge → YouTube“ eintragen")
    return {"bereit": not fehlt, "fehlt": fehlt, "hinweise": hinweise}


def _scopes(yt_cfg: dict) -> list:
    return [SCOPE_UPLOAD, SCOPE_READ] if yt_cfg.get("channel_id") else [SCOPE_UPLOAD]


def _get_service(yt_cfg: dict, interactive: bool = True):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    scopes = _scopes(yt_cfg)
    token_file = Path(yt_cfg.get("token_file", "data/youtube_token.json"))
    creds = None
    if token_file.exists():
        # Ohne scopes-Parameter laden: so sehen wir, welche Rechte der
        # gespeicherte Token WIRKLICH hat.
        creds = Credentials.from_authorized_user_file(str(token_file))
        if not set(scopes) <= set(creds.scopes or []):
            creds = None  # Rechte reichen nicht (z. B. Kanalsperre neu aktiviert)

    if creds and not creds.valid and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None  # z. B. nach 7 Tagen im Google-Status „Test“

    if not creds or not creds.valid:
        if not interactive:
            raise LoginRequired(LOGIN_NEEDED)
        flow = InstalledAppFlow.from_client_secrets_file(yt_cfg["client_secret_file"], scopes)
        # Öffnet ein Browserfenster zum Google-Login
        creds = flow.run_local_server(port=0)

    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def _channel_of(service) -> dict | None:
    resp = service.channels().list(part="id,snippet", mine=True).execute()
    items = resp.get("items") or []
    if not items:
        return None
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]}


def _check_channel(service, yt_cfg: dict) -> dict | None:
    """Gibt None zurück, wenn alles passt, sonst ein Fehler-Ergebnis."""
    expected = (yt_cfg.get("channel_id") or "").strip()
    if not expected:
        return None
    ch = _channel_of(service)
    if ch is None:
        return {"ok": False, "url": None,
                "message": "Kanalsperre: Mit diesem Google-Login ist kein YouTube-Kanal verbunden."}
    if ch["id"] != expected:
        return {
            "ok": False,
            "url": None,
            "message": (
                f"Kanalsperre: Angemeldet ist „{ch['title']}“ ({ch['id']}), erlaubt ist nur "
                f"{expected}. Nichts hochgeladen. Lösung: data/youtube_token.json löschen, "
                "neu anmelden und bei der Kontoauswahl den richtigen Kanal wählen."
            ),
        }
    return None


def verify(cfg: dict, platform: str) -> dict:
    yt_cfg = cfg["youtube"]
    try:
        service = _get_service(yt_cfg, cfg.get("_interactive", True))
    except LoginRequired as exc:
        return {"ok": False, "message": str(exc)}
    if not yt_cfg.get("channel_id"):
        return {
            "ok": True,
            "message": "Angemeldet. Hinweis: Keine Kanalsperre aktiv — trage channel_id "
            "in config.json ein, damit nur auf deinen Kanal gepostet wird.",
        }
    problem = _check_channel(service, yt_cfg)
    if problem:
        return {"ok": False, "message": problem["message"]}
    ch = _channel_of(service)
    return {"ok": True, "message": f"Verbunden mit Kanal „{ch['title']}“ — Kanalsperre aktiv."}


def post(cfg, platform, media_path, title, caption):
    if media_path is None:
        return {"ok": False, "message": "YouTube braucht eine Videodatei.", "url": None}

    from googleapiclient.http import MediaFileUpload

    yt_cfg = cfg["youtube"]
    try:
        service = _get_service(yt_cfg, cfg.get("_interactive", True))
    except LoginRequired as exc:
        return {"ok": False, "message": str(exc), "url": None}

    problem = _check_channel(service, yt_cfg)
    if problem:
        return problem

    if platform == "youtube_shorts" and "#shorts" not in title.lower():
        title = f"{title} #Shorts".strip()

    body = {
        "snippet": {"title": title or "Ohne Titel", "description": caption},
        "status": {"privacyStatus": yt_cfg.get("privacy", "public")},
    }
    media = MediaFileUpload(str(media_path), chunksize=-1, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response.get("id")
    return {
        "ok": True,
        "message": "Hochgeladen.",
        "url": f"https://youtu.be/{video_id}",
    }
