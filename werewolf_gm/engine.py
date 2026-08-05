"""GameEngine — the deterministic state machine and rule enforcer.

ONE caspian-sdk handler feeds every message into ``dispatch``. Routing is by
channel + conversation, never by copy-pasting the handler per platform:

  * Telegram DMs  -> the PRIVATE layer: lobby joins, secret roles, night actions.
  * Discord room  -> the PUBLIC town square: day discussion and the lynch vote.

The engine owns all authoritative state; the LLM (see narrator.py) only supplies
flavor text and loose-intent parsing, both validated here before they touch state.
"""

from __future__ import annotations

import logging
from enum import Enum

from . import config
from .narrator import narrate, parse_intent
from .roles import assign_roles, check_win, living_names

logger = logging.getLogger("werewolf_gm.engine")


class Phase(Enum):
    LOBBY = "lobby"
    NIGHT = "night"
    DAY = "day"
    ENDED = "ended"


class GameEngine:
    def __init__(self, client):
        self.client = client
        self.phase = Phase.LOBBY
        # The public Discord conversation. Optionally pinned via env; otherwise
        # captured from the first Discord message we see (see _remember_public).
        self.public_conv = config.PUBLIC_CONV_ID
        # conversation_id -> {"name", "role", "alive", "sender_key"}
        self.players: dict[str, dict] = {}
        # Bind a Discord sender identity to the player who enrolled on Telegram.
        # sender_key -> player conversation_id
        self.discord_binds: dict[str, str] = {}
        self.night: dict[str, str] = {}
        self.votes: dict[str, str] = {}  # voter_conv_id -> target name
        self.round = 0

    # ---- proactive senders ------------------------------------------------
    def say_public(self, text: str, **kw) -> None:
        """Broadcast narration to the shared Discord room."""
        if not self.public_conv:
            logger.warning("no public conversation bound yet; dropping: %s", text)
            return
        self.client.send_message(self.public_conv, text=text, **kw)

    def dm(self, conv_id: str, text: str, **kw) -> None:
        self.client.send_message(conv_id, text=text, **kw)

    def _pick_blocks(self, prefix: str, exclude: str | None = None):
        """Build tappable action buttons — one per living player — that emit a
        ``'<prefix>:<name>'`` callback value. Chunked into rows of 5 (Discord's
        per-row cap). Returns None when there's nothing to show, so callers can
        pass it straight through as ``blocks=...``."""
        names = [n for n in living_names(self.players) if n != exclude]
        rows = []
        for i in range(0, len(names), 5):
            rows.append(
                {
                    "type": "buttons",
                    "buttons": [
                        {"label": n, "value": f"{prefix}:{n}"} for n in names[i : i + 5]
                    ],
                }
            )
        return rows or None

    # ---- identity helpers -------------------------------------------------
    @staticmethod
    def sender_key(msg) -> str | None:
        """A stable per-user key from a message's ``sender`` dict.

        The public (Discord) vote needs to map a speaker back to the player who
        enrolled privately on Telegram. We key on whatever stable id the sender
        carries, falling back through common field names.
        """
        s = msg.sender or {}
        for field in ("id", "user_id", "address", "handle", "username", "name"):
            if s.get(field):
                return f"{field}:{s[field]}"
        return None

    def _remember_public(self, msg) -> None:
        if not self.public_conv and msg.channel == "discord":
            self.public_conv = msg.conversation_id
            logger.info("bound public conversation to %s", self.public_conv)

    def _player_for_public(self, msg):
        """Resolve a Discord speaker to an enrolled player, if bound."""
        key = self.sender_key(msg)
        conv = self.discord_binds.get(key) if key else None
        return self.players.get(conv) if conv else None

    # ---- top-level dispatch ----------------------------------------------
    def dispatch(self, msg) -> None:
        """Single entry point for every inbound message on every channel."""
        self._remember_public(msg)

        # Public room: day discussion, votes, and Discord identity binding.
        if msg.channel == "discord" or (
            self.public_conv and msg.conversation_id == self.public_conv
        ):
            return self._public(msg)

        # Everything else is a private (Telegram) DM: lobby + night actions.
        return self._private_router(msg)

    # ---- button taps (on_interaction) ------------------------------------
    def dispatch_interaction(self, interaction) -> None:
        """Handle a tapped action button. Buttons carry a ``'<kind>:<name>'``
        callback value; we split on it and funnel into the very same apply-logic
        the typed paths use, so text and taps can never drift out of sync."""
        value = interaction.value or ""
        kind, _, target = value.partition(":")
        if not target or target not in living_names(self.players):
            return  # stale button (target died, or game moved on)

        if kind == "night":
            conv = interaction.conversation_id
            if conv in self.players and self.phase == Phase.NIGHT:
                self._apply_night_action(conv, target, self._responder(interaction))
        elif kind == "vote":
            self._bind_discord(interaction)  # reads .sender, same as a message
            player = self._player_for_public(interaction)
            if player and player["alive"] and self.phase == Phase.DAY:
                self._apply_vote(player["name"], target)

    @staticmethod
    def _responder(interaction):
        """A private ack callback for a button tap that degrades gracefully if
        the interaction has no source message to thread onto."""
        def respond(text):
            try:
                interaction.reply(text)
            except Exception:
                logger.warning("interaction reply failed", exc_info=True)
        return respond

    # ---- private (Telegram) routing --------------------------------------
    def _private_router(self, msg) -> None:
        if msg.conversation_id in self.players and self.phase == Phase.NIGHT:
            return self._night_action(msg)
        # Lobby handling (join/start) works in LOBBY; otherwise gentle nudge.
        if self.phase == Phase.LOBBY:
            return self._lobby(msg)
        if msg.conversation_id in self.players:
            return msg.reply(
                "Nothing to do privately right now — watch the town square. 👀"
            )
        # Unknown DM outside the lobby: let them lurk, don't crash.
        return msg.reply("A game is already in progress. Hang tight for the next one.")

    # ---- lobby ------------------------------------------------------------
    def _lobby(self, msg) -> None:
        text = (msg.text or "").strip()
        low = text.lower()
        if low.startswith("join"):
            if msg.conversation_id in self.players:
                return msg.reply("You're already in. Waiting for the GM to `start`.")
            name = text[4:].strip() or self._sender_name(msg)
            name = self._unique_name(name)
            self.players[msg.conversation_id] = {
                "name": name,
                "role": None,
                "alive": True,
                "sender_key": self.sender_key(msg),
            }
            return msg.reply(
                f"You're in, {name}. When ≥{config.MIN_PLAYERS} have joined, "
                f"anyone can send `start`. ({len(self.players)} so far)"
            )
        if low == "start":
            if len(self.players) < config.MIN_PLAYERS:
                return msg.reply(
                    f"Need at least {config.MIN_PLAYERS} players; only "
                    f"{len(self.players)} joined."
                )
            if not self.public_conv:
                return msg.reply(
                    "I can't find the town square yet. Everyone post once in the "
                    "Discord #town-square channel, then send `start` again."
                )
            return self._start_first_night()
        return msg.reply("Send `join <your name>` to enter the next game of Werewolf. 🐺")

    def _sender_name(self, msg) -> str:
        s = msg.sender or {}
        return s.get("name") or s.get("username") or s.get("address") or "player"

    def _unique_name(self, name: str) -> str:
        existing = {p["name"].lower() for p in self.players.values()}
        if name.lower() not in existing:
            return name
        i = 2
        while f"{name}{i}".lower() in existing:
            i += 1
        return f"{name}{i}"

    # ---- night ------------------------------------------------------------
    def _start_first_night(self) -> None:
        assign_roles(self.players)
        for conv, p in self.players.items():
            self.dm(conv, narrate("role_reveal", role=p["role"], name=p["name"]))
        self.say_public(
            "🐺 The village of "
            f"{len(self.players)} souls begins. Roles have been whispered in the dark. "
            "Bind your Discord name by posting once here, then wait for dawn."
        )
        self._begin_night()

    def _begin_night(self) -> None:
        self.phase = Phase.NIGHT
        self.round += 1
        self.night = {}
        self.say_public(narrate("night_falls"))
        for conv, p in self.players.items():
            if p["alive"] and p["role"] in ("werewolf", "seer", "doctor"):
                # A wolf shouldn't be offered itself as prey; others may self-pick
                # (the doctor guarding themselves is a legal move).
                exclude = p["name"] if p["role"] == "werewolf" else None
                self.dm(
                    conv,
                    narrate("night_prompt", role=p["role"]),
                    blocks=self._pick_blocks("night", exclude=exclude),
                )

    def _night_action(self, msg) -> None:
        actor = self.players[msg.conversation_id]
        if not actor["alive"]:
            return msg.reply("The dead do not act. Rest easy. 💀")
        if actor["role"] not in ("werewolf", "seer", "doctor"):
            return msg.reply("You have no night action — sleep tight. 😴")

        target = parse_intent(msg.text, kind="pick_player", names=living_names(self.players))
        if not target:
            return msg.reply("I didn't catch a valid name. Who do you pick?")
        self._apply_night_action(msg.conversation_id, target, msg.reply)

    def _apply_night_action(self, conv_id: str, target: str, respond) -> None:
        """Record one night action and acknowledge it. Shared by the text path
        (a DM the player typed) and the button path (a tapped action). ``respond``
        sends the private acknowledgement back to that one player. ``target`` is
        already validated against the living-players list by both callers."""
        actor = self.players.get(conv_id)
        if not actor or not actor["alive"] or self.phase != Phase.NIGHT:
            return
        if actor["role"] == "werewolf":
            self.night["wolf_target"] = target
            respond(f"The pack hungers for {target}. 🐺")
        elif actor["role"] == "doctor":
            self.night["doctor_target"] = target
            respond(f"You will guard {target} tonight. 💉")
        elif actor["role"] == "seer":
            is_wolf = self._role_of(target) == "werewolf"
            self.night["seer_target"] = target
            event = "seer_result_wolf" if is_wolf else "seer_result_clear"
            respond(narrate(event, target=target))
        else:
            return
        if self._night_complete():
            self._resolve_night()

    def _night_complete(self) -> bool:
        needed = {
            p["role"]
            for p in self.players.values()
            if p["alive"] and p["role"] in ("werewolf", "seer", "doctor")
        }
        got = set()
        if "wolf_target" in self.night:
            got.add("werewolf")
        if "seer_target" in self.night:
            got.add("seer")
        if "doctor_target" in self.night:
            got.add("doctor")
        return needed <= got

    def _resolve_night(self) -> None:
        killed = self.night.get("wolf_target")
        if killed and killed != self.night.get("doctor_target"):
            self._kill(killed)
            self.say_public(narrate("morning_death", name=killed))
        else:
            self.say_public(narrate("morning_saved"))
        if self._maybe_end():
            return
        self._begin_day()

    # ---- day / public -----------------------------------------------------
    def _begin_day(self) -> None:
        self.phase = Phase.DAY
        self.votes = {}
        self.say_public(narrate("day_begins"))
        self.say_public(
            "Still standing: " + ", ".join(living_names(self.players)),
            blocks=self._pick_blocks("vote"),
        )

    def _public(self, msg) -> None:
        # Late binding: any Discord post links this speaker to their player.
        self._bind_discord(msg)
        if self.phase != Phase.DAY:
            return  # town square is quiet outside the day phase
        player = self._player_for_public(msg)
        if not player or not player["alive"]:
            return  # spectators and the dead may chatter but not vote
        target = parse_intent(msg.text, kind="vote", names=living_names(self.players))
        if not target:
            return
        self._apply_vote(player["name"], target, react=getattr(msg, "react", None))

    def _apply_vote(self, voter_name: str, target: str, react=None) -> None:
        """Record one day-phase lynch vote. Shared by the text path (a message in
        the town square) and the button path (a tapped vote). ``target`` is
        pre-validated against the living-players list by both callers."""
        if self.phase != Phase.DAY:
            return
        self.votes[voter_name] = target
        if react:
            try:
                react("🗳️")
            except Exception:
                pass
        if len(self.votes) >= self._alive_count():
            self._resolve_day()

    def _bind_discord(self, msg) -> None:
        key = self.sender_key(msg)
        if not key or key in self.discord_binds:
            return
        # Match this Discord sender to a player who enrolled with the same key,
        # or — the common cross-platform case — bind by a matching display name.
        for conv, p in self.players.items():
            if p.get("sender_key") == key:
                self.discord_binds[key] = conv
                return
        name = (self._sender_name(msg) or "").lower()
        for conv, p in self.players.items():
            if p["name"].lower() == name and conv not in self.discord_binds.values():
                self.discord_binds[key] = conv
                return

    def _resolve_day(self) -> None:
        if not self.votes:
            self.say_public(narrate("no_lynch"))
        else:
            tally: dict[str, int] = {}
            for t in self.votes.values():
                tally[t] = tally.get(t, 0) + 1
            top = max(tally.values())
            leaders = [name for name, c in tally.items() if c == top]
            if len(leaders) != 1:  # tie -> no lynch
                self.say_public(narrate("no_lynch"))
            else:
                lynched = leaders[0]
                self._kill(lynched)
                self.say_public(
                    narrate("lynch", name=lynched, role=self._role_of(lynched))
                )
        if self._maybe_end():
            return
        self._begin_night()

    # ---- helpers ----------------------------------------------------------
    def _kill(self, name: str) -> None:
        for p in self.players.values():
            if p["name"] == name:
                p["alive"] = False

    def _role_of(self, name: str) -> str | None:
        return next(
            (p["role"] for p in self.players.values() if p["name"] == name), None
        )

    def _alive_count(self) -> int:
        return sum(1 for p in self.players.values() if p["alive"])

    def _maybe_end(self) -> bool:
        result = check_win(self.players)
        if result:
            self.phase = Phase.ENDED
            self.say_public(narrate("game_over", winner=result))
            reveal = ", ".join(
                f"{p['name']} ({p['role']})" for p in self.players.values()
            )
            self.say_public("Final roles — " + reveal)
            return True
        return False
