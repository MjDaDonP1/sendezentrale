#!/bin/sh
# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
# Start unter Linux. Beim ersten Mal wird eine eigene Python-Umgebung angelegt.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv || { echo "Bitte installieren: sudo apt install python3-venv"; exit 1; }
fi
.venv/bin/python -c "import fastapi, uvicorn, multipart, requests, googleapiclient, google_auth_oauthlib" 2>/dev/null \
    || .venv/bin/python -m pip install -r requirements.txt || exit 1
exec .venv/bin/python start.py
