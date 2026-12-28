# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Sendezentrale — Timer (geplantes Posten)
========================================
Prüft jede Minute die Datei geplant/plan.json und postet fällige Einträge
über poster.py, also über denselben Weg wie der Senden-Knopf.

Ordner (werden beim Start automatisch angelegt):
    geplant/plan.json   die Planungsdatei
    geplant/medien/     hier liegen die Videos/Bilder für geplante Posts
    geplant/gepostet/   hierhin wandern Medien, deren Posts alle erledigt sind

Schutz gegen Doppelposts:
    Welche Kanäle eines Eintrags schon erledigt sind, merkt sich der Timer
    zusätzlich in data/timer_status.json. Selbst wenn plan.json mit einem
    alten Stand überschrieben wird (z. B. weil sie im Editor offen war),
    postet der Timer einen Kanal nie zweimal für dieselbe id.
    Wer bewusst noch einmal posten will, vergibt eine neue id.

Nach einem Fehler:
    status steht auf "fehler: <grund>". Setzt du ihn wieder auf "geplant",
    versucht der Timer NUR die Kanäle erneut, die noch nicht geklappt haben.
"""
import json
import os
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

import poster

BASE = Path(__file__).parent
PLAN_DIR = BASE / "geplant"
PLAN_FILE = PLAN_DIR / "plan.json"
MEDIA_DIR = PLAN_DIR / "medien"
DONE_DIR = PLAN_DIR / "gepostet"
STATE_FILE = poster.DATA / "timer_status.json"

CHECK_SECONDS = 60
DEFAULT_MAX_DELAY_HOURS = 12
TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S")

_lock = threading.Lock()
_stop = threading.Event()
_thread = None
_last_run = {"zeit": None, "ergebnis": None}


class PlanError(Exception):
    """plan.json ist kaputt oder hat ein falsches Format."""


def log(msg: str) -> None:
    print(f"[Timer {datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Dateien
# ---------------------------------------------------------------------------
def ensure_dirs() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    DONE_DIR.mkdir(parents=True, exist_ok=True)
    poster.DATA.mkdir(parents=True, exist_ok=True)
    if not PLAN_FILE.exists():
        _write_json(PLAN_FILE, {"posts": []})


def _write_json(path: Path, data) -> None:
    """Schreibt erst in eine Hilfsdatei und tauscht dann aus. So ist die Datei
    nie halb geschrieben, falls genau in dem Moment der Strom ausfällt."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def load_plan() -> dict:
    ensure_dirs()
    text = PLAN_FILE.read_text(encoding="utf-8-sig")  # -sig: verträgt Windows-Editor-BOM
    try:
        plan = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanError(
            f"plan.json ist kein gültiges JSON (Zeile {exc.lineno}, Spalte {exc.colno}): {exc.msg}. "
            "Häufig: fehlendes Komma zwischen zwei Einträgen oder ein Komma zu viel am Ende."
        ) from exc
    if not isinstance(plan, dict) or not isinstance(plan.get("posts"), list):
        raise PlanError('plan.json muss so aufgebaut sein: {"posts": [ ... ]}')
    return plan


def save_plan(plan: dict) -> None:
    _write_json(PLAN_FILE, plan)


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log("WARNUNG: data/timer_status.json war beschädigt und wird neu angelegt.")
    return {}


def save_state(state: dict) -> None:
    _write_json(STATE_FILE, state)


def parse_when(value) -> datetime:
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except ValueError:
            continue
    raise ValueError(f'Zeitangabe „{value}“ nicht lesbar. Format: "JJJJ-MM-TT HH:MM"')


# ---------------------------------------------------------------------------
# Kern: fällige Einträge abarbeiten
# ---------------------------------------------------------------------------
def _fail(entry: dict, reason: str) -> None:
    entry["status"] = f"fehler: {reason}"
    log(f"„{entry.get('id', '?')}“ → fehler: {reason}")


def run_due(now: datetime | None = None) -> dict:
    """Arbeitet alle fälligen Einträge ab. Gibt eine kurze Zusammenfassung zurück.
    Darf jederzeit aufgerufen werden (Timer-Schleife und Knopf „Jetzt prüfen“);
    ein Lock sorgt dafür, dass nie zwei Durchläufe gleichzeitig posten."""
    with _lock:
        now = now or datetime.now()
        summary = {"gepostet": 0, "fehler": 0, "uebersprungen": 0}
        plan = load_plan()
        state = load_state()
        cfg = poster.load_config()
        cfg["_interactive"] = False  # Timer darf kein Login-Fenster öffnen
        max_delay = timedelta(
            hours=float(cfg.get("timer", {}).get("max_verspaetung_stunden", DEFAULT_MAX_DELAY_HOURS))
        )

        ids = [e.get("id") for e in plan["posts"] if isinstance(e, dict)]
        for entry in plan["posts"]:
            if not isinstance(entry, dict) or entry.get("status") != "geplant":
                continue
            pid = str(entry.get("id") or "").strip()

            # --- Prüfungen vor dem Posten ---------------------------------
            if not pid:
                _fail(entry, "id fehlt")
                summary["fehler"] += 1
                continue
            if ids.count(pid) > 1:
                _fail(entry, f"id „{pid}“ kommt mehrfach vor — jede id muss eindeutig sein")
                summary["fehler"] += 1
                continue
            try:
                when = parse_when(entry.get("when"))
            except ValueError as exc:
                _fail(entry, str(exc))
                summary["fehler"] += 1
                continue
            if when > now:
                continue  # noch nicht fällig

            channels = entry.get("channels") or []
            if not isinstance(channels, list) or not channels:
                _fail(entry, "keine Kanäle angegeben")
                summary["fehler"] += 1
                continue
            unknown = [c for c in channels if c not in poster.ADAPTERS]
            if unknown:
                _fail(entry, f"unbekannter Kanal: {', '.join(unknown)}")
                summary["fehler"] += 1
                continue

            done = set(state.get(pid, {}).get("erledigt", []))
            todo = [c for c in channels if c not in done]
            if not todo:
                # Schon komplett gepostet (z. B. plan.json wurde mit altem Stand
                # überschrieben). Nicht erneut posten, nur Status reparieren.
                entry["status"] = "gepostet"
                entry["erledigt"] = [c for c in channels if c in done]
                summary["uebersprungen"] += 1
                log(f"„{pid}“ war bereits gepostet — nicht erneut gesendet.")
                continue

            if now - when > max_delay:
                _fail(
                    entry,
                    f"verpasst — Zeitpunkt lag mehr als {max_delay.total_seconds() / 3600:g} Std. "
                    "zurück. Zum Nachholen „when“ anpassen und status auf „geplant“ setzen.",
                )
                summary["fehler"] += 1
                continue

            media_name = (entry.get("media") or "").strip()
            src = None
            if media_name:
                src = MEDIA_DIR / Path(media_name).name
                if not src.is_file():
                    _fail(entry, f"Medium „{media_name}“ nicht in geplant/medien gefunden")
                    summary["fehler"] += 1
                    continue

            # --- Vollständig? Sonst nichts senden, sondern genau sagen, was fehlt
            problems = poster.check_post(cfg, todo, media_name or None,
                                         entry.get("title", ""), entry.get("caption", ""), live=True)
            if problems:
                _fail(entry, "nicht bereit — " + poster.describe_problems(problems))
                summary["fehler"] += 1
                continue

            # --- Posten: Kanal für Kanal, Fortschritt sofort sichern ------
            entry["status"] = "läuft"
            save_plan(plan)
            log(f"„{pid}“ ist fällig → poste auf {', '.join(todo)}")

            staged = poster.stage_media(src) if src else None
            title = entry.get("title", "")
            caption = entry.get("caption", "")
            results = {}
            for ch in todo:
                res = poster.post_one(cfg, ch, staged, title, caption)
                results[ch] = res
                if res.get("ok"):
                    done.add(ch)
                    state.setdefault(pid, {})["erledigt"] = sorted(done)
                    save_state(state)
                log(f"  {ch}: {'OK' if res.get('ok') else 'FEHLER'} — {res.get('message')}")

            entry["erledigt"] = [c for c in channels if c in done]
            entry["ergebnisse"] = {
                ch: (r.get("url") or r.get("message")) for ch, r in results.items()
            }
            entry["zuletzt_versucht"] = now.isoformat(timespec="minutes")
            failed = [ch for ch in todo if not results[ch].get("ok")]
            if failed:
                entry["status"] = "fehler: " + "; ".join(
                    f"{ch}: {results[ch].get('message')}" for ch in failed
                )
                summary["fehler"] += 1
            else:
                entry["status"] = "gepostet"
                summary["gepostet"] += 1

            poster.add_history(
                title, caption, media_name or None, results, source="timer", plan_id=pid
            )
            save_plan(plan)

        _archive_media(plan)
        save_plan(plan)
        _last_run["zeit"] = now.isoformat(timespec="seconds")
        _last_run["ergebnis"] = summary
        return summary


def _archive_media(plan: dict) -> None:
    """Verschiebt Medien nach geplant/gepostet, sobald ALLE Einträge, die sie
    nutzen, gepostet sind. Ein Medium für mehrere Posts bleibt also liegen,
    bis der letzte davon erledigt ist. Nach einem Fehler bleibt es ebenfalls
    liegen, damit ein neuer Versuch möglich ist."""
    usage: dict[str, list[str]] = {}
    for e in plan["posts"]:
        if isinstance(e, dict) and e.get("media"):
            usage.setdefault(Path(e["media"]).name, []).append(str(e.get("status", "")))
    for name, statuses in usage.items():
        src = MEDIA_DIR / name
        if not src.is_file() or any(s != "gepostet" for s in statuses):
            continue
        target = DONE_DIR / name
        n = 1
        while target.exists():
            target = DONE_DIR / f"{src.stem}_{n}{src.suffix}"
            n += 1
        shutil.move(str(src), str(target))
        log(f"Medium „{name}“ nach geplant/gepostet verschoben.")


def recover_interrupted() -> None:
    """Steht ein Eintrag beim Start noch auf „läuft“, wurde das Programm mitten
    im Posten beendet. Der Timer postet dann NICHT blind erneut, sondern
    markiert den Eintrag, damit du nachsehen kannst."""
    with _lock:
        try:
            plan = load_plan()
        except PlanError as exc:
            log(f"WARNUNG: {exc}")
            return
        changed = False
        for e in plan["posts"]:
            if isinstance(e, dict) and e.get("status") == "läuft":
                e["status"] = (
                    "fehler: unterbrochen — Programm wurde während des Postens beendet. "
                    "Kanäle unter „erledigt“ sind sicher gepostet. Zum Fortsetzen status "
                    "auf „geplant“ setzen; erledigte Kanäle werden übersprungen."
                )
                changed = True
        if changed:
            save_plan(plan)


# ---------------------------------------------------------------------------
# Hintergrund-Schleife
# ---------------------------------------------------------------------------
def _loop() -> None:
    log(f"gestartet — prüft alle {CHECK_SECONDS} Sekunden {PLAN_FILE.relative_to(BASE)}")
    while not _stop.is_set():
        try:
            poster.maintenance()  # z. B. Threads-Token rechtzeitig verlängern
        except Exception as exc:
            log(f"Pflege fehlgeschlagen: {exc!r}")
        try:
            run_due()
        except PlanError as exc:
            log(f"WARNUNG: {exc}")
        except Exception as exc:  # die Schleife darf nie sterben
            log(f"Unerwarteter Fehler: {exc!r}")
        _stop.wait(CHECK_SECONDS)


def start() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    ensure_dirs()
    recover_interrupted()
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="sendezentrale-timer", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()


# ---------------------------------------------------------------------------
# Bearbeiten über die Oberfläche (immer unter demselben Lock wie der Timer)
# ---------------------------------------------------------------------------
def add_entry(entry: dict) -> dict:
    with _lock:
        plan = load_plan()
        plan["posts"].append(entry)
        save_plan(plan)
    log(f"„{entry['id']}“ geplant für {entry['when']} → {', '.join(entry['channels'])}")
    return entry


def delete_entry(pid: str) -> tuple[bool, str]:
    with _lock:
        plan = load_plan()
        matches = [e for e in plan["posts"] if isinstance(e, dict) and e.get("id") == pid]
        if not matches:
            return False, "Eintrag nicht gefunden."
        if any(e.get("status") == "läuft" for e in matches):
            return False, "Wird gerade gepostet und kann nicht gelöscht werden."
        plan["posts"] = [e for e in plan["posts"] if not (isinstance(e, dict) and e.get("id") == pid)]
        # Medien, die die Oberfläche selbst abgelegt hat, mit aufräumen —
        # aber nur, wenn kein anderer Eintrag sie noch braucht.
        for e in matches:
            name = Path(e.get("media") or "").name
            if not name or not e.get("von_oberflaeche"):
                continue
            still_used = any(
                isinstance(o, dict) and Path(o.get("media") or "").name == name for o in plan["posts"]
            )
            if not still_used and (MEDIA_DIR / name).is_file():
                (MEDIA_DIR / name).unlink()
        save_plan(plan)
    log(f"„{pid}“ gelöscht.")
    return True, "Gelöscht."


def retry_entry(pid: str, now: datetime | None = None) -> tuple[bool, str]:
    """Setzt einen fehlgeschlagenen Eintrag zurück auf „geplant“. Liegt sein
    Zeitpunkt in der Vergangenheit, wird er auf jetzt gesetzt. Bereits
    erledigte Kanäle werden beim nächsten Durchlauf übersprungen."""
    now = now or datetime.now()
    with _lock:
        plan = load_plan()
        found = False
        for e in plan["posts"]:
            if isinstance(e, dict) and e.get("id") == pid:
                found = True
                if not str(e.get("status", "")).startswith("fehler"):
                    return False, "Nur fehlgeschlagene Einträge können wiederholt werden."
                try:
                    if parse_when(e.get("when")) < now:
                        e["when"] = now.strftime("%Y-%m-%d %H:%M")
                except ValueError:
                    e["when"] = now.strftime("%Y-%m-%d %H:%M")
                e["status"] = "geplant"
        if not found:
            return False, "Eintrag nicht gefunden."
        save_plan(plan)
    log(f"„{pid}“ wird erneut versucht.")
    return True, "Wird erneut versucht."


def run_now_in_background() -> None:
    """Startet einen Durchlauf sofort, ohne dass die Anfrage darauf warten muss."""
    def _run():
        try:
            run_due()
        except Exception as exc:
            log(f"Sofort-Durchlauf fehlgeschlagen: {exc!r}")
    threading.Thread(target=_run, daemon=True).start()


def overview() -> dict:
    """Für /api/plan: Plan, vorhandene Medien und letzter Durchlauf."""
    ensure_dirs()
    result = {
        "posts": [],
        "medien": sorted(p.name for p in MEDIA_DIR.iterdir() if p.is_file()),
        "letzter_durchlauf": _last_run,
        "timer_aktiv": bool(_thread and _thread.is_alive()),
        "fehler": None,
    }
    try:
        result["posts"] = load_plan()["posts"]
    except PlanError as exc:
        result["fehler"] = str(exc)
    return result
