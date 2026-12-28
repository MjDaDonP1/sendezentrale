# Rechtliche Hinweise zur Sendezentrale

**Herausgeber:** ColdFro Games, Marvin Jaenich, Aalen, Deutschland<br>
**Kontakt:** hello@coldfrogames.online · [coldfrogames.online](https://coldfrogames.online)<br>
**Impressum:** <https://coldfrogames.online/impressum.html><br>
**Datenschutz:** <https://coldfrogames.online/datenschutz.html>

Copyright © 2026 Marvin Jaenich (ColdFro Games)

## Lizenz

Die Sendezentrale steht unter zwei Lizenzen. Wer sie nutzt, sucht sich eine davon aus:

1. **GNU General Public License, Version 3 oder später.** Der vollständige Text steht in [LICENSE](LICENSE).
2. **Download-Lizenz von ColdFro Games.** Der Text steht in [LIZENZ-DOWNLOAD.md](LIZENZ-DOWNLOAD.md).

Das Programm wird ohne jede Gewährleistung weitergegeben, soweit das Gesetz das zulässt (Abschnitte 15 bis 17
der GPL, Abschnitt 4 der Download-Lizenz).

## Zusatzbedingungen nach Abschnitt 7 der GPL

Sie gelten für die Teile, die von ColdFro Games stammen, nicht für die Fremdsoftware weiter unten.

1. **Veränderte Fassungen** müssen als verändert erkennbar sein. Sie dürfen ihre Herkunft nicht falsch
   darstellen (Abschnitt 7 c).
2. **Name und Figur:** „ColdFro Games“ und „Marvin Jaenich“ dürfen ohne schriftliche Erlaubnis nicht für
   Werbung verwendet werden (Abschnitt 7 d). Die Lizenz gibt keine Kennzeichenrechte am Namen
   „ColdFro Games“ und an der Figur „Normen“ (Abschnitt 7 e).

Wer das unveränderte Programm weitergibt, darf Name und Figur selbstverständlich darin lassen.

## Fremdsoftware

Nichts davon liegt dem Download bei. Die Python-Bibliotheken lädt `pip install -r requirements.txt` in der
jeweils aktuellen Fassung von [pypi.org](https://pypi.org), die Lizenztexte kommen mit den Paketen auf den PC.

| Bibliothek aus `requirements.txt` | Geprüfter Stand | Lizenz | Quellcode |
| --- | --- | --- | --- |
| FastAPI | 0.139.2 | MIT | [fastapi/fastapi](https://github.com/fastapi/fastapi) |
| Uvicorn | 0.51.0 | BSD-3-Clause | [Kludex/uvicorn](https://github.com/Kludex/uvicorn) |
| python-multipart | 0.0.32 | Apache-2.0 | [Kludex/python-multipart](https://github.com/Kludex/python-multipart) |
| Requests | 2.34.2 | Apache-2.0 | [psf/requests](https://github.com/psf/requests) |
| Google API Client für Python | 2.198.0 | Apache-2.0 | [googleapis/google-api-python-client](https://github.com/googleapis/google-api-python-client) |
| google-auth-oauthlib | 1.4.0 | Apache-2.0 | [googleapis/google-cloud-python](https://github.com/googleapis/google-cloud-python/tree/main/packages/google-auth-oauthlib) |

Diese Bibliotheken laden weitere Pakete nach:

| Lizenz | Pakete |
| --- | --- |
| MIT | annotated-doc, annotated-types, anyio, cffi, charset-normalizer, h11, httplib2, httptools, pydantic, pydantic-core, pyparsing, PyYAML, typing-inspection, urllib3, watchfiles |
| BSD | click, idna, oauthlib, protobuf, pyasn1, pyasn1-modules, pycparser, python-dotenv, starlette, websockets |
| Apache-2.0 | google-api-core, google-auth, google-auth-httplib2, googleapis-common-protos, proto-plus |
| Apache-2.0 oder BSD-3-Clause | cryptography, uritemplate |
| ISC | requests-oauthlib |
| MPL-2.0 | certifi |
| PSF-2.0 | typing-extensions |
| MIT oder Apache-2.0 | uvloop (nur Linux) |

Außerdem benutzt die Sendezentrale:

| Was | Lizenz | Woher |
| --- | --- | --- |
| Python | PSF-2.0 | installierst du selbst, [python.org](https://www.python.org) |
| cloudflared | Apache-2.0 | lädst du selbst, [cloudflare/cloudflared](https://github.com/cloudflare/cloudflared) |
| Schriften Bricolage Grotesque, Inter, IBM Plex Mono | SIL OFL 1.1 | lädt die Oberfläche von [Google Fonts](https://fonts.google.com) |

## Dienste

Für Beiträge gelten die Bedingungen von Facebook, Instagram, Threads und YouTube. Die Namen sind Marken ihrer
Inhaber. Die Sendezentrale ist kein Angebot dieser Firmen.
