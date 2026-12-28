# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Sendezentrale — gemeinsame Posting-Logik
========================================
Die Oberfläche (Senden-Knopf) UND der Timer posten über genau diese Funktionen.
Dadurch verhalten sich beide Wege identisch.

Hier liegen außerdem:
- das Laden von .env und config.json (Geheimnisse aus .env haben Vorrang),
- die Liste der Plattform-Adapter,
- der Verlauf (data/history.json).
"""
import json
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path

from platforms import meta, threads, tiktok, youtube

BASE = Path(__file__).parent
DATA = BASE / "data"
UPLOADS = DATA / "uploads"
HISTORY_FILE = DATA / "history.json"
CONFIG_FILE = BASE / "config.json"

UPLOADS.mkdir(parents=True, exist_ok=True)

# Registrierte Plattform-Adapter
ADAPTERS = {
    "youtube": youtube,          # normales Video
    "youtube_shorts": youtube,   # gleicher Adapter, Shorts-Modus
    "facebook": meta,
    "instagram": meta,
    "threads": threads,
    "tiktok": tiktok,
}

_history_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------
def load_env() -> dict:
    """Liest Geheimnisse aus der .env-Datei (KEY=WERT pro Zeile).
    Diese Datei enthält die Tokens und das App-Passwort — niemals teilen!"""
    env = {}
    p = BASE / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip()
    return env


def load_config() -> dict:
    cfg = {}
    if CONFIG_FILE.exists():
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    # Geheimnisse aus .env übernehmen (haben Vorrang vor config.json)
    env = load_env()
    m = cfg.setdefault("meta", {})
    if env.get("META_PAGE_ID"):
        m["page_id"] = env["META_PAGE_ID"]
    if env.get("META_PAGE_TOKEN"):
        m["page_access_token"] = env["META_PAGE_TOKEN"]
    if env.get("META_IG_USER_ID"):
        m["instagram_user_id"] = env["META_IG_USER_ID"]
    if env.get("META_APP_ID"):
        m["app_id"] = env["META_APP_ID"]
    if env.get("META_APP_SECRET"):
        m["app_secret"] = env["META_APP_SECRET"]
    # Selbst erzeugten Seiten-Token nutzen, solange die .env unverändert ist
    m["env_page_token"] = m.get("page_access_token", "")
    meta.apply_stored(m)

    t = cfg.setdefault("threads", {})
    t["env_token"] = env.get("THREADS_TOKEN", "")
    if env.get("THREADS_USER_ID"):
        t["user_id"] = env["THREADS_USER_ID"]
    if env.get("THREADS_APP_SECRET"):
        t["app_secret"] = env["THREADS_APP_SECRET"]
    threads.apply_stored(t)

    if env.get("TIKTOK_TOKEN"):
        cfg.setdefault("tiktok", {})["access_token"] = env["TIKTOK_TOKEN"]
    return cfg


def maintenance() -> None:
    """Pflegeaufgaben der Adapter (z. B. Threads-Token verlängern).
    Ruft der Timer jede Minute auf; jeder Adapter entscheidet selbst, ob
    wirklich etwas zu tun ist."""
    cfg = load_config()
    for adapter in set(ADAPTERS.values()):
        if hasattr(adapter, "maintenance"):
            try:
                adapter.maintenance(cfg)
            except Exception as exc:
                print(f"[Pflege] {getattr(adapter, '__name__', adapter)}: {exc}", flush=True)


# ---------------------------------------------------------------------------
# Medien
# ---------------------------------------------------------------------------
def stage_media(src: Path) -> Path:
    """Kopiert ein Medium nach data/uploads unter einem zufälligen Namen.
    Von dort holt Instagram es über die öffentliche Tunnel-URL ab."""
    target = UPLOADS / f"{uuid.uuid4().hex}{Path(src).suffix.lower()}"
    shutil.copyfile(src, target)
    return target


# ---------------------------------------------------------------------------
# Posten
# ---------------------------------------------------------------------------
def post_one(cfg: dict, channel: str, media_path, title: str, caption: str) -> dict:
    """Postet auf EINEN Kanal. Gibt immer {"ok", "message", "url"} zurück,
    auch bei Fehlern — eine Exception verlässt diese Funktion nie."""
    adapter = ADAPTERS.get(channel)
    if adapter is None:
        return {"ok": False, "message": "Unbekannte Plattform.", "url": None}
    ready = readiness(cfg, channel)
    if not ready["bereit"]:
        return {"ok": False, "message": "Nicht bereit: " + "; ".join(ready["fehlt"]), "url": None}
    try:
        result = adapter.post(
            cfg=cfg,
            platform=channel,
            media_path=media_path,
            title=title,
            caption=caption,
        )
    except Exception as exc:  # Fehler eines Kanals stoppt die anderen nicht
        return {"ok": False, "message": f"Fehler: {exc}", "url": None}
    result.setdefault("url", None)
    return result


def post_to_channels(cfg, channels, media_path, title, caption) -> dict:
    """Postet nacheinander auf alle Kanäle und sammelt die Ergebnisse."""
    return {ch: post_one(cfg, ch, media_path, title, caption) for ch in channels}


# ---------------------------------------------------------------------------
# Bereitschaft: Ist alles vollständig, damit ein Post gelingen kann?
# Wird VOR jedem Post geprüft (Oberfläche, Planen und Timer). Fehlt etwas,
# wird nichts gesendet, sondern genau gesagt, was fehlt.
# ---------------------------------------------------------------------------
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp")
NEEDS = {"youtube": "video", "youtube_shorts": "video", "instagram": "media", "tiktok": "video"}
NAMES = {"youtube": "YouTube", "youtube_shorts": "YT Shorts", "instagram": "Instagram",
         "facebook": "Facebook", "threads": "Threads", "tiktok": "TikTok"}


def media_kind(name) -> str | None:
    if not name:
        return None
    suffix = Path(str(name)).suffix.lower()
    if suffix in VIDEO_EXT:
        return "video"
    if suffix in IMAGE_EXT:
        return "image"
    return "other"


def readiness(cfg: dict, channel: str) -> dict:
    """Konto-Seite: Sind Zugang und Einstellungen vollständig? (ohne Netzwerk)"""
    adapter = ADAPTERS.get(channel)
    if adapter is None:
        return {"bereit": False, "fehlt": ["Unbekannter Kanal"], "hinweise": []}
    if hasattr(adapter, "readiness"):
        r = adapter.readiness(cfg, channel)
    else:
        ok = adapter.is_configured(cfg, channel)
        r = {"bereit": ok, "fehlt": [] if ok else ["Zugangsdaten fehlen"]}
    r.setdefault("hinweise", [])
    r["bereit"] = not r["fehlt"]
    return r


def check_post(cfg: dict, channels, media_name, title: str, caption: str, live: bool = True) -> dict:
    """Prüft einen geplanten oder sofortigen Post vollständig. Gibt pro Kanal
    die Liste der Probleme zurück; leeres Ergebnis = alles bereit.
    live=False (beim Planen): Der Tunnel muss erst zum Sendezeitpunkt laufen."""
    kind = media_kind(media_name)
    suffix = Path(str(media_name)).suffix.lower() if media_name else ""
    text = f"{title}\n\n{caption}".strip()
    tunnel = bool(cfg.get("meta", {}).get("public_base_url"))
    problems = {}
    for ch in channels:
        p = list(readiness(cfg, ch)["fehlt"])
        need = NEEDS.get(ch)
        if need == "video" and kind != "video":
            p.append("braucht eine Videodatei")
        if need == "media" and kind not in ("video", "image"):
            p.append("braucht ein Bild oder Video")
        if ch in ("facebook", "threads") and kind is None and not text:
            p.append("braucht Text oder ein Medium")
        if ch == "threads":
            n = threads.threads_length(text)
            if n > threads.TEXT_LIMIT:
                p.append(f"Text zu lang ({n} von {threads.TEXT_LIMIT}, Titel zählt mit)")
            if kind == "image" and suffix not in threads.IMAGE_EXT:
                p.append("nimmt nur JPEG- oder PNG-Bilder")
            if kind == "video" and suffix not in threads.VIDEO_EXT:
                p.append("nimmt nur MP4- oder MOV-Videos")
        if kind == "other":
            p.append(f"Dateiformat {suffix} wird nicht unterstützt")
        if live and kind in ("video", "image") and ch in ("instagram", "threads") and not tunnel:
            p.append("Tunnel läuft nicht — Sendezentrale.bat mit cloudflared.exe im Ordner starten")
        if p:
            problems[ch] = p
    return problems


def describe_problems(problems: dict) -> str:
    return " · ".join(f"{NAMES.get(ch, ch)}: {', '.join(p)}" for ch, p in problems.items())


# ---------------------------------------------------------------------------
# Einstellungen aus der Oberfläche speichern (.env bzw. config.json)
# ---------------------------------------------------------------------------
ENV_KEYS = {"META_APP_ID", "META_APP_SECRET", "META_PAGE_ID", "THREADS_APP_SECRET"}


def update_env(updates: dict) -> None:
    """Ändert einzelne Zeilen der .env und lässt alles andere (Kommentare,
    weitere Schlüssel) unverändert. Fehlende Schlüssel werden angehängt."""
    bad = [k for k in updates if k not in ENV_KEYS]
    if bad:
        raise ValueError(f"Nicht änderbar: {', '.join(bad)}")
    for k, v in updates.items():
        if any(c.isspace() for c in v):
            raise ValueError(f"{k}: Wert darf keine Leerzeichen oder Zeilenumbrüche enthalten.")
    path = BASE / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], set()
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in updates:
            if key not in done:
                out.append(f"{key}={updates[key]}")
                done.add(key)
            continue  # doppelte Zeilen desselben Schlüssels entfallen
        out.append(line)
    for k, v in updates.items():
        if k not in done:
            out.append(f"{k}={v}")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    tmp.replace(path)


def update_config(section: str, values: dict) -> None:
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    cfg.setdefault(section, {}).update(values)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_FILE)


# ---------------------------------------------------------------------------
# Verlauf
# ---------------------------------------------------------------------------
def load_history() -> list:
    if HISTORY_FILE.exists():
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    return []


def add_history(title, caption, filename, results, source="oberflaeche", plan_id=None) -> dict:
    entry = {
        "id": uuid.uuid4().hex[:8],
        "time": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "title": title,
        "caption": caption,
        "file": filename,
        "results": results,
    }
    if plan_id:
        entry["plan_id"] = plan_id
    with _history_lock:
        history = load_history()
        history.insert(0, entry)
        HISTORY_FILE.write_text(
            json.dumps(history[:200], ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return entry
