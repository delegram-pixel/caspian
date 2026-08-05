"""End-to-end tests: play a full game against a fake CommClient.

No network, no LLM — the narrator falls back to deterministic text when
FEATHERLESS_API_KEY is unset, so these run anywhere. They exercise the real
dispatch path: fake inbound Message objects go through GameEngine.dispatch, and
we assert on what the GM sent back publicly and privately.

Run:  python -m pytest -q   (or: python tests/test_game.py)
"""

from __future__ import annotations

import os
import random
import sys
from pathlib import Path

# Make the package importable when run directly.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Force deterministic, offline narration regardless of local env.
os.environ.pop("FEATHERLESS_API_KEY", None)

import werewolf_gm.engine as eng  # noqa: E402
from werewolf_gm import roles  # noqa: E402
from werewolf_gm.engine import GameEngine, Phase  # noqa: E402

TOWN = "disc-town"


class FakeMessage:
    def __init__(self, client, channel, conversation_id, text, sender):
        self._client = client
        self.id = f"m{client.next_id()}"
        self.channel = channel
        self.conversation_id = conversation_id
        self.text = text
        self.sender = sender

    def reply(self, text=None, **kw):
        self._client.sent.append(("reply", self.conversation_id, text))
        return {}

    def react(self, emoji):
        self._client.sent.append(("react", self.conversation_id, emoji))
        return {}

    def typing(self):
        return None


class FakeInteraction:
    """A button tap, matching caspian_sdk.Interaction's shape (value, sender,
    conversation_id, reply)."""

    def __init__(self, client, value, sender, conversation_id=None):
        self._client = client
        self.value = value
        self.sender = sender
        self.conversation_id = conversation_id

    def reply(self, text=None, **kw):
        self._client.sent.append(("reply", self.conversation_id, text))
        return {}


class FakeClient:
    """Records every outbound message so tests can assert on them."""

    def __init__(self):
        self.sent: list[tuple] = []
        self.blocks: list[tuple] = []
        self._id = 0

    def next_id(self):
        self._id += 1
        return self._id

    def send_message(self, conversation_id, text=None, blocks=None, **kw):
        self.sent.append(("send", conversation_id, text))
        if blocks:
            self.blocks.append((conversation_id, blocks))
        return {}

    def sends_with_blocks(self):
        return [blocks for _, blocks in self.blocks]

    # --- helpers to drive the engine ---
    def dm(self, engine, conv, text, sender=None):
        engine.dispatch(FakeMessage(self, "telegram", conv, text, sender or {"id": conv}))

    def public(self, engine, who, text, conv=TOWN):
        engine.dispatch(
            FakeMessage(self, "discord", conv, text, {"id": who, "name": who})
        )

    def tap_night(self, engine, conv, name):
        engine.dispatch_interaction(
            FakeInteraction(self, f"night:{name}", {"id": conv}, conversation_id=conv)
        )

    def tap_vote(self, engine, who, name):
        engine.dispatch_interaction(
            FakeInteraction(self, f"vote:{name}", {"id": who, "name": who}, conversation_id=TOWN)
        )

    def public_texts(self):
        return [t for kind, _, t in self.sent if kind == "send"]

    def all_texts(self):
        return [t for _, _, t in self.sent]

    def clear(self):
        self.sent.clear()


def _seed_game(names, role_seed):
    """Enroll players, bind the town square, and start with pinned roles."""
    client = FakeClient()
    engine = GameEngine(client)
    for n in names:
        client.dm(engine, f"tg-{n}", f"join {n}")
        client.public(engine, n, "here!")  # gather in town square -> binds room + identity

    # Pin role assignment deterministically by patching the symbol the engine uses.
    orig = eng.assign_roles
    eng.assign_roles = lambda players, rng=None: roles.assign_roles(
        players, rng=random.Random(role_seed)
    )
    try:
        client.dm(engine, "tg-" + names[0], "start")
    finally:
        eng.assign_roles = orig
    return client, engine


def _conv_of(engine, name):
    return next(c for c, p in engine.players.items() if p["name"] == name)


def _role_holder(engine, role):
    return next((p for p in engine.players.values() if p["role"] == role), None)


def _wolf_button_values(client, engine):
    """Button values from the blocks payload sent to the wolf's private DM."""
    wolf = _role_holder(engine, "werewolf")
    wolf_conv = _conv_of(engine, wolf["name"])
    values = []
    for conv, blocks in client.blocks:
        if conv == wolf_conv:
            for row in blocks:
                values.extend(b["value"] for b in row.get("buttons", []))
    return values


def test_lobby_enrolls_and_requires_minimum():
    client = FakeClient()
    engine = GameEngine(client)
    for n in ["a", "b", "c"]:
        client.dm(engine, f"tg-{n}", f"join {n}")
    assert len(engine.players) == 3
    client.clear()
    client.dm(engine, "tg-a", "start")  # below MIN_PLAYERS (5)
    assert engine.phase == Phase.LOBBY
    assert any("Need at least" in (t or "") for _, _, t in client.sent)


def test_start_needs_town_square_bound():
    client = FakeClient()
    engine = GameEngine(client)
    for n in ["a", "b", "c", "d", "e"]:
        client.dm(engine, f"tg-{n}", f"join {n}")
    client.clear()
    client.dm(engine, "tg-a", "start")  # enough players, but no Discord room yet
    assert engine.phase == Phase.LOBBY
    assert any("town square" in (t or "").lower() for _, _, t in client.sent)


def test_full_game_villagers_win():
    names = ["Sam", "Ada", "Ben", "Cleo", "Dre"]
    client, engine = _seed_game(names, role_seed=42)
    assert engine.phase == Phase.NIGHT

    wolf = _role_holder(engine, "werewolf")
    seer = _role_holder(engine, "seer")
    doctor = _role_holder(engine, "doctor")

    safety = 0
    while engine.phase != Phase.ENDED and safety < 12:
        safety += 1
        if engine.phase == Phase.NIGHT:
            victim = next(
                p["name"] for p in engine.players.values()
                if p["alive"] and p["role"] != "werewolf"
            )
            if wolf["alive"]:
                client.dm(engine, _conv_of(engine, wolf["name"]), f"kill {victim}")
            if doctor["alive"]:
                guard = next(
                    p["name"] for p in engine.players.values()
                    if p["alive"] and p["name"] != victim
                )
                client.dm(engine, _conv_of(engine, doctor["name"]), f"protect {guard}")
            if seer["alive"]:
                client.dm(engine, _conv_of(engine, seer["name"]), f"see {wolf['name']}")
        elif engine.phase == Phase.DAY:
            for p in list(engine.players.values()):
                if p["alive"]:
                    client.public(engine, p["name"], f"I vote {wolf['name']}")

    assert engine.phase == Phase.ENDED
    assert not wolf["alive"]
    assert any("Villagers" in (t or "") for t in client.public_texts())


def test_doctor_save_prevents_death():
    names = ["Sam", "Ada", "Ben", "Cleo", "Dre"]
    client, engine = _seed_game(names, role_seed=7)

    wolf = _role_holder(engine, "werewolf")
    doctor = _role_holder(engine, "doctor")
    seer = _role_holder(engine, "seer")

    victim = next(
        p["name"] for p in engine.players.values()
        if p["alive"] and p["role"] != "werewolf"
    )
    client.clear()
    client.dm(engine, _conv_of(engine, wolf["name"]), f"kill {victim}")
    client.dm(engine, _conv_of(engine, doctor["name"]), f"protect {victim}")
    if seer["alive"]:
        client.dm(engine, _conv_of(engine, seer["name"]), f"see {victim}")

    assert engine.players[_conv_of(engine, victim)]["alive"]
    assert any("no one died" in (t or "").lower() for t in client.public_texts())


def test_seer_learns_wolf_privately():
    names = ["Sam", "Ada", "Ben", "Cleo", "Dre"]
    client, engine = _seed_game(names, role_seed=7)
    wolf = _role_holder(engine, "werewolf")
    seer = _role_holder(engine, "seer")
    client.clear()
    client.dm(engine, _conv_of(engine, seer["name"]), f"see {wolf['name']}")
    # The seer's WEREWOLF result must go to the seer's private conversation only.
    seer_conv = _conv_of(engine, seer["name"])
    private = [t for kind, conv, t in client.sent if conv == seer_conv]
    assert any("WEREWOLF" in (t or "") for t in private)
    # And it must NOT have been broadcast to the public room.
    assert not any("WEREWOLF" in (t or "") for t in client.public_texts())


def test_night_prompt_offers_buttons():
    names = ["Sam", "Ada", "Ben", "Cleo", "Dre"]
    client, engine = _seed_game(names, role_seed=3)
    # Every night-role DM should carry action buttons whose values are namespaced.
    sends = [kw for kw in client.sends_with_blocks()]
    assert sends, "expected at least one blocks payload during the night"
    values = [
        b["value"]
        for blocks in sends
        for row in blocks
        for b in row.get("buttons", [])
    ]
    assert values and all(v.startswith("night:") for v in values)
    # The wolf must not be offered itself as prey.
    wolf = _role_holder(engine, "werewolf")
    assert f"night:{wolf['name']}" not in _wolf_button_values(client, engine)


def test_button_night_action_matches_text():
    names = ["Sam", "Ada", "Ben", "Cleo", "Dre"]
    client, engine = _seed_game(names, role_seed=3)
    wolf = _role_holder(engine, "werewolf")
    seer = _role_holder(engine, "seer")
    doctor = _role_holder(engine, "doctor")
    victim = next(
        p["name"] for p in engine.players.values()
        if p["alive"] and p["role"] != "werewolf"
    )
    guard = next(
        p["name"] for p in engine.players.values()
        if p["alive"] and p["name"] != victim
    )
    client.clear()
    # Drive the entire night through button taps instead of typed names.
    client.tap_night(engine, _conv_of(engine, wolf["name"]), victim)
    client.tap_night(engine, _conv_of(engine, doctor["name"]), guard)
    client.tap_night(engine, _conv_of(engine, seer["name"]), wolf["name"])
    # Night resolved -> a death was announced and we advanced to DAY.
    assert engine.phase == Phase.DAY
    assert any("slain" in (t or "").lower() or "found" in (t or "").lower()
               for t in client.public_texts())
    assert not engine.players[_conv_of(engine, victim)]["alive"]


def test_button_vote_lynches():
    names = ["Sam", "Ada", "Ben", "Cleo", "Dre"]
    client, engine = _seed_game(names, role_seed=3)
    wolf = _role_holder(engine, "werewolf")
    seer = _role_holder(engine, "seer")
    doctor = _role_holder(engine, "doctor")
    # Fast-forward one night via taps so we reach the day phase.
    victim = next(
        p["name"] for p in engine.players.values()
        if p["alive"] and p["role"] != "werewolf"
    )
    client.tap_night(engine, _conv_of(engine, wolf["name"]), victim)
    client.tap_night(engine, _conv_of(engine, doctor["name"]), wolf["name"])
    client.tap_night(engine, _conv_of(engine, seer["name"]), wolf["name"])
    assert engine.phase == Phase.DAY
    client.clear()
    # Everyone still alive taps the vote button for the wolf.
    for p in list(engine.players.values()):
        if p["alive"]:
            client.tap_vote(engine, p["name"], wolf["name"])
    assert not wolf["alive"]
    assert any("werewolf" in (t or "").lower() for t in client.public_texts())


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ✓ {t.__name__}")
    print(f"all {len(tests)} tests passed ✅")
