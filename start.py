# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""
Sendezentrale — Zentraler Launcher
==================================
EIN Befehl startet alles:   python start.py
(oder Doppelklick auf "Sendezentrale.bat")

Was dieses Skript automatisch erledigt:
1. Prüft, ob Port 8000 frei ist (verhindert WinError 10013).
2. Startet cloudflared als Hintergrundprozess und liest dessen Ausgabe live
   mit, bis die trycloudflare.com-URL erscheint.
3. Trägt diese URL selbst in config.json (public_base_url) ein —
   kein Kopieren von Hand mehr.
4. Startet den Uvicorn-Server (ein Prozess genügt, auch für Instagram).
   Mit dem Server startet automatisch der Timer für geplante Posts.
5. Öffnet den Browser mit der Oberfläche.
6. Beim Beenden (Enter, Strg+C oder Fenster schließen): fährt Server UND Tunnel
   sauber herunter, sodass Port 8000 nie blockiert bleibt.

Beim allerersten Start legt das Skript config.json aus config.example.json
an und weist darauf hin, falls die .env (Zugangsdaten, Passwort) fehlt.

Ohne cloudflared im Ordner startet alles trotzdem — nur Instagram ist dann
aus (braucht die öffentliche URL). Facebook/YouTube laufen auch ohne Tunnel.
"""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE = Path(__file__).parent
CONFIG = BASE / "config.json"
PORT = 8000


def find_cloudflared():
    """Findet die cloudflared-Exe im Projektordner (egal wie sie genau heißt)."""
    for p in sorted(BASE.glob("cloudflared*")):
        if not p.is_file() or p.suffix in (".yaml", ".yml", ".deb", ".tgz"):
            continue
        if (p.suffix == ".exe") == (os.name == "nt"):  # .exe nur unter Windows
            return p
    found = shutil.which("cloudflared")  # sonst: fest installiert (Linux/Mac)
    return Path(found) if found else None


def port_free(port: int) -> bool:
    """Ist der Port wirklich frei?
    1) Antwortet dort schon ein Server (z. B. eine alte Sendezentrale aus einem
       anderen Ordner)? Dann belegt.
    2) Exklusiv binden. Unter Windows bewusst NICHT mit SO_REUSEADDR: Das
       erlaubt dort zwei Server auf demselben Port, und der Browser landet
       unbemerkt beim alten."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return False
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:  # Linux/Mac: Verbindungsreste (TIME_WAIT) sollen nicht blockieren
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def find_port_owner(port: int) -> list[str]:
    """Windows: Prozess-IDs, die auf dem Port lauschen (über netstat)."""
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True,
                             text=True, errors="replace", timeout=10).stdout
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3].upper() in ("LISTENING", "ABHÖREN"):
            if parts[4] not in pids and parts[4] != "0":
                pids.append(parts[4])
    return pids


def free_port_interactively(port: int) -> bool:
    """Bietet an, den alten Server zu beenden. True = Port ist danach frei."""
    print(f"[!] Port {port} ist belegt — vermutlich läuft noch eine alte Sendezentrale")
    print("    (anderes Fenster, älterer Ordner oder direkt gestartete main.py).")
    pids = find_port_owner(port)
    if not pids:
        print("    Alle schwarzen Fenster schließen oder ausführen:")
        print("    taskkill /F /IM python.exe")
        return False
    print(f"    Belegt von Prozess {', '.join(pids)}.")
    try:
        answer = input("    Alten Server jetzt beenden? [j/n] ").strip().lower()
    except EOFError:
        answer = "n"
    if answer not in ("j", "ja", "y", "yes"):
        return False
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
    time.sleep(1.5)
    if port_free(port):
        print("    Alter Server beendet.")
        return True
    print("    Port weiterhin belegt. Bitte PC neu starten oder taskkill /F /IM python.exe.")
    return False


def check_identity(password: str) -> None:
    """Fragt den gestarteten Server, aus welchem Ordner er läuft. Antwortet
    eine Sendezentrale aus einem ANDEREN Ordner, gibt es eine klare Warnung."""
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/version")
    if password:
        token = base64.b64encode(f"start:{password}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            info = json.loads(r.read().decode("utf-8"))
    except Exception:
        return
    served = Path(info.get("ordner", "")).resolve()
    if served != BASE.resolve():
        print()
        print("  !!! ACHTUNG: Auf Port 8000 antwortet eine Sendezentrale aus einem ANDEREN Ordner:")
        print(f"      {served}")
        print("      Alle schwarzen Fenster schließen, taskkill /F /IM python.exe, neu starten.")
        print()
    else:
        print(f"      Version {info.get('version')} aus {BASE.name}")


def check_setup() -> str:
    """Erster-Start-Hilfe. Gibt das App-Passwort zurück ("" = keins gesetzt)."""
    example = BASE / "config.example.json"
    if not CONFIG.exists() and example.exists():
        CONFIG.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        print("[i] config.json aus config.example.json angelegt.")

    env = BASE / ".env"
    password = ""
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("APP_PASSWORD="):
                password = line.split("=", 1)[1].strip()
    else:
        print("[!] Keine .env gefunden. Kopiere .env.example zu .env und trage")
        print("    deine Zugangsdaten und ein APP_PASSWORD ein.")
    return password


def set_public_url(url: str):
    cfg = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    cfg.setdefault("meta", {})["public_base_url"] = url
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def drain(pipe):
    """Liest die restliche Prozess-Ausgabe weiter, damit der Puffer nicht
    volläuft und cloudflared einfriert."""
    try:
        for _ in pipe:
            pass
    except Exception:
        pass


def start_tunnel(procs):
    cf = find_cloudflared()
    if not cf:
        print("[i] cloudflared nicht gefunden — Start ohne Tunnel.")
        print("    (Facebook, YouTube und Threads-Text gehen; Instagram und Bilder/Videos")
        print("    auf Threads brauchen den Tunnel.)")
        return None
    print("[1/3] Starte Tunnel ...")
    p = subprocess.Popen(
        [str(cf), "tunnel", "--url", f"http://127.0.0.1:{PORT}", "--protocol", "http2"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    procs.append(p)
    url = None
    deadline = time.time() + 60
    for line in p.stdout:
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
        if m:
            url = m.group(0)
            break
        if time.time() > deadline:
            break
    # Ausgabe im Hintergrund weiterlesen, sonst blockiert cloudflared irgendwann
    threading.Thread(target=drain, args=(p.stdout,), daemon=True).start()
    if url:
        set_public_url(url)
        print(f"      Tunnel bereit: {url}  (automatisch in config.json eingetragen)")
    else:
        print("[!] Keine Tunnel-URL gefunden — Instagram wird nicht funktionieren.")
    return url


def main():
    print("=" * 56)
    print("  SENDEZENTRALE — Start")
    print("=" * 56)

    if not port_free(PORT) and not free_port_interactively(PORT):
        sys.exit(1)

    password = check_setup()

    # Alte Tunnel-Adresse vom letzten Start löschen: Sie gilt nicht mehr, und
    # ohne laufenden Tunnel soll Instagram ehrlich „nicht bereit“ melden.
    set_public_url("")

    procs = []
    try:
        url = start_tunnel(procs)
        if url and not password:
            print()
            print("  !!! ACHTUNG: Kein APP_PASSWORD in der .env gesetzt. !!!")
            print("  Die Oberfläche ist über die Tunnel-Adresse für JEDEN erreichbar,")
            print("  der sie kennt. Bitte Passwort setzen und neu starten.")
            print()

        print("[2/3] Starte Server ...")
        srv = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app",
             "--host", "127.0.0.1", "--port", str(PORT)],
            cwd=str(BASE),
        )
        procs.append(srv)

        # Warten, bis der Server antwortet
        for _ in range(60):
            try:
                # Antwort vollständig lesen und sauber schließen — sonst meldet
                # Windows die abgebrochene Verbindung als WinError 10054.
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/robots.txt", timeout=1) as r:
                    r.read()
                break
            except Exception:
                time.sleep(0.5)
        if srv.poll() is not None:
            print("[!] Der Server ist beim Start abgestürzt — Meldung oben lesen.")
            return
        check_identity(password)

        print("[3/3] Öffne Browser ...")
        webbrowser.open(f"http://127.0.0.1:{PORT}")
        print()
        print("  Sendezentrale läuft. Dieses Fenster OFFEN lassen.")
        print("  Beenden: ENTER drücken (fährt Server und Tunnel sauber herunter)")
        print()
        # Enter statt Strg+C: Strg+C unterbricht auch die .bat und löst dort
        # die Rückfrage „Batchvorgang abbrechen (J/N)?“ aus.
        stop = threading.Event()

        def wait_for_enter():
            try:
                input()
            except (EOFError, OSError):
                return  # keine Tastatur (z. B. automatisch gestartet): nur Strg+C
            stop.set()

        threading.Thread(target=wait_for_enter, daemon=True).start()
        while srv.poll() is None and not stop.is_set():
            time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    finally:
        print("\nFahre herunter ...")
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass
        for p in procs:
            try:
                p.wait(timeout=8)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        print("Beendet — Port ist wieder frei.")


if __name__ == "__main__":
    main()
