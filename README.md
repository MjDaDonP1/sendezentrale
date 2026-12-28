# Sendezentrale

Ein Upload, mehrere Kanäle: Facebook, Instagram, Threads, YouTube, YouTube Shorts —
sofort oder zeitgesteuert. Läuft lokal auf deinem Windows-PC, ohne Abo.
TikTok ist vorbereitet und wird nach der TikTok-App-Prüfung freigeschaltet.

© 2026 Marvin Jaenich (ColdFro Games) · [coldfrogames.online](https://coldfrogames.online) · Lizenz: GPL-3.0 oder Download-Lizenz

## Was du brauchst

- Windows 10/11 oder Linux, mit Python 3.12 (`python --version` in der CMD)
- Eine eigene Meta-App (Facebook-Seite, Instagram-Business- oder Creator-Konto)
- Ein eigenes Google-Cloud-Projekt mit YouTube Data API v3
- Für Threads: den Threads-Anwendungsfall in derselben Meta-App
- `cloudflared.exe` im Projektordner, nötig für Instagram und für Bilder/Videos auf Threads
  (Download: https://github.com/cloudflare/cloudflared/releases)

## Einrichtung

1. Ordner entpacken, CMD darin öffnen:
   ```
   pip install -r requirements.txt
   ```
2. `.env.example` kopieren zu `.env` und darin nur `APP_PASSWORD` setzen.
3. Doppelklick auf **Sendezentrale.bat** (Linux: `sh sendezentrale.sh`), im Browser anmelden (Benutzername egal).
4. Oben rechts **Zugänge** öffnen und nur die Kanäle einrichten, die du nutzt —
   jeder funktioniert auch allein. Die Maske fragt alles Nötige ab
   (App-ID, Geheimcodes, Client-Datei, Kanal-ID, Token) und schreibt es selbst
   in `.env` bzw. `config.json`.

## Bedienung

- **Sofort posten:** Medium hineinziehen, Titel und Text eingeben, Kanäle
  anklicken, **Senden**. Das Ergebnis steht rechts im Sendeprotokoll.
- **Zugänge:** Knopf oben rechts. Pro Kanal zwei Schritte: Zugangsdaten speichern,
  dann das kurzlebige Token umwandeln (Facebook/Instagram → Seiten-Token ohne Ablauf,
  Threads → 60-Tage-Token mit automatischer Verlängerung) bzw. bei YouTube einmal
  bei Google anmelden. Geheimcodes werden nach dem Speichern nie wieder angezeigt.
  Eingaben werden nur direkt am PC angenommen, nicht über die Tunnel-Adresse.
- **Grün = vollständig:** Ein Kanal leuchtet erst grün, wenn alles für einen
  erfolgreichen Post da ist. Fehlt etwas, wird **nichts** gesendet oder geplant —
  ein Hinweisfenster sagt genau, was fehlt. Das gilt auch für den Timer.
- **Verbindung prüfen:** Link unter jedem Kanal — testet die Zugangsdaten,
  ohne etwas zu posten.
- **Geplant posten:** unten auf **Planen** umschalten, Datum und Uhrzeit wählen,
  **Planen** klicken. Rechts unter „Geplant“ stehen alle Einträge mit Status;
  dort lassen sie sich löschen oder nach einem Fehler erneut versuchen.
  Details: `TIMER-ANLEITUNG.md`.
- **Info & Impressum:** Knopf oben rechts. Zeigt Herausgeber, Version, Datenschutz
  und Lizenzen.
- **Beenden:** Enter im schwarzen Fenster. Server und Tunnel fahren sauber herunter.

## Ordnerübersicht

| Datei / Ordner | Zweck |
| --- | --- |
| `Sendezentrale.bat` / `sendezentrale.sh` | Start unter Windows / Linux |
| `tests/` | Automatische Tests: `python -m unittest discover tests` |
| `start.py` | Startet Tunnel, Server und Browser |
| `main.py` | Webserver, Passwortschutz, Schnittstellen der Oberfläche |
| `poster.py` | Gemeinsame Posting-Logik für Oberfläche und Timer |
| `scheduler.py` | Timer für geplante Posts |
| `platforms/` | Ein Adapter je Plattform (Meta, Threads, YouTube, TikTok) |
| `static/index.html` | Die Oberfläche |
| `LICENSE`, `LIZENZ-DOWNLOAD.md`, `NOTICE.md` | Die beiden Lizenzen, Herausgeber und Fremdsoftware |
| `geplant/` | Planungsdatei und Medien für den Timer (entsteht beim Start) |
| `data/` | Uploads, Verlauf, YouTube-Anmeldung, Timer-Status (entsteht beim Start) |
| `.env` | Deine Geheimnisse — **nie teilen oder hochladen** |
| `data/meta_token.json`, `data/threads_token.json` | Von der Sendezentrale erzeugte Tokens — ebenso geheim |
| `config.json` | Deine Einstellungen |

`__pycache__`-Ordner legt Python selbst an. Sie können jederzeit gelöscht werden.

## Häufige Fehler

| Meldung | Lösung |
| --- | --- |
| `Port 8000 ist belegt` / `WinError 10013` | Läuft noch eine alte Sendezentrale. `start.py` bietet an, sie zu beenden (mit `j` bestätigen). Sonst `taskkill /F /IM python.exe` |
| Oberfläche zeigt eine alte Fassung | Oben rechts stehen Version und Ordner. Stimmt der Ordner nicht: alle schwarzen Fenster schließen, `taskkill /F /IM python.exe`, neu starten |
| `Nicht konfiguriert` | Zugangsdaten in `.env` bzw. `client_secret.json` fehlen |
| Instagram: `public_base_url` / Fehler 9004 | `cloudflared.exe` fehlt im Ordner oder Tunnel nicht gestartet |
| `Kanalsperre: Angemeldet ist …` | `data/youtube_token.json` löschen, neu anmelden, richtigen Kanal wählen |
| `YouTube-Anmeldung nötig` | In der Oberfläche bei YouTube „Verbindung prüfen“ klicken und anmelden |
| `Der … Geheimcode sieht falsch aus` | Nicht der Code aus der Meta-App (oft setzt der Browser ein Passwort ein). Neu kopieren: 32 Zeichen, 0–9 und a–f |
| Threads: `Trage diese ID als THREADS_USER_ID …` | Die genannte ID in die `.env` übernehmen, neu starten |
| Oberfläche sieht nach einem Update alt aus, Ordner stimmt | Einmal Strg+F5 im Browser |

## Sicherheit

- Die `.env` enthält Tokens und Passwort. Sie wird nie hochgeladen (`.gitignore`).
- Ohne `APP_PASSWORD` ist die Oberfläche über die Tunnel-Adresse für jeden
  erreichbar, der sie kennt — `start.py` warnt dann deutlich.
- Die Sendezentrale sendet keine Daten an den Entwickler.
- Die Oberfläche lädt ihre Schriften von Google Fonts. Dabei sieht Google deine IP-Adresse.

## Verwendete Software

| | Lizenz |
| --- | --- |
| [FastAPI](https://github.com/fastapi/fastapi) | MIT |
| [Uvicorn](https://github.com/Kludex/uvicorn) | BSD-3-Clause |
| [python-multipart](https://github.com/Kludex/python-multipart), [Requests](https://github.com/psf/requests) | Apache-2.0 |
| [Google API Client](https://github.com/googleapis/google-api-python-client), [google-auth-oauthlib](https://github.com/googleapis/google-cloud-python/tree/main/packages/google-auth-oauthlib) | Apache-2.0 |

Weitere Pakete, geprüfte Stände, cloudflared und Schriften stehen in [NOTICE.md](NOTICE.md).

## Lizenz

Copyright © 2026 Marvin Jaenich (ColdFro Games). Du hast die Wahl zwischen zwei Lizenzen:

- **GNU General Public License v3.0 oder später** (siehe [LICENSE](LICENSE)): Du darfst das Programm nutzen,
  weitergeben und verändern. Wenn du es weitergibst, auch verändert, muss es unter derselben Lizenz bleiben
  und den Quellcode mitliefern. Zu Name und Figur gelten die Zusatzbedingungen in [NOTICE.md](NOTICE.md).
- **Download-Lizenz von ColdFro Games** (siehe [LIZENZ-DOWNLOAD.md](LIZENZ-DOWNLOAD.md)): Du darfst das
  Programm kostenlos nutzen und unverändert weitergeben.

Das Programm kommt ohne Gewährleistung, soweit das Gesetz das zulässt.

## Herausgeber

<img src="static/normen.png" width="96" align="left" alt="Normen, die Pixelfigur von ColdFro Games">

**ColdFro Games** · Marvin Jaenich, Aalen<br>
[hello@coldfrogames.online](mailto:hello@coldfrogames.online) · [coldfrogames.online](https://coldfrogames.online)<br>
[Impressum](https://coldfrogames.online/impressum.html) · [Datenschutz](https://coldfrogames.online/datenschutz.html)
