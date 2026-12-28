# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Sendezentrale — Social-Media-Crossposting-Tool
FastAPI-Backend: nimmt Video/Bild + Text entgegen und postet auf gewählte Kanäle.
Dazu läuft im Hintergrund der Timer (scheduler.py) für geplante Posts.

Start:  python start.py   (oder Doppelklick auf Sendezentrale.bat)
Dann im Browser: http://127.0.0.1:8000
"""
import asyncio
import base64
import json
import mimetypes
import secrets as _secrets
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

import poster
import scheduler
from platforms import tokenstore
from poster import ADAPTERS, UPLOADS, load_config, load_env

BASE = Path(__file__).parent
VERSION = "1.3.2"
RELEASED = "28.12.2026"


def _quiet_connection_resets(loop) -> None:
    """Windows meldet „WinError 10054“, wenn ein Browser oder Startskript eine
    Verbindung abrupt schließt. Das ist harmlos, erzeugt aber einen langen
    Traceback im Fenster. Diese Meldungen werden hier ausgeblendet; alle
    anderen Fehler erscheinen weiterhin."""
    default = loop.get_exception_handler()

    def handler(lp, context):
        if isinstance(context.get("exception"), ConnectionResetError):
            return
        if default:
            default(lp, context)
        else:
            lp.default_exception_handler(context)

    loop.set_exception_handler(handler)


@asynccontextmanager
async def lifespan(_app):
    _quiet_connection_resets(asyncio.get_running_loop())
    # Timer startet automatisch mit dem Server und stoppt mit ihm.
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="Sendezentrale", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Passwortschutz für die Oberfläche und alle API-Endpunkte.
# WICHTIG: /uploads/* und /robots.txt bleiben OHNE Passwort erreichbar,
# denn Instagram muss die Medien anonym abholen können — sonst Fehler 9004.
# Das Passwort steht als APP_PASSWORD in der .env-Datei.
# Ist dort KEIN Passwort gesetzt, bleibt die App offen.
# ---------------------------------------------------------------------------
@app.middleware("http")
async def password_protect(request, call_next):
    path = request.url.path
    if path.startswith("/uploads") or path in ("/robots.txt", "/favicon.ico"):
        return await call_next(request)
    password = load_env().get("APP_PASSWORD", "")
    if password:
        header = request.headers.get("Authorization", "")
        ok = False
        if header.startswith("Basic "):
            try:
                decoded = base64.b64decode(header[6:]).decode("utf-8", "replace")
                _, _, given = decoded.partition(":")
                ok = _secrets.compare_digest(given, password)
            except Exception:
                ok = False
        if not ok:
            return Response(
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Sendezentrale"'},
            )
    return await call_next(request)


@app.get("/api/version")
def version():
    """Welche Version läuft, und aus welchem Ordner? Die Oberfläche zeigt das
    oben an; start.py prüft damit, dass kein alter Server antwortet."""
    return {"version": VERSION, "datum": RELEASED, "ordner": str(BASE.resolve())}


# ---------------------------------------------------------------------------
# Zugänge: kurzlebige Tokens in dauerhafte umwandeln
# Nur direkt am PC erlaubt — nie über die öffentliche Tunnel-Adresse, damit
# Tokens nicht über das Internet in die Sendezentrale getippt werden.
# ---------------------------------------------------------------------------
def _via_tunnel(request) -> bool:
    h = request.headers
    return bool(h.get("cf-connecting-ip") or h.get("cf-ray") or h.get("x-forwarded-for"))


def _local_only(request):
    if _via_tunnel(request):
        return JSONResponse(
            {"ok": False, "message": "Zugänge lassen sich nur direkt am PC über "
             "http://127.0.0.1:8000 einrichten, nicht über die Tunnel-Adresse."},
            status_code=403,
        )
    return None


@app.get("/api/tokens/status")
def tokens_status():
    cfg = load_config()
    from platforms import meta, threads
    return {"meta": meta.token_status(cfg), "threads": threads.token_status(cfg)}


@app.post("/api/tokens/{kanal}")
def tokens_setup(kanal: str, request: Request, token: str = Form("")):
    blocked = _local_only(request)
    if blocked:
        return blocked
    from platforms import meta, threads
    cfg = load_config()
    if kanal == "meta":
        res = meta.setup_from_token(cfg, token)
    elif kanal == "threads":
        res = threads.setup_from_token(cfg, token)
    else:
        return JSONResponse({"ok": False, "message": "Unbekannter Kanal."}, status_code=404)
    return JSONResponse(res, status_code=200 if res["ok"] else 400)


@app.get("/api/ready")
def ready():
    """Pro Kanal: bereit ja/nein, was fehlt, Hinweise. Für die Kanal-Anzeige."""
    cfg = load_config()
    out = {ch: poster.readiness(cfg, ch) for ch in ADAPTERS}
    out["_tunnel"] = bool(cfg.get("meta", {}).get("public_base_url"))
    return out


def _ending(value: str) -> str:
    return f"…{value[-4:]}" if value else ""


@app.get("/api/setup")
def setup_status():
    """Was ist eingetragen? Geheimcodes nur als „gesetzt …abcd“, nie im Klartext."""
    env = load_env()
    cfg = load_config()
    yt = cfg.get("youtube", {})
    secret = yt.get("client_secret_file") or ""
    return {
        "meta": {"app_id": env.get("META_APP_ID", ""),
                 "app_secret": _ending(env.get("META_APP_SECRET", "")),
                 "page_id": env.get("META_PAGE_ID", "")},
        "threads": {"app_secret": _ending(env.get("THREADS_APP_SECRET", ""))},
        "youtube": {"client_secret": bool(secret and Path(secret).exists()),
                    "channel_id": yt.get("channel_id", ""),
                    "privacy": yt.get("privacy", "public"),
                    "angemeldet": Path(yt.get("token_file", "data/youtube_token.json")).exists()},
    }


def _clean(value: str) -> str:
    return (value or "").strip()


def _bad_secret(secret: str, name: str, other_key: str):
    """Fehlertext, falls der Geheimcode nicht stimmen kann, sonst None."""
    problem = tokenstore.secret_problem(secret, name)
    if not problem and secret == load_env().get(other_key, ""):
        problem = ("Meta-App und Threads haben zwei VERSCHIEDENE Geheimcodes — hier steht zweimal "
                   "derselbe. Bitte den passenden kopieren.")
    return problem


@app.post("/api/setup/meta")
def setup_meta(request: Request, app_id: str = Form(""), app_secret: str = Form(""), page_id: str = Form("")):
    blocked = _local_only(request)
    if blocked:
        return blocked
    app_id, app_secret, page_id = _clean(app_id), _clean(app_secret), _clean(page_id)
    if app_id and not app_id.isdigit():
        return JSONResponse({"ok": False, "message": "Die App-ID besteht nur aus Ziffern."}, status_code=400)
    if page_id and not page_id.isdigit():
        return JSONResponse({"ok": False, "message": "Die Seiten-ID besteht nur aus Ziffern."}, status_code=400)
    updates = {"META_APP_ID": app_id, "META_PAGE_ID": page_id}
    if app_secret:  # leer = unverändert lassen
        problem = _bad_secret(app_secret, "Meta-App-Geheimcode", "THREADS_APP_SECRET")
        if problem:
            return JSONResponse({"ok": False, "message": problem}, status_code=400)
        updates["META_APP_SECRET"] = app_secret
    try:
        poster.update_env(updates)
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    return {"ok": True, "message": "Gespeichert. Als Nächstes das Token umwandeln."}


@app.post("/api/setup/threads")
def setup_threads(request: Request, app_secret: str = Form("")):
    blocked = _local_only(request)
    if blocked:
        return blocked
    app_secret = _clean(app_secret)
    if not app_secret:
        return JSONResponse({"ok": False, "message": "Bitte den Threads-App-Geheimcode eingeben."}, status_code=400)
    problem = _bad_secret(app_secret, "Threads-App-Geheimcode", "META_APP_SECRET")
    if problem:
        return JSONResponse({"ok": False, "message": problem}, status_code=400)
    try:
        poster.update_env({"THREADS_APP_SECRET": app_secret})
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    return {"ok": True, "message": "Gespeichert. Als Nächstes das Token umwandeln."}


@app.post("/api/setup/youtube")
def setup_youtube(request: Request, file: UploadFile = File(None),
                  channel_id: str = Form(""), privacy: str = Form("public")):
    blocked = _local_only(request)
    if blocked:
        return blocked
    channel_id, privacy = _clean(channel_id), _clean(privacy)
    if channel_id and not (channel_id.startswith("UC") and len(channel_id) == 24):
        return JSONResponse({"ok": False, "message": "Eine YouTube-Kanal-ID beginnt mit „UC“ und hat "
                             "24 Zeichen (YouTube Studio → Einstellungen → Kanal → Erweitert)."}, status_code=400)
    if privacy not in ("public", "unlisted", "private"):
        return JSONResponse({"ok": False, "message": "Unbekannte Sichtbarkeit."}, status_code=400)
    notes = []
    values = {"channel_id": channel_id, "privacy": privacy}
    if file and file.filename:
        try:
            data = json.loads(file.file.read().decode("utf-8"))
            client = data.get("installed") or data.get("web") or {}
            new_id = client["client_id"]
            client["client_secret"]
        except Exception:
            return JSONResponse({"ok": False, "message": "Das ist keine gültige client_secret-Datei aus der "
                                 "Google Cloud Console (Clients → Desktop-App → JSON herunterladen)."},
                                status_code=400)
        target = BASE / "client_secret.json"
        old_id = None
        if target.exists():
            try:
                old = json.loads(target.read_text(encoding="utf-8"))
                old_id = (old.get("installed") or old.get("web") or {}).get("client_id")
            except Exception:
                pass
        target.write_text(json.dumps(data, indent=2), encoding="utf-8")
        values.update({"client_secret_file": "client_secret.json", "token_file": "data/youtube_token.json"})
        token = BASE / "data" / "youtube_token.json"
        if old_id and old_id != new_id and token.exists():
            token.unlink()  # gehört zum alten OAuth-Client und würde nicht mehr funktionieren
            notes.append("Alte Google-Anmeldung entfernt, weil eine neue Client-Datei hochgeladen wurde.")
    poster.update_config("youtube", values)
    cfg = load_config()
    yt_cfg = cfg.get("youtube", {})
    if channel_id and Path(yt_cfg.get("token_file", "data/youtube_token.json")).exists():
        notes.append("Kanalsperre neu: einmal „Bei Google anmelden“ klicken.")
    return {"ok": True, "message": " ".join(["Gespeichert."] + notes)}


@app.post("/api/setup/youtube/login")
def setup_youtube_login(request: Request):
    """Öffnet am PC das Google-Anmeldefenster und prüft danach den Kanal."""
    blocked = _local_only(request)
    if blocked:
        return blocked
    cfg = load_config()
    from platforms import youtube
    if not youtube.is_configured(cfg, "youtube"):
        return JSONResponse({"ok": False, "message": "Erst die client_secret.json hochladen."}, status_code=400)
    try:
        return youtube.verify(cfg, "youtube")
    except Exception as exc:
        return JSONResponse({"ok": False, "message": f"Anmeldung fehlgeschlagen: {exc}"}, status_code=400)


@app.get("/api/status")
def status():
    """Welche Plattformen sind konfiguriert (Schlüssel vorhanden)?"""
    cfg = load_config()
    return {name: adapter.is_configured(cfg, name) for name, adapter in ADAPTERS.items()}


@app.get("/api/verify/{platform}")
def verify(platform: str):
    """Prüft die Verbindung zu einer Plattform, ohne etwas zu posten."""
    cfg = load_config()
    adapter = ADAPTERS.get(platform)
    if adapter is None:
        return {"ok": False, "message": "Unbekannte Plattform."}
    if not adapter.is_configured(cfg, platform):
        hint = ""
        if not poster.CONFIG_FILE.exists() and (BASE / "config.example.json").exists():
            hint = " Tipp: config.json fehlt — kopiere config.example.json zu config.json."
        return {
            "ok": False,
            "message": f"Nicht konfiguriert — Zugangsdaten fehlen in .env bzw. config.json.{hint}",
        }
    if hasattr(adapter, "verify"):
        try:
            return adapter.verify(cfg, platform)
        except Exception as exc:
            return {"ok": False, "message": f"Prüfung fehlgeschlagen: {exc}"}
    return {"ok": True, "message": "Schlüssel vorhanden (keine Tiefenprüfung für diese Plattform)."}


@app.post("/api/post")
# Bewusst KEIN async: FastAPI führt synchrone Endpunkte im Thread-Pool aus.
# Dadurch kann der Server WÄHREND eines laufenden Posts parallel /uploads
# ausliefern (Instagram holt das Bild ab) — ein einziger Prozess genügt.
def create_post(
    file: UploadFile = File(None),
    title: str = Form(""),
    caption: str = Form(""),
    platforms: str = Form("[]"),  # JSON-Liste, z.B. ["youtube_shorts","facebook"]
):
    cfg = load_config()
    targets = json.loads(platforms)
    if not targets:
        return JSONResponse({"error": "Keine Plattform ausgewählt."}, status_code=400)
    filename = file.filename if file and file.filename else None
    problems = poster.check_post(cfg, targets, filename, title, caption, live=True)
    if problems:
        return JSONResponse({"error": "Nicht gesendet — es fehlt noch etwas.",
                             "fehlt": problems}, status_code=400)

    media_path = None
    if file and file.filename:
        suffix = Path(file.filename).suffix.lower()
        media_path = UPLOADS / f"{uuid.uuid4().hex}{suffix}"
        with media_path.open("wb") as out:
            shutil.copyfileobj(file.file, out)

    results = poster.post_to_channels(cfg, targets, media_path, title, caption)
    return poster.add_history(
        title, caption, file.filename if file and file.filename else None, results
    )


@app.get("/api/history")
def history():
    return poster.load_history()


# ---------------------------------------------------------------------------
# Timer
# ---------------------------------------------------------------------------
@app.get("/api/plan")
def plan_overview():
    """Zeigt den aktuellen Plan, die Medien in geplant/medien und den letzten
    Timer-Durchlauf."""
    return scheduler.overview()


@app.post("/api/plan/run-now")
def plan_run_now():
    """Prüft den Plan sofort, statt bis zur nächsten vollen Minute zu warten."""
    try:
        return {"ok": True, "ergebnis": scheduler.run_due()}
    except scheduler.PlanError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)


@app.post("/api/plan")
def plan_add(
    file: UploadFile = File(None),
    title: str = Form(""),
    caption: str = Form(""),
    platforms: str = Form("[]"),
    when: str = Form(""),  # aus dem Feld datetime-local: "2026-12-14T18:30"
):
    """Legt einen geplanten Post aus der Oberfläche an. Das Medium wird nach
    geplant/medien kopiert, der Eintrag in plan.json geschrieben."""
    def bad(msg):
        return JSONResponse({"ok": False, "message": msg}, status_code=400)

    try:
        targets = json.loads(platforms)
    except json.JSONDecodeError:
        return bad("Kanalliste unlesbar.")
    if not targets:
        return bad("Keine Plattform ausgewählt.")
    unknown = [t for t in targets if t not in ADAPTERS]
    if unknown:
        return bad(f"Unbekannter Kanal: {', '.join(unknown)}")
    try:
        when_dt = scheduler.parse_when(when)
    except ValueError:
        return bad("Bitte Datum und Uhrzeit wählen.")
    if when_dt < datetime.now() - timedelta(minutes=1):
        return bad("Der Zeitpunkt liegt in der Vergangenheit.")
    if not (file and file.filename) and not (title.strip() or caption.strip()):
        return bad("Ohne Medium braucht der Post wenigstens Text.")
    problems = poster.check_post(load_config(), targets, file.filename if file and file.filename else None,
                                 title, caption, live=False)
    if problems:
        return JSONResponse({"ok": False, "message": "Nicht geplant — es fehlt noch etwas.",
                             "fehlt": problems}, status_code=400)

    scheduler.ensure_dirs()
    media_name = None
    if file and file.filename:
        suffix = Path(file.filename).suffix.lower()
        stem = "".join(c for c in Path(file.filename).stem if c.isalnum() or c in "-_")[:40] or "medium"
        media_name = f"{when_dt:%Y%m%d-%H%M}_{stem}_{uuid.uuid4().hex[:4]}{suffix}"
        with (scheduler.MEDIA_DIR / media_name).open("wb") as out:
            shutil.copyfileobj(file.file, out)

    entry = {
        "id": f"ui-{datetime.now():%m%d-%H%M%S}-{uuid.uuid4().hex[:3]}",
        "when": when_dt.strftime("%Y-%m-%d %H:%M"),
        "channels": targets,
        "title": title,
        "caption": caption,
        "status": "geplant",
        "von_oberflaeche": True,
    }
    if media_name:
        entry["media"] = media_name
    try:
        scheduler.add_entry(entry)
    except scheduler.PlanError as exc:
        return bad(str(exc))
    return {"ok": True, "entry": entry}


@app.delete("/api/plan/{pid}")
def plan_delete(pid: str):
    try:
        ok, msg = scheduler.delete_entry(pid)
    except scheduler.PlanError as exc:
        ok, msg = False, str(exc)
    return JSONResponse({"ok": ok, "message": msg}, status_code=200 if ok else 400)


@app.post("/api/plan/{pid}/retry")
def plan_retry(pid: str):
    try:
        ok, msg = scheduler.retry_entry(pid)
    except scheduler.PlanError as exc:
        ok, msg = False, str(exc)
    if ok:
        scheduler.run_now_in_background()
    return JSONResponse({"ok": ok, "message": msg}, status_code=200 if ok else 400)


# ---------------------------------------------------------------------------
# Oberfläche und Dateien
# ---------------------------------------------------------------------------
@app.get("/")
def index():
    # no-cache: Der Browser holt nach einem Update immer die neue Oberfläche,
    # statt eine alte Fassung aus seinem Zwischenspeicher zu zeigen.
    return FileResponse(BASE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/favicon.ico")
def favicon():
    """Manche Browser fragen trotz <link rel="icon"> nach /favicon.ico."""
    return FileResponse(BASE / "static" / "favicon.svg", media_type="image/svg+xml")


@app.get("/robots.txt")
def robots():
    """Erlaubt allen Crawlern Vollzugriff. Wichtig: Instagram/Facebook rufen vor
    dem Abholen eines Mediums die robots.txt ab; fehlt sie oder blockiert sie,
    verweigern sie den Download (Fehler 9004)."""
    return PlainTextResponse("User-agent: *\nAllow: /\n")


@app.get("/uploads/{filename}")
def serve_upload(filename: str):
    """Liefert hochgeladene Medien aus, mit korrektem Dateityp. Nötig, damit
    Instagram die Datei über public_base_url abrufen kann (sonst Fehler 9004)."""
    # Nur reiner Dateiname; evtl. angehängte Zeichen (%22, Leerzeichen) entfernen.
    clean = Path(filename).name.strip().strip('"').strip()
    safe = UPLOADS / clean
    if not safe.is_file():
        return JSONResponse({"error": "Datei nicht gefunden."}, status_code=404)
    media_type = mimetypes.guess_type(str(safe))[0] or "application/octet-stream"
    return FileResponse(safe, media_type=media_type, headers={"Cache-Control": "public, max-age=3600"})


if __name__ == "__main__":
    # Direkter Start von main.py würde einen zweiten Server ohne Tunnel und
    # ohne Port-Prüfung öffnen. Darum immer über den Launcher starten.
    print("Hinweis: Die Sendezentrale startet über start.py bzw. Sendezentrale.bat.")
    import start

    start.main()
