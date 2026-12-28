# Änderungen

## 1.3.2 (28.12.2026)

**Neu**
- Knopf „Info & Impressum“: Herausgeber, Version, Datenschutz und Lizenzen
- Lizenz festgelegt: GPL-3.0 oder Download-Lizenz, nach Wahl (`LICENSE`, `LIZENZ-DOWNLOAD.md`)
- `NOTICE.md` mit allen Fremdbibliotheken und ihren Lizenzen

**Behoben**
- Das Fenster „Noch nicht bereit“ stand immer unten auf der Seite, auch wenn es geschlossen war.

## 1.3.1 (23.12.2026)

**Behoben**
- Threads: Schlug der Token-Tausch fehl, wurde ein kurzlebiges Token als „bereits langlebig“ gespeichert und war nach einer Stunde tot. Jetzt wird nur gespeichert, was nachweislich langlebig ist (verlängerbar oder laut Threads noch länger als 2 Tage gültig).
- Threads zeigte „bereit“, obwohl das Token abgelaufen war.
- Geheimcodes werden vor dem Speichern geprüft (32 Zeichen, Meta und Threads verschieden). Der Browser setzt dort keine Passwörter mehr ein.

**Neu**
- Startskript für Linux (`sendezentrale.sh`), automatische Tests

## 1.3.0 (14.12.2026)
- Zugänge in der Oberfläche einrichten, Bereitschaftsanzeige je Kanal
