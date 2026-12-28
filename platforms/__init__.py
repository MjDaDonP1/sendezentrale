# Copyright (C) 2026 Marvin Jaenich (ColdFro Games) · SPDX-License-Identifier: GPL-3.0-or-later OR LicenseRef-ColdFro-Download
# Plattform-Adapter der Sendezentrale.
# Jeder Adapter stellt bereit:
#   is_configured(cfg, platform) -> bool
#   post(cfg, platform, media_path, title, caption) -> {"ok": bool, "message": str, "url": str|None}
