"""Role definitions, assignment, and win-condition checks.

This module is the deterministic rules core for roles. It never talks to the
network or the LLM — it just decides who is what and who has won. Keeping it
pure makes the whole game unit-testable with a fake client.
"""

from __future__ import annotations

import random
from typing import Iterable

# Roles that must act privately at night, in resolution order.
NIGHT_ROLES = ("werewolf", "seer", "doctor")

ALL_ROLES = ("werewolf", "seer", "doctor", "villager")


def role_count_for(n: int) -> dict[str, int]:
    """Return how many of each role a game of ``n`` players should have.

    Scales the wolf count with the table size so bigger games stay tense:
    1 wolf for small tables, 2 once you hit 7+. Always exactly one seer and
    one doctor; everyone else is a plain villager.
    """
    wolves = 1 if n < 7 else 2
    villagers = max(0, n - wolves - 2)  # minus seer + doctor
    return {"werewolf": wolves, "seer": 1, "doctor": 1, "villager": villagers}


def assign_roles(players: dict, rng: random.Random | None = None) -> None:
    """Assign a ``role`` to every player in ``players`` (conv_id -> player dict).

    ``rng`` is injectable so tests can pin the shuffle; production uses module
    randomness. Mutates each player dict in place, setting ``role``.
    """
    rng = rng or random
    n = len(players)
    counts = role_count_for(n)
    roles: list[str] = []
    for role, k in counts.items():
        roles.extend([role] * k)
    # Pad with villagers if rounding ever left us short (defensive).
    while len(roles) < n:
        roles.append("villager")
    rng.shuffle(roles)
    for player, role in zip(players.values(), roles):
        player["role"] = role


def _alive(players: dict) -> list[dict]:
    return [p for p in players.values() if p.get("alive")]


def check_win(players: dict) -> str | None:
    """Return the winning faction name, or ``None`` if the game continues.

    Villagers win when every wolf is dead. Werewolves win once they reach
    parity with the rest of the town (they can no longer be out-voted).
    """
    alive = _alive(players)
    wolves = [p for p in alive if p["role"] == "werewolf"]
    if not wolves:
        return "Villagers"
    if len(wolves) >= len(alive) - len(wolves):
        return "Werewolves"
    return None


def living_names(players: dict) -> list[str]:
    return [p["name"] for p in _alive(players)]


def names_of(players: dict, roles: Iterable[str]) -> list[str]:
    roles = set(roles)
    return [p["name"] for p in players.values() if p.get("role") in roles and p["alive"]]
