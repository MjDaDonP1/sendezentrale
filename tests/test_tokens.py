# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
"""Tests der Token-Verwaltung. Ohne Internet, ohne echte Zugangsdaten.
Aufruf: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from platforms import threads, tokenstore

GOOD = "0123456789abcdef" * 2
DEAD = {"error": {"message": "Session has expired", "code": 190}}
FAIL = {"error": {"message": "abgelehnt", "code": 101}}
ME = {"id": "1", "username": "test"}
NOW = datetime(2026, 12, 23, 12, 0)


def tok(name):
    return {"access_token": name, "expires_in": 60 * 86400}


class ThreadsToken(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(tokenstore, "DATA", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def net(self, exchange=FAIL, refresh=FAIL, me=ME, debug=FAIL):
        self.calls = []

        def get(url, params=None, timeout=None):
            kind = "refresh" if url.endswith("/refresh_access_token") else \
                "exchange" if url.endswith("/access_token") else \
                "debug" if url.endswith("/debug_token") else "me"
            self.calls.append(kind)
            return mock.Mock(json=lambda: {"refresh": refresh, "exchange": exchange, "me": me, "debug": debug}[kind])
        p = mock.patch.object(threads.requests, "get", get)
        p.start()
        self.addCleanup(p.stop)

    def cfg(self, secret=GOOD):
        c = {"threads": {"app_secret": secret, "env_token": ""}}
        threads.apply_stored(c["threads"])
        return c

    def test_tausch_und_verlaengerung(self):
        self.net(exchange=tok("LANG"), refresh=tok("NEU"))
        self.assertTrue(threads.setup_from_token(self.cfg(), "KURZ", NOW)["ok"])
        self.assertEqual(threads._token(self.cfg(), NOW + timedelta(days=6)), "LANG")
        self.assertEqual(threads._token(self.cfg(), NOW + timedelta(days=8)), "NEU")
        self.assertEqual(tokenstore.load("threads_token")["gueltig_bis"][:10], "2027-03-01")

    def test_kurzes_token_wird_nicht_als_langlebig_gespeichert(self):
        self.net()  # Tausch scheitert, /me funktioniert noch
        self.assertFalse(threads.setup_from_token(self.cfg(), "KURZ", NOW)["ok"])
        self.assertEqual(tokenstore.load("threads_token"), {})

    def test_echtes_langlebiges_token_wird_uebernommen(self):
        self.net(refresh=tok("VERLAENGERT"))
        self.assertTrue(threads.setup_from_token(self.cfg(), "LANG", NOW)["ok"])
        self.assertEqual(self.cfg()["threads"]["access_token"], "VERLAENGERT")

    def test_frisches_langlebiges_token_unter_24_std(self):
        ends = int((NOW + timedelta(days=59)).timestamp())
        self.net(debug={"data": {"is_valid": True, "expires_at": ends}})
        self.assertTrue(threads.setup_from_token(self.cfg(), "FRISCH", NOW)["ok"])
        st = tokenstore.load("threads_token")
        self.assertEqual((st["access_token"], st["gueltig_bis"][:10]), ("FRISCH", "2027-02-20"))

    def test_kurzes_token_faellt_auch_beim_ablaufdatum_durch(self):
        ends = int((NOW + timedelta(hours=1)).timestamp())
        self.net(debug={"data": {"is_valid": True, "expires_at": ends}})
        self.assertFalse(threads.setup_from_token(self.cfg(), "KURZ", NOW)["ok"])

    def test_falscher_geheimcode_ohne_netzwerk_abgelehnt(self):
        self.net()
        self.assertFalse(threads.setup_from_token(self.cfg("MeinPasswort12345"), "KURZ", NOW)["ok"])
        self.assertEqual(self.calls, [])

    def test_totes_token_ist_nicht_bereit(self):
        tokenstore.save("threads_token", {"basis": tokenstore.fingerprint(""), "access_token": "ALT"})
        self.net(refresh=DEAD, me=DEAD)
        threads._token(self.cfg(), NOW)
        self.assertFalse(threads.readiness(self.cfg(), "threads")["bereit"])

    def test_fehlschlag_bei_lebendem_token_bleibt_bereit(self):
        tokenstore.save("threads_token", {"basis": tokenstore.fingerprint(""), "access_token": "ALT"})
        self.net()
        threads._token(self.cfg(), NOW)
        self.assertTrue(threads.readiness(self.cfg(), "threads")["bereit"])


if __name__ == "__main__":
    unittest.main()
