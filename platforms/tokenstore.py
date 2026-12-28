# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Gemeinsame Ablage für Tokens, die die Sendezentrale selbst erzeugt oder
verlängert hat (Meta-Seiten-Token, Threads-Langzeit-Token).

Regel für alle Kanäle:
    - Ein selbst erzeugter Token liegt in data/<name>.json.
    - Er merkt sich, welcher Token beim Erzeugen in der .env stand ("basis",
      nur als Fingerabdruck, nie im Klartext).
    - Trägst du später einen ANDEREN Token in die .env ein, gilt wieder der
      aus der .env. So gewinnt immer deine letzte bewusste Änderung.
"""
import hashlib
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def fingerprint(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()[:16]


def path(name: str) -> Path:
    return DATA / f"{name}.json"


def load(name: str) -> dict:
    p = path(name)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save(name: str, state: dict) -> None:
    p = path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def valid_for(state: dict, env_token: str, key: str = "access_token") -> bool:
    """Gilt der gespeicherte Token noch für den aktuellen Stand der .env?"""
    return bool(state.get(key)) and state.get("basis") == fingerprint(env_token)


def secret_problem(secret: str, name: str) -> str | None:
    """Meta-Geheimcodes haben immer 32 Zeichen aus 0-9 und a-f. Fängt ab, wenn
    z. B. der Passwortmanager des Browsers ein Passwort ins Feld gesetzt hat."""
    if re.fullmatch(r"[0-9a-fA-F]{32}", secret or ""):
        return None
    return (f"Der {name} sieht falsch aus: Er muss genau 32 Zeichen lang sein (nur 0–9 und a–f), "
            f"eingetragen sind {len(secret or '')} Zeichen. In der Meta-App auf „Anzeigen“ klicken und neu kopieren.")


def mask(token: str) -> str:
    """Für Anzeigen: nur die letzten 4 Zeichen."""
    return f"…{token[-4:]}" if token else ""
