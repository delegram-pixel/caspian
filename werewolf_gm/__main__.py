"""Entry point: wire one CommClient, connect both channels, register ONE handler.

    python -m werewolf_gm

The single ``@client.on_message`` handler is the whole point of the design: it
does fundamentally different work per channel (private role logic vs. public
day/vote logic) by routing on the message, never by duplicating the handler.
"""

from __future__ import annotations

import logging
import sys

from caspian_sdk import CommClient

from . import config
from .engine import GameEngine


def _connect_channels(client: CommClient) -> None:
    """Bring up Telegram (private) + Discord (public) on one client."""
    if config.TELEGRAM_BOT_TOKEN:
        tg = client.connect_telegram(bot_token=config.TELEGRAM_BOT_TOKEN)
        print("Telegram bot ready:", tg.get("address", tg))
    else:
        print("⚠️  TELEGRAM_BOT_TOKEN not set — private layer is offline.", file=sys.stderr)

    if config.DISCORD_BOT_TOKEN:
        disc = client.connect_discord(bot_token=config.DISCORD_BOT_TOKEN)
        print("Discord bot connected:", disc.get("id", disc))
    else:
        disc = client.install_discord(display_name=config.DISCORD_DISPLAY_NAME)
        url = disc.get("authorize_url", disc)
        print("Discord install — open this URL and pick your server:\n  ", url)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    if not config.CASPIAN_API_KEY:
        sys.exit("CASPIAN_API_KEY is not set. Copy .env.example to .env and fill it in.")

    client = CommClient()  # reads CASPIAN_API_KEY / CASPIAN_BASE_URL
    _connect_channels(client)

    game = GameEngine(client)

    @client.on_message
    def handle(message):  # noqa: D401 — the ONE handler
        game.dispatch(message)

    @client.on_interaction
    def handle_tap(interaction):  # button taps: night picks + lynch votes
        game.dispatch_interaction(interaction)

    print("🐺 Werewolf GM is listening. Players: DM the Telegram bot `join <name>`.")
    client.listen(ack="🐺 the GM heard you…")


if __name__ == "__main__":
    main()
