# Sendezentrale — Timer und Kanalsperre

## Einbau (einmalig, 5 Minuten)

1. Sendezentrale beenden (Enter im schwarzen Fenster).
2. Diese Dateien in den Projektordner kopieren und vorhandene überschreiben:
   - `main.py` (ersetzt die alte)
   - `poster.py` und `scheduler.py` (neu)
   - `platforms/youtube.py` (ersetzt die alte, jetzt mit Kanalsperre)
   - `config.example.json`, `.env.example`, `.gitignore` (Vorlagen für GitHub)
3. In deiner `config.json` im Abschnitt `"youtube"` diese Zeile ergänzen
   (Komma an die Zeile davor nicht vergessen):
   ```json
   "channel_id": "UC…deine Kanal-ID…"
   ```
4. Sendezentrale starten. Im schwarzen Fenster erscheint:
   `[Timer 14:05:00] gestartet — prüft alle 60 Sekunden geplant/plan.json`
5. Einmal YouTube neu anmelden: In der Oberfläche bei YouTube „Prüfen“ klicken
   oder im Browser `http://127.0.0.1:8000/api/verify/youtube` öffnen.
   Google fragt jetzt zusätzlich nach dem Leserecht (für die Kanalprüfung).
   Bei der Kontoauswahl den Kanal wählen, auf den gepostet werden soll. Antwort danach:
   „Verbunden mit Kanal „…“ — Kanalsperre aktiv.“

## Kanalsperre

Steht `channel_id` in der config.json, prüft die Sendezentrale vor **jedem**
YouTube-Upload, ob der angemeldete Kanal genau dieser ist. Bei einem anderen
Kanal (z. B. dein privater) wird nichts hochgeladen, die Meldung nennt den Kanal.
Lösung dann: `data/youtube_token.json` löschen, neu anmelden, richtigen Kanal wählen.

## Einen Post planen — in der Oberfläche (empfohlen)

1. Medium hineinziehen, Titel und Text eingeben, Kanäle anklicken.
2. Unten von **Sofort senden** auf **Planen** umschalten.
3. Datum und Uhrzeit wählen, **Planen** klicken.
4. Der Eintrag erscheint rechts unter **Geplant**. Das Medium liegt jetzt in
   `geplant/medien/`, der Eintrag in `geplant/plan.json`.
5. Nach einem Fehler: **Erneut versuchen** (postet sofort, nur die fehlenden
   Kanäle). **Löschen** braucht zwei Klicks und räumt das Medium mit auf.

Die Liste aktualisiert sich alle 30 Sekunden von selbst.

## Einen Post planen — von Hand in plan.json

1. Medium nach `geplant/medien/` legen, z. B. `clip.mp4`.
2. `geplant/plan.json` öffnen und einen Eintrag ergänzen:

```json
{
  "posts": [
    {
      "id": "clip-montag",
      "when": "2026-12-14 18:30",
      "media": "clip.mp4",
      "channels": ["facebook", "instagram", "youtube_shorts"],
      "title": "Titel",
      "caption": "Beschreibung #hashtag",
      "status": "geplant"
    }
  ]
}
```

| Feld | Bedeutung |
| --- | --- |
| `id` | Frei wählbar, muss eindeutig sein. Neuer Post = neue id. |
| `when` | Ortszeit `JJJJ-MM-TT HH:MM` |
| `media` | Dateiname in `geplant/medien/`. Weglassen = reiner Text (Facebook, Threads). |
| `channels` | `facebook`, `instagram`, `threads`, `youtube`, `youtube_shorts`, `tiktok` |
| `status` | Immer `"geplant"` eintragen, den Rest erledigt der Timer |

Mehrere Einträge werden durch ein Komma getrennt; nach dem letzten kommt keins.

## Was der Timer einträgt

| Status | Bedeutung | Was tun |
| --- | --- | --- |
| `geplant` | wartet auf seinen Zeitpunkt | nichts |
| `läuft` | wird gerade gepostet | nichts |
| `gepostet` | alle Kanäle erledigt | nichts; Medium liegt jetzt in `geplant/gepostet/` |
| `fehler: …` | Grund steht dahinter | Ursache beheben, Status wieder auf `geplant` setzen |
| `fehler: nicht bereit — …` | Ein Kanal war zum Sendezeitpunkt unvollständig (z. B. Tunnel aus, Token abgelaufen). Es wurde **nichts** gesendet. | In „Zugänge“ ergänzen, dann **Erneut versuchen** |

Zusätzlich schreibt der Timer `erledigt` (Kanäle, die geklappt haben) und
`ergebnisse` (Links bzw. Meldungen) in den Eintrag.

**Wiederholen nach Fehler:** Status auf `geplant` setzen. Es werden **nur** die
Kanäle erneut versucht, die noch nicht unter `erledigt` stehen. Kein Doppelpost.

**Verpasst:** Liegt der Zeitpunkt mehr als 12 Stunden zurück (z. B. PC war aus),
postet der Timer nicht mehr, sondern meldet „verpasst“. Grenze änderbar in der
config.json unter `"timer": {"max_verspaetung_stunden": 12}`.

**Doppelpost-Schutz:** Der Timer merkt sich in `data/timer_status.json`, was er
schon gepostet hat. Speicherst du die plan.json mit einem alten Stand (weil sie
im Editor noch offen war), wird trotzdem nichts doppelt gesendet.

**Medien:** Ein Medium für mehrere Einträge bleibt in `geplant/medien/`, bis der
letzte davon gepostet ist. Nach einem Fehler bleibt es ebenfalls liegen.

**YouTube im Timer:** Der Timer kann kein Google-Login-Fenster öffnen (es wäre
nachts niemand da). Ist die Anmeldung abgelaufen, steht im Plan
„YouTube-Anmeldung nötig“ → in der Oberfläche „Prüfen“ klicken, anmelden,
Status wieder auf `geplant`.

## Ansehen ohne Editor

- `http://127.0.0.1:8000/api/plan` — Plan, Medien im Ordner, letzter Durchlauf,
  und eine verständliche Meldung, falls die plan.json einen Tippfehler hat.
- Sofort prüfen statt bis zur nächsten Minute warten: In der Browser-Konsole (F12)
  `fetch('/api/plan/run-now', {method: 'POST'}).then(r => r.json()).then(console.log)`

## Generalprobe (Empfehlung)

1. Tokens erneuern (Dokument „API-Tokens für die Sendezentrale“), Sendezentrale starten.
2. Bei allen Kanälen „Prüfen“: alles grün?
3. Ein Testbild nach `geplant/medien/test.jpg`, Eintrag mit `when` = jetzt + 2 Minuten,
   `channels` = `["facebook"]`.
4. Im schwarzen Fenster zusehen: `„…“ ist fällig → poste auf facebook`, dann `facebook: OK`.
5. plan.json neu öffnen: Status `gepostet`, Bild liegt in `geplant/gepostet/`.
6. Danach dasselbe mit Instagram und YouTube Shorts (Video).
