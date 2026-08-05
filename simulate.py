"""Offline simulation — watch a full game play out in your terminal, no tokens.

    python -m simulate

Prints every message the GM would send, tagged by where it goes:
  [PUBLIC]  -> the shared Discord town square (everyone sees)
  [DM name] -> that one player's private Telegram DM (only they see)

It drives the REAL GameEngine through the REAL dispatch path with a printing
fake client, so what you see is exactly the routing logic that runs live. Great
for sanity-checking the "two channels, different jobs" behavior before wiring up
real bots.
"""

from __future__ import annotations

import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.pop("FEATHERLESS_API_KEY", None)  # deterministic offline narration

import werewolf_gm.engine as eng  # noqa: E402
from werewolf_gm import roles  # noqa: E402
from werewolf_gm.engine import GameEngine, Phase  # noqa: E402

TOWN = "disc-town"
NAMES = ["Sam", "Ada", "Ben", "Cleo", "Dre"]


class Msg:
    def __init__(self, client, channel, conv, text, sender):
        self._c, self.channel, self.conversation_id = client, channel, conv
        self.text, self.sender = text, sender
        self.id = f"m{client.n()}"

    def reply(self, text=None, **kw):
        self._c.out(self.conversation_id, text)
        return {}

    def react(self, emoji):
        return {}

    def typing(self):
        return None


class PrintingClient:
    def __init__(self, engine_ref):
        self._i = 0
        self.engine = engine_ref

    def n(self):
        self._i += 1
        return self._i

    def _label(self, conv):
        if conv == TOWN:
            return "PUBLIC "
        p = self.engine[0].players.get(conv) if self.engine[0] else None
        return f"DM {p['name']}" if p else f"DM {conv}"

    def out(self, conv, text):
        if text:
            print(f"  [{self._label(conv)}] {text}")

    def send_message(self, conversation_id, text=None, **kw):
        self.out(conversation_id, text)
        return {}


def dm(client, engine, name, text):
    engine.dispatch(Msg(client, "telegram", f"tg-{name}", text, {"id": f"tg-{name}"}))


def pub(client, engine, name, text):
    engine.dispatch(Msg(client, "discord", TOWN, text, {"id": name, "name": name}))


def banner(s):
    print(f"\n{'─' * 62}\n  {s}\n{'─' * 62}")


def main():
    ref = [None]
    client = PrintingClient(ref)
    engine = GameEngine(client)
    ref[0] = engine

    banner("LOBBY — players DM the Telegram bot, then gather in Discord")
    for n in NAMES:
        dm(client, engine, n, f"join {n}")
        pub(client, engine, n, "here!")

    # Pin roles so the narration below is reproducible.
    orig = eng.assign_roles
    eng.assign_roles = lambda players, rng=None: roles.assign_roles(
        players, rng=random.Random(3)
    )
    banner("START — secret roles are dealt privately")
    try:
        dm(client, engine, NAMES[0], "start")
    finally:
        eng.assign_roles = orig

    roster = {p["name"]: p["role"] for p in engine.players.values()}
    print("\n  (director's view — hidden from players):", roster)

    wolf = next(p for p in engine.players.values() if p["role"] == "werewolf")
    seer = next(p for p in engine.players.values() if p["role"] == "seer")
    doctor = next(p for p in engine.players.values() if p["role"] == "doctor")

    day = 0
    while engine.phase != Phase.ENDED and day < 12:
        day += 1
        if engine.phase == Phase.NIGHT:
            banner(f"NIGHT {engine.round} — secret actions arrive in DMs")
            victim = next(
                p["name"] for p in engine.players.values()
                if p["alive"] and p["role"] != "werewolf"
            )
            if wolf["alive"]:
                print(f"  · {wolf['name']} (wolf) DMs: 'let's take {victim}'")
                dm(client, engine, wolf["name"], f"let's take {victim}")
            if doctor["alive"]:
                guard = next(
                    p["name"] for p in engine.players.values()
                    if p["alive"] and p["name"] != victim
                )
                print(f"  · {doctor['name']} (doctor) DMs: 'protect {guard}'")
                dm(client, engine, doctor["name"], f"protect {guard}")
            if seer["alive"]:
                print(f"  · {seer['name']} (seer) DMs: 'is {wolf['name']} a wolf?'")
                dm(client, engine, seer["name"], f"is {wolf['name']} a wolf?")
        elif engine.phase == Phase.DAY:
            banner("DAY — open debate + lynch vote in the town square")
            for p in list(engine.players.values()):
                if p["alive"]:
                    print(f"  · {p['name']} posts: 'I vote {wolf['name']}'")
                    pub(client, engine, p["name"], f"I vote {wolf['name']}")

    banner("GAME OVER")


if __name__ == "__main__":
    main()
