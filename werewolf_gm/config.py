"""Environment/config loading for the Werewolf GM.

Reads from real environment first, then ./.env (same precedence the caspian-sdk
itself uses). No secrets are hard-coded; see .env.example for the full list.
"""

from __future__ import annotations

import os
from pathlib import Path


def _load_dotenv() -> None:
    """Populate os.environ from ./.env for any keys not already set.

    We keep this tiny and dependency-free (python-dotenv is fine too, but this
    guarantees the same file the SDK reads is honored even if it isn't installed).
    """
    path = Path.cwd() / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


# --- Caspian ---------------------------------------------------------------
CASPIAN_API_KEY = os.environ.get("CASPIAN_API_KEY")
CASPIAN_BASE_URL = os.environ.get("CASPIAN_BASE_URL", "https://api.trycaspianai.com")

# --- Channels --------------------------------------------------------------
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")  # optional: own bot
DISCORD_DISPLAY_NAME = os.environ.get("DISCORD_DISPLAY_NAME", "Werewolf GM")

# Optional: pin the public Discord conversation id. If unset, the engine
# captures it automatically from the first Discord message it sees.
PUBLIC_CONV_ID = os.environ.get("PUBLIC_CONV_ID")

# --- Inference (Featherless.ai) --------------------------------------------
FEATHERLESS_API_KEY = os.environ.get("FEATHERLESS_API_KEY")
FEATHERLESS_BASE_URL = os.environ.get(
    "FEATHERLESS_BASE_URL", "https://api.featherless.ai/v1"
)
FEATHERLESS_MODEL = os.environ.get(
    "FEATHERLESS_MODEL", "meta-llama/Meta-Llama-3.1-8B-Instruct"
)

# --- Game tuning -----------------------------------------------------------
MIN_PLAYERS = int(os.environ.get("WEREWOLF_MIN_PLAYERS", "5"))
