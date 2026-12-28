# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Threads-Adapter — postet Text, Bilder und Videos über die Threads API.

.env:
    THREADS_APP_SECRET=... Threads-App-Geheimcode (Meta-App → Anwendungsfälle →
                           Threads → Einstellungen). Nötig für den Token-Tausch.
    THREADS_TOKEN=...      optional: Token aus dem Graph API Explorer — kurz ODER lang.
    THREADS_USER_ID=...    optional: wird sonst automatisch ermittelt.

Token-Einrichtung:
    Am einfachsten in der Oberfläche unter „Zugänge“: kurzlebiges Token
    (1 Std.) einfügen → die Sendezentrale tauscht es selbst in ein
    60-Tage-Token (th_exchange_token) und verlängert es danach alle 7 Tage
    automatisch (th_refresh_token), solange sie läuft.
    Ein kurzes Token direkt in der .env wird beim ersten Einsatz ebenfalls
    automatisch getauscht, wenn THREADS_APP_SECRET gesetzt ist.

Bilder und Videos holt Threads wie Instagram über die öffentliche
Tunnel-Adresse ab (cloudflared muss laufen). Reiner Text geht ohne Tunnel.
"""
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from platforms import tokenstore

HOST = "https://graph.threads.com"
HOSTS = ("https://graph.threads.com", "https://graph.threads.net")  # .net als Rückfall
API = f"{HOST}/v1.0"
STORE = "threads_token"
REFRESH_EVERY = timedelta(days=7)
RETRY_FAILED_REFRESH = timedelta(hours=12)
TEXT_LIMIT = 500
IMAGE_EXT = (".jpg", ".jpeg", ".png")
VIDEO_EXT = (".mp4", ".mov")


# ---------------------------------------------------------------------------
# Konfiguration und Token
# ---------------------------------------------------------------------------
def apply_stored(t: dict) -> None:
    """Beim Laden der Einstellungen (ohne Netzwerk): selbst verwalteten Token
    nutzen, solange in der .env kein neuer eingetragen wurde."""
    st = tokenstore.load(STORE)
    env = t.get("env_token", "")
    if tokenstore.valid_for(st, env):
        t["access_token"] = st["access_token"]
        if not t.get("user_id") and st.get("user_id"):
            t["user_id"] = st["user_id"]
    elif env:
        t["access_token"] = env


def is_configured(cfg: dict, platform: str) -> bool:
    return bool(cfg.get("threads", {}).get("access_token"))


def _state(cfg: dict) -> dict:
    t = cfg.get("threads", {})
    env = t.get("env_token", "")
    st = tokenstore.load(STORE)
    if tokenstore.valid_for(st, env):
        return st
    if env:
        return {"basis": tokenstore.fingerprint(env), "access_token": env, "aus_env": True}
    return {}


def _get_json(path: str, params: dict) -> dict:
    """GET an graph.threads.com, bei Verbindungsproblemen an graph.threads.net."""
    last = None
    for host in HOSTS:
        try:
            r = requests.get(f"{host}{path}", params=params, timeout=30)
            return r.json()
        except Exception as exc:
            last = exc
    return {"error": {"message": f"Threads nicht erreichbar: {last}", "code": None}}


def _exchange(secret: str, short_token: str) -> dict:
    """Kurzlebiges Token (1 Std.) → 60-Tage-Token."""
    return _get_json("/access_token", {"grant_type": "th_exchange_token",
                                       "client_secret": secret, "access_token": short_token})


def _long_lived_until(token: str, now: datetime) -> datetime | None:
    """Fragt Threads nach dem echten Ablaufdatum. Nur wenn das Token noch
    mehr als 2 Tage gilt, ist es langlebig (kurzlebige gelten 1 Stunde)."""
    data = _get_json("/v1.0/debug_token", {"input_token": token, "access_token": token}).get("data") or {}
    if not data.get("is_valid") or not data.get("expires_at"):
        return None
    until = datetime.fromtimestamp(int(data["expires_at"]))
    return until if until - now > timedelta(days=2) else None


def _set_expiry(st: dict, r: dict, now: datetime) -> None:
    st["verlaengert_am"] = now.isoformat(timespec="seconds")
    if r.get("expires_in"):
        st["gueltig_bis"] = (now + timedelta(seconds=int(r["expires_in"]))).isoformat(timespec="minutes")


def _auto_exchange(st: dict, cfg: dict, now: datetime) -> dict:
    """Steht in der .env ein neues Token, einmal versuchen, es zu tauschen.
    War es schon langlebig, lehnt Meta den Tausch ab — dann bleibt es, wie es ist."""
    secret = cfg.get("threads", {}).get("app_secret", "")
    if not st.get("aus_env") or st.get("tausch_geprueft") or not secret:
        return st
    r = _exchange(secret, st["access_token"])
    if r.get("access_token"):
        st["access_token"] = r["access_token"]
        _set_expiry(st, r, now)
    st["tausch_geprueft"] = True
    tokenstore.save(STORE, st)
    return st


def _maybe_refresh(st: dict, now: datetime) -> dict:
    """Verlängert, wenn die letzte Verlängerung > 7 Tage her ist (oder unbekannt).
    Fehlschläge (z. B. Token jünger als 24 Std.) sind harmlos: Der alte Token
    gilt weiter, der nächste Versuch kommt frühestens nach 12 Stunden."""
    last, tried = st.get("verlaengert_am"), st.get("letzter_versuch")
    if last and now - datetime.fromisoformat(last) < REFRESH_EVERY:
        return st
    if st.get("letzter_fehler") and tried and now - datetime.fromisoformat(tried) < RETRY_FAILED_REFRESH:
        return st
    st["letzter_versuch"] = now.isoformat(timespec="seconds")
    r = _get_json("/refresh_access_token", {"grant_type": "th_refresh_token",
                                             "access_token": st["access_token"]})
    if r.get("access_token"):
        st["access_token"] = r["access_token"]
        _set_expiry(st, r, now)
        st.pop("letzter_fehler", None)
        st.pop("ungueltig", None)
    else:
        st["letzter_fehler"] = r.get("error", {}).get("message", "unbekannt")
        # Nur wenn Threads das Token selbst ablehnt, ist es wirklich tot
        me = _get_json("/v1.0/me", {"fields": "id", "access_token": st["access_token"]})
        if me.get("error", {}).get("code") == 190:
            st["ungueltig"] = True
        elif me.get("id"):
            st.pop("ungueltig", None)
    tokenstore.save(STORE, st)
    return st


def _is_dead(st: dict) -> bool:
    """Hat Threads das Token abgelehnt? (Zweiter Teil: Speicherstand aus v1.3.0)"""
    return bool(st.get("ungueltig")) or "session has expired" in str(st.get("letzter_fehler", "")).lower()


def _token(cfg: dict, now: datetime | None = None) -> str:
    now = now or datetime.now()
    st = _state(cfg)
    if not st:
        raise RuntimeError("Kein Threads-Token eingerichtet.")
    st = _auto_exchange(st, cfg, now)
    st = _maybe_refresh(st, now)
    return st["access_token"]


def _user(cfg: dict, token: str) -> dict:
    """User-ID aus .env bzw. Speicher, sonst bei Threads nachfragen und merken."""
    t = cfg.get("threads", {})
    if t.get("user_id"):
        return {"id": str(t["user_id"])}
    me = requests.get(f"{API}/me", params={"fields": "id,username", "access_token": token}, timeout=30).json()
    if "error" in me:
        return me
    st = tokenstore.load(STORE)
    if st.get("access_token") == token:
        st["user_id"], st["username"] = str(me["id"]), me.get("username")
        tokenstore.save(STORE, st)
    return {"id": str(me["id"]), "username": me.get("username")}


def setup_from_token(cfg: dict, token: str, now: datetime | None = None) -> dict:
    """Für die Oberfläche: Token einfügen → 60-Tage-Token speichern."""
    now = now or datetime.now()
    t = cfg.setdefault("threads", {})
    secret = t.get("app_secret", "")
    token = (token or "").strip()
    if not token:
        return {"ok": False, "message": "Bitte ein Token einfügen."}
    if not secret:
        return {"ok": False, "message": "THREADS_APP_SECRET fehlt in der .env (Meta-App → App-Einstellungen → "
                "Allgemeines → App-Geheimcode von Threads). Danach neu starten."}
    problem = tokenstore.secret_problem(secret, "Threads-App-Geheimcode")
    if problem:
        return {"ok": False, "message": problem}
    st = {"basis": tokenstore.fingerprint(t.get("env_token", "")), "tausch_geprueft": True}
    r = _exchange(secret, token)
    if r.get("access_token"):
        st["access_token"] = r["access_token"]
        _set_expiry(st, r, now)
        note = "in ein 60-Tage-Token getauscht"
    else:
        # Vielleicht ist es schon langlebig. Beweis dafür: Nur langlebige Tokens
        # lassen sich verlängern. Dass ein Token gerade funktioniert, genügt
        # NICHT — das tut auch ein kurzlebiges, und es wäre nach 1 Std. tot.
        # Frische langlebige Tokens lassen sich erst nach 24 Std. verlängern;
        # bei ihnen entscheidet das Ablaufdatum, das Threads selbst nennt.
        ext = _get_json("/refresh_access_token", {"grant_type": "th_refresh_token", "access_token": token})
        until = None if ext.get("access_token") else _long_lived_until(token, now)
        if until:
            ext = {"access_token": token, "expires_in": (until - now).total_seconds()}
        if not ext.get("access_token"):
            return {"ok": False, "message": "Nichts gespeichert — Tausch fehlgeschlagen: " + _err(r) +
                    " Bitte prüfen: 1) Stimmt der Threads-App-Geheimcode (nicht der normale App-Geheimcode)? "
                    "2) Ist das Token frisch? Kurzlebige Tokens gelten nur 1 Stunde."}
        st["access_token"] = ext["access_token"]
        _set_expiry(st, ext, now)
        note = "war bereits langlebig und wurde übernommen" if until else "war bereits langlebig und wurde verlängert"
    me = requests.get(f"{API}/me", params={"fields": "id,username", "access_token": st["access_token"]},
                      timeout=30).json()
    if "error" in me:
        return {"ok": False, "message": _err(me)}
    st["user_id"], st["username"] = str(me["id"]), me.get("username")
    tokenstore.save(STORE, st)
    until = st.get("gueltig_bis")
    extra = f", gültig bis {datetime.fromisoformat(until):%d.%m.%Y}" if until else ""
    return {"ok": True, "message": f"Threads @{me.get('username')} verbunden — Token {note}{extra}. "
            "Die Verlängerung läuft ab jetzt automatisch."}


def readiness(cfg: dict, platform: str) -> dict:
    t = cfg.get("threads", {})
    fehlt, hinweise = [], []
    if not t.get("access_token"):
        if not t.get("app_secret"):
            fehlt.append("Threads-App-Geheimcode eintragen (Zugänge → Threads)")
        fehlt.append("Token umwandeln (Zugänge → Threads)")
    else:
        st = tokenstore.load(STORE)
        managed = tokenstore.valid_for(st, t.get("env_token", ""))
        until = st.get("gueltig_bis") if managed else None
        if managed and _is_dead(st):
            fehlt.append("Threads-Token abgelaufen oder ungültig — neues Token in „Zugänge“ umwandeln")
        elif until and datetime.fromisoformat(until) < datetime.now():
            fehlt.append(f"Threads-Token am {datetime.fromisoformat(until):%d.%m.%Y} abgelaufen — "
                         "neues Token in „Zugänge“ umwandeln")
        elif until and datetime.fromisoformat(until) - datetime.now() < timedelta(days=7):
            hinweise.append(f"Threads-Token läuft am {datetime.fromisoformat(until):%d.%m.%Y} ab")
    return {"bereit": not fehlt, "fehlt": fehlt, "hinweise": hinweise}


def token_status(cfg: dict) -> dict:
    t = cfg.get("threads", {})
    st = tokenstore.load(STORE)
    managed = tokenstore.valid_for(st, t.get("env_token", ""))
    until = st.get("gueltig_bis") if managed else None
    return {
        "app_zugang": bool(t.get("app_secret")),
        "quelle": "eingerichtet" if managed and not st.get("aus_env") else ("env" if t.get("access_token") else None),
        "konto": st.get("username") if managed else None,
        "gueltig_bis": f"{datetime.fromisoformat(until):%d.%m.%Y}" if until else None,
        "fehler": st.get("letzter_fehler") if managed else None,
    }


def maintenance(cfg: dict) -> None:
    """Vom Timer jede Minute aufgerufen; verlängert bei Bedarf — auch wenn
    länger nichts auf Threads gepostet wird. Netzwerk nur, wenn fällig."""
    if is_configured(cfg, "threads"):
        _token(cfg)


# ---------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------
def threads_length(text: str) -> int:
    """Threads zählt Emojis mit ihrer UTF-8-Byte-Länge, alles andere als 1."""
    n = 0
    for ch in text:
        cp = ord(ch)
        emoji = cp >= 0x1F000 or 0x2600 <= cp <= 0x27BF or cp in (0x200D, 0xFE0F)
        n += len(ch.encode("utf-8")) if emoji else 1
    return n


def _err(data: dict) -> str:
    err = data.get("error", {})
    msg = err.get("message", "Unbekannter Threads-Fehler")
    code = err.get("code")
    hint = ""
    if code == 190:
        hint = " → Token ungültig oder abgelaufen. Neues Threads-Token unter „Zugänge“ umwandeln."
    elif code in (10, 200):
        hint = " → Berechtigung fehlt: threads_content_publish in der Meta-App hinzufügen und Token neu holen."
    return f"{msg} (Code {code}){hint}"


# ---------------------------------------------------------------------------
# Prüfen und Posten
# ---------------------------------------------------------------------------
def verify(cfg: dict, platform: str) -> dict:
    token = _token(cfg)
    me = requests.get(
        f"{API}/me", params={"fields": "id,username", "access_token": token}, timeout=30
    ).json()
    if "error" in me:
        return {"ok": False, "message": _err(me)}
    uid = str(cfg["threads"].get("user_id") or "")
    if uid and uid != str(me.get("id")):
        return {
            "ok": False,
            "message": f"Token gehört zu @{me.get('username')} mit der ID {me.get('id')}, in der .env "
            f"steht aber THREADS_USER_ID={uid}. Zeile löschen oder die ID korrigieren.",
        }
    _user(cfg, token)  # merkt sich die ID, falls sie nicht in der .env steht
    st = token_status(cfg)
    extra = f" Token gültig bis {st['gueltig_bis']}." if st.get("gueltig_bis") else ""
    if not st.get("app_zugang"):
        extra += " Tipp: THREADS_APP_SECRET in die .env, dann tauscht die Sendezentrale kurze Tokens selbst."
    return {"ok": True, "message": f"Verbunden: @{me.get('username')}.{extra} Verlängerung läuft automatisch."}


def _wait_ready(container_id: str, token: str, video: bool) -> str | None:
    """Wartet, bis Threads das Medium verarbeitet hat. None = bereit,
    sonst Fehlertext."""
    tries = 60 if video else 12  # Video bis 5 Min., Bild bis 1 Min.
    for _ in range(tries):
        s = requests.get(
            f"{API}/{container_id}",
            params={"fields": "status,error_message", "access_token": token},
            timeout=30,
        ).json()
        status = s.get("status")
        if status in ("FINISHED", "PUBLISHED"):
            return None
        if status in ("ERROR", "EXPIRED"):
            return f"Threads konnte das Medium nicht verarbeiten: {s.get('error_message') or status}"
        if "error" in s:
            return _err(s)
        time.sleep(5)
    return "Threads hat das Medium nicht rechtzeitig verarbeitet (Zeitüberschreitung)."


def post(cfg, platform, media_path, title, caption):
    token = _token(cfg)
    who = _user(cfg, token)
    if "error" in who:
        return {"ok": False, "url": None, "message": _err(who)}
    uid = who["id"]
    text = f"{title}\n\n{caption}".strip()
    if threads_length(text) > TEXT_LIMIT:
        return {
            "ok": False,
            "url": None,
            "message": f"Text zu lang für Threads ({threads_length(text)} von {TEXT_LIMIT} Zeichen, "
            "Titel zählt mit, Emojis zählen mehrfach).",
        }

    params = {"access_token": token, "text": text}
    video = False
    if media_path is None:
        if not text:
            return {"ok": False, "url": None, "message": "Threads braucht Text oder ein Medium."}
        params["media_type"] = "TEXT"
    else:
        if not text:
            params.pop("text")
        base = (cfg.get("meta", {}).get("public_base_url") or "").rstrip("/")
        if not base:
            return {"ok": False, "url": None,
                    "message": "Für Bilder und Videos braucht Threads den Tunnel. "
                               "Sendezentrale über Sendezentrale.bat starten (cloudflared.exe im Ordner)."}
        url = f"{base}/uploads/{Path(media_path).name}"
        suffix = Path(media_path).suffix.lower()
        if suffix in IMAGE_EXT:
            params.update({"media_type": "IMAGE", "image_url": url})
        elif suffix in VIDEO_EXT:
            params.update({"media_type": "VIDEO", "video_url": url})
            video = True
        else:
            return {"ok": False, "url": None,
                    "message": f"Threads nimmt nur JPEG/PNG-Bilder und MP4/MOV-Videos, nicht {suffix}."}

    c = requests.post(f"{API}/{uid}/threads", data=params, timeout=60).json()
    if "error" in c:
        return {"ok": False, "url": None, "message": _err(c)}
    container = c["id"]

    if media_path is not None:
        problem = _wait_ready(container, token, video)
        if problem:
            return {"ok": False, "url": None, "message": problem}

    pub = requests.post(
        f"{API}/{uid}/threads_publish",
        data={"creation_id": container, "access_token": token},
        timeout=60,
    ).json()
    if "error" in pub:
        return {"ok": False, "url": None, "message": _err(pub)}

    link = None
    try:
        info = requests.get(
            f"{API}/{pub['id']}", params={"fields": "permalink", "access_token": token}, timeout=30
        ).json()
        link = info.get("permalink")
    except Exception:
        pass
    return {"ok": True, "message": "Gepostet.", "url": link}
