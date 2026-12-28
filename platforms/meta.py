# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Meta-Adapter v3 — Facebook-Seite & Instagram-Business über die Graph API.

Token-Einrichtung (neu in v3):
    Du gibst nur noch ein KURZLEBIGES Nutzer-Token aus dem Graph API Explorer
    ein (Oberfläche → „Zugänge“). Die Sendezentrale macht daraus selbst:
        kurzes Nutzer-Token (1–2 Std.)
        → langes Nutzer-Token (60 Tage)        über fb_exchange_token
        → Seiten-Token (läuft nicht ab)        über /{seiten-id}?fields=access_token
    Instagram (Variante „mit Facebook-Login“) postet mit genau diesem
    Seiten-Token — ein Tausch reicht für beide Kanäle.
    Dafür braucht die .env META_APP_ID und META_APP_SECRET
    (Meta-App → App-Einstellungen → Allgemeines). Der Geheimcode verlässt
    deinen PC nur Richtung graph.facebook.com.

Ergebnis liegt in data/meta_token.json. Steht in der .env ein anderer
META_PAGE_TOKEN als beim Einrichten, gilt wieder der aus der .env.
"""
from datetime import datetime

import requests

from platforms import tokenstore

# v21.0 wird von Meta am 21.01.2027 abgeschaltet; v25.0 ist bis 29.07.2028 zugesagt.
GRAPH = "https://graph.facebook.com/v25.0"
STORE = "meta_token"
NEEDED_SCOPES = ("pages_show_list", "pages_read_engagement", "pages_manage_posts")
IG_SCOPES = ("instagram_basic", "instagram_content_publish")  # nur nötig, wenn Instagram verknüpft ist


# ---------------------------------------------------------------------------
# Token-Verwaltung
# ---------------------------------------------------------------------------
def apply_stored(m: dict) -> None:
    """Wird beim Laden der Einstellungen aufgerufen (ohne Netzwerk): Gibt es
    einen selbst erzeugten Seiten-Token, der zum Stand der .env passt, wird
    er benutzt — samt der Seiten- und Instagram-ID, zu denen er gehört."""
    env_token = m.get("page_access_token", "")
    st = tokenstore.load(STORE)
    if not tokenstore.valid_for(st, env_token, "page_token"):
        return
    m["page_access_token"] = st["page_token"]
    m["page_id"] = st["page_id"]
    if st.get("ig_user_id"):
        m["instagram_user_id"] = st["ig_user_id"]


def _app(m: dict):
    return m.get("app_id", ""), m.get("app_secret", "")


def _debug(token: str, app_id: str, secret: str) -> dict:
    """Fragt Meta, was für ein Token das ist (Typ, gültig, Ablauf, Rechte)."""
    r = requests.get(
        f"{GRAPH}/debug_token",
        params={"input_token": token, "access_token": f"{app_id}|{secret}"},
        timeout=30,
    ).json()
    if "error" in r:
        return {"error": _err_text(r)}
    return r.get("data", {})


def _expiry_text(expires_at) -> str:
    if not expires_at:
        return "läuft nicht ab"
    return f"läuft ab am {datetime.fromtimestamp(int(expires_at)):%d.%m.%Y %H:%M}"


def setup_from_token(cfg: dict, token: str) -> dict:
    """Kurzlebiges (oder langes) Nutzer-Token → dauerhaftes Seiten-Token.
    Gibt {"ok", "message"} zurück; speichert bei Erfolg in data/meta_token.json."""
    m = cfg.setdefault("meta", {})
    app_id, secret = _app(m)
    token = (token or "").strip()
    if not app_id or not secret:
        return {"ok": False, "message": "META_APP_ID und META_APP_SECRET fehlen in der .env "
                "(Meta-App → App-Einstellungen → Allgemeines). Danach Sendezentrale neu starten."}
    if not token:
        return {"ok": False, "message": "Bitte ein Token einfügen."}

    problem = tokenstore.secret_problem(secret, "Meta-App-Geheimcode")
    if problem:
        return {"ok": False, "message": problem}

    info = _debug(token, app_id, secret)
    if "error" in info:
        return {"ok": False, "message": f"Token-Prüfung fehlgeschlagen: {info['error']}"}
    if not info.get("is_valid"):
        return {"ok": False, "message": "Dieses Token ist ungültig oder schon abgelaufen. Kurzlebige "
                "Tokens gelten nur 1–2 Stunden — im Graph API Explorer ein frisches erzeugen."}
    if str(info.get("app_id")) != str(app_id):
        return {"ok": False, "message": "Das Token gehört zu einer anderen Meta-App als META_APP_ID. "
                "Im Graph API Explorer oben rechts die richtige App wählen."}

    ttype = info.get("type")
    if ttype == "PAGE":
        if info.get("expires_at"):
            return {"ok": False, "message": "Das ist ein Seiten-Token mit Ablaufdatum (aus einem kurzen "
                    "Nutzer-Token erzeugt). Bitte stattdessen das NUTZER-Token einfügen "
                    "(Explorer: „User Token“) — daraus entsteht ein Seiten-Token ohne Ablauf."}
        page_token, page_id = token, str(info.get("profile_id") or m.get("page_id", ""))
    elif ttype == "USER":
        ex = requests.get(
            f"{GRAPH}/oauth/access_token",
            params={"grant_type": "fb_exchange_token", "client_id": app_id,
                    "client_secret": secret, "fb_exchange_token": token},
            timeout=30,
        ).json()
        if "error" in ex:
            return {"ok": False, "message": f"Tausch in ein 60-Tage-Token fehlgeschlagen: {_err_text(ex)}"}
        long_user = ex["access_token"]

        page_id = str(m.get("page_id") or "")
        if not page_id:
            acc = requests.get(f"{GRAPH}/me/accounts", params={"fields": "id,name", "access_token": long_user},
                               timeout=30).json()
            if "error" in acc:
                return {"ok": False, "message": _err_text(acc)}
            pages = acc.get("data", [])
            if not pages:
                return {"ok": False, "message": "Mit diesem Konto ist keine Facebook-Seite verbunden, "
                        "oder pages_show_list fehlt."}
            if len(pages) > 1:
                names = ", ".join(f"„{p['name']}“ ({p['id']})" for p in pages)
                return {"ok": False, "message": f"Mehrere Seiten gefunden: {names}. Trage die gewünschte "
                        "als META_PAGE_ID in die .env ein, starte neu und wiederhole den Schritt."}
            page_id = str(pages[0]["id"])
        p = requests.get(f"{GRAPH}/{page_id}", params={"fields": "access_token,name", "access_token": long_user},
                         timeout=30).json()
        if "error" in p:
            return {"ok": False, "message": f"Seiten-Token für {page_id} nicht abrufbar: {_err_text(p)}"}
        if not p.get("access_token"):
            return {"ok": False, "message": f"Kein Seiten-Token für {page_id} erhalten — bist du Admin "
                    "dieser Seite und hast du die Seite im Explorer-Popup freigegeben?"}
        page_token = p["access_token"]
    else:
        return {"ok": False, "message": f"Unbekannter Token-Typ „{ttype}“. Bitte ein Nutzer-Token einfügen."}

    page = requests.get(f"{GRAPH}/{page_id}", params={"fields": "name,instagram_business_account",
                        "access_token": page_token}, timeout=30).json()
    if "error" in page:
        return {"ok": False, "message": _err_text(page)}
    ig_id = (page.get("instagram_business_account") or {}).get("id")
    granted = info.get("scopes") or []
    wanted = NEEDED_SCOPES + (IG_SCOPES if ig_id else ())
    missing = [x for x in wanted if x not in granted]
    pinfo = _debug(page_token, app_id, secret)
    expires = pinfo.get("expires_at") if "error" not in pinfo else None

    tokenstore.save(STORE, {
        "basis": tokenstore.fingerprint(cfg["meta"].get("env_page_token", "")),
        "page_token": page_token,
        "page_id": page_id,
        "page_name": page.get("name"),
        "ig_user_id": ig_id,
        "erstellt_am": datetime.now().isoformat(timespec="minutes"),
        "laeuft_ab": expires or 0,
    })
    msg = f"Seite „{page.get('name')}“ verbunden — Seiten-Token {_expiry_text(expires)}."
    msg += " Instagram ist verknüpft." if ig_id else \
        " Kein Instagram-Konto verknüpft — Facebook funktioniert trotzdem allein."
    if missing:
        msg += f" Achtung, es fehlen Berechtigungen: {', '.join(missing)} — im Explorer ergänzen und wiederholen."
    return {"ok": True, "message": msg}


def readiness(cfg: dict, platform: str) -> dict:
    """Was fehlt noch, damit Facebook bzw. Instagram posten kann? (ohne Netzwerk)"""
    m = cfg.get("meta", {})
    fehlt = []
    if not (m.get("page_access_token") and m.get("page_id")):
        if not all(_app(m)):
            fehlt.append("Meta-App-ID und App-Geheimcode eintragen (Zugänge → Facebook & Instagram)")
        fehlt.append("Token umwandeln (Zugänge → Facebook & Instagram)")
    elif platform == "instagram" and not m.get("instagram_user_id"):
        fehlt.append("Kein Instagram-Konto mit der Facebook-Seite verknüpft — in Instagram verknüpfen, "
                     "dann das Token in „Zugänge“ neu umwandeln")
    return {"bereit": not fehlt, "fehlt": fehlt, "hinweise": []}


def token_status(cfg: dict) -> dict:
    """Übersicht für die Oberfläche (ohne Token im Klartext)."""
    m = cfg.get("meta", {})
    app_id, secret = _app(m)
    st = tokenstore.load(STORE)
    used_stored = tokenstore.valid_for(st, m.get("env_page_token", ""), "page_token")
    out = {
        "app_zugang": bool(app_id and secret),
        "quelle": "eingerichtet" if used_stored else ("env" if m.get("page_access_token") else None),
        "seite": st.get("page_name") if used_stored else None,
        "page_id": m.get("page_id"),
        "instagram": bool(m.get("instagram_user_id")),
        "ablauf": None,
    }
    if used_stored:
        out["ablauf"] = _expiry_text(st.get("laeuft_ab"))
    return out


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------


def is_configured(cfg: dict, platform: str) -> bool:
    m = cfg.get("meta", {})
    if platform == "facebook":
        return bool(m.get("page_id") and m.get("page_access_token"))
    if platform == "instagram":
        return bool(m.get("instagram_user_id") and m.get("page_access_token"))
    return False


def _err_text(data: dict) -> str:
    err = data.get("error", {})
    msg = err.get("message", "Unbekannter Graph-Fehler")
    code = err.get("code")
    hints = {
        101: " → App-ID oder App-Geheimcode stimmt nicht.",
        190: " → Token ungültig oder abgelaufen. Neuen SEITEN-Token holen.",
        200: " → Berechtigungsfehler. Meist ist der Token ein USER-Token statt "
             "des SEITEN-Tokens, oder pages_manage_posts fehlt. "
             "Rufe /api/verify/facebook auf — dort steht die genaue Ursache.",
        100: " → Keine Freigabe fürs Video-Posting. Gleiche Ursache wie #200: "
             "Token-Typ oder Berechtigungen prüfen via /api/verify/facebook.",
        368: " → Meta hat die Aktion vorübergehend blockiert (zu viele "
             "Versuche). Kurz warten.",
    }
    return f"{msg} (Code {code}){hints.get(code, '')}"


def verify(cfg: dict, platform: str) -> dict:
    """Diagnose ohne zu posten: Token-Typ, Berechtigungen, Seitenzugriff."""
    m = cfg["meta"]
    token = m["page_access_token"]
    page_id = str(m["page_id"])

    # 1) Wessen Token ist das?
    me = requests.get(
        f"{GRAPH}/me", params={"fields": "id,name", "access_token": token},
        timeout=30,
    ).json()
    if "error" in me:
        return {"ok": False, "message": _err_text(me)}

    if str(me.get("id")) != page_id:
        # Ein Nutzer-Token steht dort, wo ein Seiten-Token hingehört.
        # Mit App-Zugang wandelt die Sendezentrale es gleich selbst um.
        if all(_app(m)):
            res = setup_from_token(cfg, token)
            prefix = "Nutzer-Token erkannt und automatisch umgewandelt: " if res["ok"] else \
                     "Nutzer-Token erkannt, Umwandlung fehlgeschlagen: "
            return {"ok": res["ok"], "message": prefix + res["message"]}
        return {
            "ok": False,
            "message": (
                f"DIAGNOSE: Dein Token gehört zu „{me.get('name')}“ "
                f"(ID {me.get('id')}) — das ist ein NUTZER-Token, kein Token der "
                f"Seite {page_id}. Die Sendezentrale kann es selbst in ein dauerhaftes "
                "Seiten-Token umwandeln: META_APP_ID und META_APP_SECRET in die .env "
                "eintragen, neu starten und erneut prüfen (oder oben „Zugänge“ nutzen)."
            ),
        }

    # 2) Seiten-Token: kann er die Seite lesen?
    page = requests.get(
        f"{GRAPH}/{page_id}",
        params={"fields": "name,fan_count", "access_token": token},
        timeout=30,
    ).json()
    if "error" in page:
        return {"ok": False, "message": _err_text(page)}

    msg = f"Verbunden mit Facebook-Seite „{page.get('name')}“ — Seiten-Token korrekt."
    if all(_app(m)):
        info = _debug(token, *_app(m))
        if "error" not in info:
            msg += f" Token {_expiry_text(info.get('expires_at'))}."

    # 3) Instagram-Verknüpfung (informativ)
    if platform == "instagram":
        if not m.get("instagram_user_id"):
            ig_lookup = requests.get(
                f"{GRAPH}/{page_id}",
                params={"fields": "instagram_business_account", "access_token": token},
                timeout=30,
            ).json()
            found = ig_lookup.get("instagram_business_account", {}).get("id")
            if found:
                return {
                    "ok": False,
                    "message": f"Instagram-Business-ID gefunden: {found} — trage sie "
                    "als META_IG_USER_ID in die .env ein.",
                }
            return {
                "ok": False,
                "message": "Kein Instagram-Business-Konto mit dieser Seite verknüpft.",
            }
        ig = requests.get(
            f"{GRAPH}/{m['instagram_user_id']}",
            params={"fields": "username", "access_token": token},
            timeout=30,
        ).json()
        if "error" in ig:
            return {"ok": False, "message": _err_text(ig)}
        return {"ok": True, "message": f"Verbunden: @{ig.get('username')} (über „{page.get('name')}“)"}

    return {"ok": True, "message": msg}


def _fb_post(m, media_path, title, caption):
    token = m["page_access_token"]
    page_id = m["page_id"]
    text = f"{title}\n\n{caption}".strip()

    if media_path is None:
        r = requests.post(
            f"{GRAPH}/{page_id}/feed",
            data={"message": text, "access_token": token},
            timeout=60,
        )
    else:
        suffix = str(media_path).lower()
        is_video = suffix.endswith((".mp4", ".mov", ".avi", ".mkv", ".webm"))
        endpoint = "videos" if is_video else "photos"
        field = "description" if is_video else "caption"
        with open(media_path, "rb") as f:
            r = requests.post(
                f"{GRAPH}/{page_id}/{endpoint}",
                data={field: text, "access_token": token},
                files={"source": f},
                timeout=600,
            )
    data = r.json()
    if "error" in data:
        return {"ok": False, "message": _err_text(data)}
    post_id = data.get("id") or data.get("post_id", "")
    return {"ok": True, "message": "Gepostet.", "url": f"https://facebook.com/{post_id}"}


def _ig_post(m, media_path, title, caption):
    token = m["page_access_token"]
    ig_id = m["instagram_user_id"]
    text = f"{title}\n\n{caption}".strip()

    base = (m.get("public_base_url") or "").rstrip("/")
    if media_path is None:
        return {"ok": False, "message": "Instagram braucht ein Video oder Bild."}
    if not base:
        return {
            "ok": False,
            "message": "Instagram verlangt eine öffentliche Medien-URL, aber der Tunnel "
            "läuft nicht. Sendezentrale über Sendezentrale.bat starten; die Datei "
            "cloudflared.exe muss im Projektordner liegen.",
        }

    media_url = f"{base}/uploads/{media_path.name}"
    is_video = str(media_path).lower().endswith((".mp4", ".mov"))
    params = {"caption": text, "access_token": token}
    if is_video:
        params.update({"media_type": "REELS", "video_url": media_url})
    else:
        params["image_url"] = media_url

    r = requests.post(f"{GRAPH}/{ig_id}/media", data=params, timeout=60).json()
    if "error" in r:
        return {"ok": False, "message": _err_text(r)}
    container_id = r["id"]

    import time

    for _ in range(30):
        s = requests.get(
            f"{GRAPH}/{container_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=30,
        ).json()
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            return {"ok": False, "message": "Instagram konnte das Medium nicht verarbeiten."}
        time.sleep(5)

    pub = requests.post(
        f"{GRAPH}/{ig_id}/media_publish",
        data={"creation_id": container_id, "access_token": token},
        timeout=60,
    ).json()
    if "error" in pub:
        return {"ok": False, "message": _err_text(pub)}
    return {"ok": True, "message": "Gepostet.", "url": None}


def post(cfg, platform, media_path, title, caption):
    m = cfg["meta"]
    if platform == "facebook":
        return _fb_post(m, media_path, title, caption)
    return _ig_post(m, media_path, title, caption)
