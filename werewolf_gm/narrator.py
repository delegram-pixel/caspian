"""Featherless.ai integration: narration + loose-intent parsing.

Both jobs are strictly *non-authoritative* — the GameEngine owns all real state
and never trusts the LLM to change it. The LLM only (a) writes atmospheric GM
flavor text and (b) turns loose human phrasing ("i'll go with sam") into a
structured pick that the engine then validates against the living-players list.

If no Featherless key is configured (or a call fails), everything falls back to
plain deterministic text so the game is fully playable and testable offline.
"""

from __future__ import annotations

import json
import logging
import random

from . import config

logger = logging.getLogger("werewolf_gm.narrator")

try:  # openai is a hard dep, but guard so import never breaks the engine
    from openai import OpenAI
except Exception:  # pragma: no cover
    OpenAI = None  # type: ignore


# --- Deterministic fallback copy -------------------------------------------
# Used verbatim when the LLM is unavailable, and as the semantic spec the LLM
# is asked to embellish. Keyed by event name; values may use {ctx} fields.
_FALLBACK = {
    "night_falls": "🌙 Night falls over the village. Everyone, close your eyes...",
    "night_prompt": {
        "werewolf": "🐺 You wake with the pack. Reply with the name of your prey tonight.",
        "seer": "🔮 Gaze into the dark. Reply with a name to learn if they are a wolf.",
        "doctor": "💉 You keep watch. Reply with the name of the villager you'll protect.",
    },
    "role_reveal": "Your secret role is: {role}. Tell no one.",
    "seer_result_wolf": "🔮 Your vision is clear: {target} reeks of the wolf. They are a WEREWOLF.",
    "seer_result_clear": "🔮 Your vision is clear: {target} is NOT a werewolf.",
    "morning_death": "☀️ Dawn breaks. In the night, {name} was found slain.",
    "morning_saved": "☀️ Dawn breaks. Against the odds, no one died last night.",
    "day_begins": "🗣️ The town gathers. Debate, accuse, and vote — reply with a name to lynch.",
    "lynch": "⚖️ The town has spoken. {name} is dragged to the square... they were a {role}.",
    "no_lynch": "⚖️ The town could not agree. No one is lynched today.",
    "game_over": "🏁 The game is over. The {winner} win!",
}


def _client():
    if OpenAI is None or not config.FEATHERLESS_API_KEY:
        return None
    try:
        return OpenAI(
            api_key=config.FEATHERLESS_API_KEY, base_url=config.FEATHERLESS_BASE_URL
        )
    except Exception:  # pragma: no cover
        logger.warning("could not init Featherless client; using fallback text")
        return None


_LLM = _client()


def _fallback_text(event: str, **ctx) -> str:
    entry = _FALLBACK.get(event, "")
    if isinstance(entry, dict):  # e.g. night_prompt keyed by role
        entry = entry.get(ctx.get("role", ""), "It is night. Make your choice.")
    try:
        return entry.format(**ctx)
    except Exception:
        return entry


def narrate(event: str, **ctx) -> str:
    """Return one short, in-character GM line for ``event``.

    Semantics come from the deterministic fallback; the LLM only rephrases it
    with more atmosphere. If anything goes wrong we return the fallback, so a
    flaky model never blocks the game.
    """
    base = _fallback_text(event, **ctx)
    if _LLM is None:
        return base
    prompt = (
        "You are a dramatic, concise Werewolf (Mafia) game master. "
        "Rewrite the following game announcement as ONE short, atmospheric line. "
        "Keep every concrete fact (names, roles, outcomes) exactly. "
        "No preamble, no rules explanation, no quotation marks.\n\n"
        f"Announcement: {base}"
    )
    try:
        r = _LLM.chat.completions.create(
            model=config.FEATHERLESS_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=80,
            temperature=0.9,
        )
        out = (r.choices[0].message.content or "").strip()
        return out or base
    except Exception:
        logger.warning("narrate(%s) LLM call failed; using fallback", event, exc_info=True)
        return base


def _local_parse(text: str, names: list[str]) -> str | None:
    """Deterministic name matcher: exact, then case-insensitive substring."""
    if not text:
        return None
    t = text.strip().lower()
    # exact token / whole-string match first
    for name in names:
        if name.lower() == t:
            return name
    # substring / word match ("i vote sam", "lets get sam!!")
    matches = [name for name in names if name.lower() in t]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        # ambiguous ("sam vs sammy"); prefer the longest name mentioned
        return max(matches, key=len)
    return None


def parse_intent(text: str, kind: str, names: list[str]) -> str | None:
    """Map loose human text to one of ``names`` (a pick/vote), or None.

    Tries a cheap deterministic match first — it handles the overwhelming
    majority of "i vote sam" phrasings with zero latency and zero cost — and
    only falls back to the LLM for genuinely loose phrasing. The result is
    always validated against ``names`` before being returned, so the engine
    can never be handed a name that isn't a living player.
    """
    if not names:
        return None
    local = _local_parse(text, names)
    if local is not None:
        return local
    if _LLM is None:
        return None
    prompt = (
        f"From the message, pick the single player the user is choosing for a "
        f"'{kind}'. Valid names: {names}. If none clearly match, use null. "
        f"Message: {text!r}. "
        'Reply with ONLY JSON: {"name": "<one valid name or null>"}.'
    )
    try:
        r = _LLM.chat.completions.create(
            model=config.FEATHERLESS_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=30,
            temperature=0,
        )
        raw = (r.choices[0].message.content or "").strip()
        # Model may wrap JSON in prose; grab the first {...} block.
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end != -1:
            raw = raw[start : end + 1]
        pick = json.loads(raw).get("name")
        return pick if pick in names else None
    except Exception:
        logger.warning("parse_intent LLM call failed", exc_info=True)
        return None
