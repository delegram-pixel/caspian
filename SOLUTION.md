# Werewolf GM — a social-deduction game master that lives across channels

> **Our submission for the Caspian Buildathon.**
> One agent runs a live game of Werewolf (Mafia). The **public town square** happens
> in a Discord channel; each player's **secret role and night actions** happen in their
> own Telegram DM. One handler, two channels, two fundamentally different jobs.

---

## 1. The one-line pitch

An AI game master that referees Werewolf for a group of humans, where the **public
discussion** and each player's **private secret information** ride on *different
channels at the same time*. Delivering a secret role to one player's DM while the whole
group argues in a shared room is not a feature bolted onto two channels — it **is** the
game. It cannot exist on a single channel.

## 2. Why this wins the actual judging criterion

The buildathon has **one** criterion: *"the most creative use case that actually works,"*
creativity valued **far more than polish**, and **mocked demos are not judged** (finalists
may be asked to demo live).

| Judge lever | How Werewolf GM scores |
|---|---|
| **Creativity (the whole score)** | Most AI-generated hackathon ideas converge on the same cluster: concierge / notifier / negotiator / scheduler. A **social-deduction game master** is nowhere near that median. It's memorable and unlike what other teams submit. |
| **Multi-channel is load-bearing, not decorative** | Social deduction is *defined* by asymmetric private info + public discussion. The two-channel rule isn't satisfied — it's the engine. Remove either channel and the game stops working. |
| **"Actually works"** | We demo it by having people (or judges) **play a real 3-minute round live**. Nothing proves "not mocked" better than four humans getting distinct secret roles on their own phones and a game resolving correctly. |
| **Single handler, no duplication (Rule 4)** | One `@client.on_message` handler dispatches by conversation. It genuinely does *different work* per channel (public narration vs. private role logic) — the opposite of "duplicate the handler per channel." |

## 3. How every hackathon rule maps to this build

| Rule / requirement | Our compliance |
|---|---|
| **Must use `caspian-sdk`** | Core of the app — all messaging goes through `CommClient`. |
| **≥ 2 channels through ONE handler** | Discord (public) + Telegram (private DMs), both via a single `@client.on_message`. |
| **Duplicating the handler per channel does NOT count** | We have exactly one handler; it routes by `conversation_id` and phase, not by copy-paste per platform. |
| **All code written in the ~15-day window** | Fresh repo. Existing OSS libs (caspian-sdk, an OpenAI-compatible client) are explicitly allowed. |
| **Public GitHub repo at submission** | Repo public before deadline; secrets in `.env` (gitignored), `.env.example` committed. |
| **Demo video required** | Screen-recording of a live game across two phones + the Discord room (see §10). Not mocked. |
| **Inference partner = Featherless.ai** | LLM narration + loose-input parsing runs on Featherless (OpenAI-compatible), which also unlocks the participant credits. |
| **Students only, team 1–2, one submission** | Confirm team composition; single repo submission. |
| **Deadline: Aug 17 @ 12:00am IST** | Build plan in §11 targets a working demo well before. |

## 4. Channel decision (and why it changed)

The obvious "cool" pick is WhatsApp, but the **caspian-sdk OSS flow marks WhatsApp
Business as hosted-only** (no self-serve `connect_whatsapp()` in the open repo — it runs
through the managed gateway and needs a paid/login path). That's an onboarding
dependency we don't want on the critical path of a 15-day build.

**Decision:** use the two channels that are free, instant, and need **no sign-in**:

- **Discord** → the **public town square** (day-phase discussion, votes, GM narration).
  Reason: Discord servers give us a natural shared room and easy multi-player presence.
- **Telegram** → the **private layer** (secret roles, night actions, Seer results).
  Reason: 1:1 DMs are the cleanest private side-channel and trivial to show on-camera.

Both are documented as connecting "with no sign-in." WhatsApp stays a **stretch goal**
we can add with literally one more `connect_*()` call *if* the hosted path is ready —
the handler code does not change (that's the whole point of Caspian).

## 5. Architecture

```
                       ┌─────────────────────────────┐
   Discord server      │      ONE CommClient          │      Telegram DMs
   #town-square  ─────▶ │   @client.on_message(msg)    │ ◀───── each player 1:1
   (public, all       │                              │        (private, per-player)
    players see)       │   dispatch(msg):             │
        ▲              │     if msg.conv == PUBLIC ─▶ day/vote logic
        │              │     elif msg.conv in PLAYERS ─▶ night/role logic
        │              │                              │
        └── reply ─────┤   GameEngine (state machine) │
        narration      │   ├─ deterministic rules     │
                       │   └─ Featherless LLM for      │──▶ narration + intent parse
                       │       flavor + intent parse   │
                       └─────────────────────────────┘
```

- **Deterministic core** (`GameEngine`) owns all authoritative state and rule
  enforcement, so the LLM can never push the game into an illegal state.
- **LLM (Featherless)** does only two things: (a) write in-character narration,
  (b) parse loose human text ("i'll go with sam" → `vote: Sam`). Both are non-authoritative.

## 6. Tech stack

- **Language:** Python 3.11+ (caspian-sdk Python is the primary SDK; SKILL examples are Python).
- **Messaging:** `caspian-sdk` (`CommClient`).
- **Inference:** Featherless.ai via any OpenAI-compatible client (`openai` package pointed at Featherless base URL).
- **State:** in-memory dict for the MVP (one game at a time). Optional SQLite for multi-game.
- **Runtime:** a single long-running `python -m werewolf_gm` process calling `client.listen()`.

## 7. Setup (accurate, from the real SDK)

```bash
# 1. Project + deps
mkdir werewolf-gm && cd werewolf-gm
python -m venv .venv && source .venv/bin/activate
pip install caspian-sdk openai python-dotenv

# 2. Caspian key — either the CLI...
pipx install caspian-cli    # or: uvx caspian-cli
caspian init                # writes CASPIAN_API_KEY + CASPIAN_BASE_URL to .env

#    ...or grab a sandbox key directly:
curl -s -X POST https://api.trycaspianai.com/v1/projects/sandbox \
  -H 'Content-Type: application/json' -d '{"name":"werewolf-gm"}'
#    -> {"project_id":"...","api_key":"comm_sandbox_..."}
```

`.env`:

```
CASPIAN_API_KEY=comm_sandbox_xxx
CASPIAN_BASE_URL=https://api.trycaspianai.com
FEATHERLESS_API_KEY=your_featherless_key
```

**Channel tokens you need before running:**

- **Telegram:** create a bot with @BotFather → get a bot token → `connect_telegram(bot_token=...)`.
- **Discord:** either `install_discord(display_name="Werewolf GM")` (shared bot, one click)
  or create your own Discord app/bot token → `connect_discord(bot_token=...)`. Invite the bot
  to your test server's `#town-square` channel.

## 8. Project layout

```
werewolf-gm/
├── werewolf_gm/
│   ├── __main__.py        # wires CommClient, connects channels, registers handler, listen()
│   ├── engine.py          # GameEngine: state machine + rule enforcement (deterministic)
│   ├── roles.py           # role definitions, assignment, win-condition checks
│   ├── narrator.py        # Featherless calls: narration + intent parsing
│   └── config.py          # env loading
├── .env.example
├── .gitignore             # ignores .env
├── requirements.txt
└── README.md              # public-facing: what it is + how to run + demo link
```

## 9. Core code skeleton

> These call the **real** SDK surface documented by Caspian: `CommClient`,
> `connect_email/telegram/discord`, `@client.on_message`, `message.text`,
> `message.sender`, `message.conversation_id`, `message.reply()`, and proactive
> `send_message(...)`. Three exact signatures to confirm on day 1 are flagged in §12.

### `__main__.py`

```python
from caspian_sdk import CommClient
from .engine import GameEngine

client = CommClient()  # reads CASPIAN_API_KEY / CASPIAN_BASE_URL from .env

# Connect BOTH channels through the same client — no per-channel handler code.
tg   = client.connect_telegram(bot_token=__import__("os").environ["TELEGRAM_BOT_TOKEN"])
disc = client.install_discord(display_name="Werewolf GM")
print("Telegram bot:", tg.get("address"))
print("Discord install:", disc.get("authorize_url", disc))

game = GameEngine(client)

@client.on_message
def handle(message):
    # ONE handler. Routing is by conversation, not by channel copy-paste.
    game.dispatch(message)

client.listen(ack="🐺 the GM heard you…")  # ack requires caspian-sdk >= 0.1.2
```

### `engine.py` (heart of the state machine)

```python
import os
from enum import Enum
from .roles import assign_roles, check_win
from .narrator import narrate, parse_intent

class Phase(Enum):
    LOBBY = "lobby"; NIGHT = "night"; DAY = "day"; ENDED = "ended"

class GameEngine:
    def __init__(self, client):
        self.client = client
        self.phase = Phase.LOBBY
        self.public_conv = os.environ.get("PUBLIC_CONV_ID")  # the Discord #town-square thread
        self.players = {}      # conversation_id -> {"name","role","alive":True}
        self.night = {}        # {"wolf_target","seer_target","doctor_target"}
        self.votes = {}        # voter_conv_id -> target_name

    # ---- proactive senders -------------------------------------------------
    def say_public(self, text):
        # Broadcast narration to the shared Discord room.
        self.client.send_message(self.public_conv, text)   # confirm signature §12

    def dm(self, conv_id, text):
        self.client.send_message(conv_id, text)

    # ---- top-level dispatch ------------------------------------------------
    def dispatch(self, msg):
        if self.phase == Phase.LOBBY:
            return self._lobby(msg)
        if msg.conversation_id == self.public_conv:
            return self._public(msg)          # day discussion / votes
        if msg.conversation_id in self.players:
            return self._private(msg)         # night actions / role queries

    # ---- lobby: players DM the bot "join" (this also captures their conv_id)
    def _lobby(self, msg):
        text = (msg.text or "").strip().lower()
        if text.startswith("join") and msg.conversation_id not in self.players:
            name = text[4:].strip() or (msg.sender or {}).get("address", "player")
            self.players[msg.conversation_id] = {"name": name, "role": None, "alive": True}
            msg.reply(f"You're in, {name}. Waiting for the GM to start.")
        elif text == "start" and len(self.players) >= 5:
            self._start_night(first=True)

    # ---- start a night: assign roles once, then prompt role-holders privately
    def _start_night(self, first=False):
        if first:
            assign_roles(self.players)   # sets each player's "role"
            for conv, p in self.players.items():
                self.dm(conv, narrate("role_reveal", role=p["role"], name=p["name"]))
        self.phase = Phase.NIGHT
        self.night = {}
        self.say_public(narrate("night_falls"))
        for conv, p in self.players.items():
            if p["alive"] and p["role"] in ("werewolf", "seer", "doctor"):
                self.dm(conv, narrate("night_prompt", role=p["role"]))

    # ---- private channel: collect secret night actions ---------------------
    def _private(self, msg):
        if self.phase != Phase.NIGHT:
            return msg.reply("Nothing to do privately right now — watch the town square.")
        actor = self.players[msg.conversation_id]
        target = parse_intent(msg.text, kind="pick_player",
                              names=[p["name"] for p in self.players.values() if p["alive"]])
        if not target:
            return msg.reply("I didn't catch a name. Who do you pick?")
        if actor["role"] == "werewolf": self.night["wolf_target"] = target
        elif actor["role"] == "doctor": self.night["doctor_target"] = target
        elif actor["role"] == "seer":
            is_wolf = self._role_of(target) == "werewolf"
            msg.reply(narrate("seer_result", target=target, is_wolf=is_wolf))
            self.night["seer_target"] = target
        if self._night_complete():
            self._resolve_night()

    def _night_complete(self):
        needed = {p["role"] for p in self.players.values()
                  if p["alive"] and p["role"] in ("werewolf", "seer", "doctor")}
        got = set()
        if "wolf_target" in self.night:   got.add("werewolf")
        if "seer_target" in self.night:   got.add("seer")
        if "doctor_target" in self.night: got.add("doctor")
        return needed <= got

    def _resolve_night(self):
        killed = self.night.get("wolf_target")
        if killed and killed != self.night.get("doctor_target"):
            self._kill(killed)
            self.say_public(narrate("morning_death", name=killed))
        else:
            self.say_public(narrate("morning_saved"))
        if self._maybe_end(): return
        self.phase = Phase.DAY
        self.votes = {}
        self.say_public(narrate("day_begins"))

    # ---- public channel: day discussion + lynch vote -----------------------
    def _public(self, msg):
        if self.phase != Phase.DAY:
            return
        voter = self._conv_of_sender(msg)   # map Discord sender -> a player (see §12)
        target = parse_intent(msg.text, kind="vote",
                              names=[p["name"] for p in self.players.values() if p["alive"]])
        if voter and target:
            self.votes[voter] = target
            if len(self.votes) >= self._alive_count():
                self._resolve_day()

    def _resolve_day(self):
        tally = {}
        for t in self.votes.values(): tally[t] = tally.get(t, 0) + 1
        lynched = max(tally, key=tally.get)
        self._kill(lynched)
        self.say_public(narrate("lynch", name=lynched, role=self._role_of(lynched)))
        if self._maybe_end(): return
        self._start_night()

    # ---- helpers -----------------------------------------------------------
    def _kill(self, name):
        for p in self.players.values():
            if p["name"] == name: p["alive"] = False
    def _role_of(self, name):
        return next((p["role"] for p in self.players.values() if p["name"] == name), None)
    def _alive_count(self):
        return sum(1 for p in self.players.values() if p["alive"])
    def _maybe_end(self):
        result = check_win(self.players)
        if result:
            self.phase = Phase.ENDED
            self.say_public(narrate("game_over", winner=result))
            return True
        return False
```

### `narrator.py` (Featherless = the inference partner)

```python
import os, json
from openai import OpenAI

# Featherless.ai is OpenAI-compatible — point the client at their base URL.
llm = OpenAI(api_key=os.environ["FEATHERLESS_API_KEY"],
             base_url="https://api.featherless.ai/v1")

MODEL = "meta-llama/Meta-Llama-3.1-8B-Instruct"  # pick any Featherless-served model

def narrate(event, **ctx):
    """In-character GM flavor text. Non-authoritative — pure presentation."""
    prompt = (f"You are a dramatic Werewolf game master. Write ONE short, atmospheric "
              f"line for the event '{event}' with context {ctx}. No rules, just flavor.")
    r = llm.chat.completions.create(model=MODEL,
        messages=[{"role": "user", "content": prompt}], max_tokens=80, temperature=0.9)
    return r.choices[0].message.content.strip()

def parse_intent(text, kind, names):
    """Map loose human text to a structured choice. Returns a name or None."""
    prompt = (f"From this message, extract the single player name the user is choosing "
              f"for a '{kind}'. Valid names: {names}. Message: {text!r}. "
              f'Reply as JSON: {{"name": "<one of the valid names or null>"}}.')
    r = llm.chat.completions.create(model=MODEL,
        messages=[{"role": "user", "content": prompt}], max_tokens=30, temperature=0)
    try:
        pick = json.loads(r.choices[0].message.content)["name"]
        return pick if pick in names else None
    except Exception:
        return None
```

### `roles.py`

```python
import random

def assign_roles(players):
    n = len(players)
    wolves = 1 if n < 7 else 2
    roles = ["werewolf"] * wolves + ["seer", "doctor"] + ["villager"] * (n - wolves - 2)
    random.shuffle(roles)                     # NOTE: local randomness only; fine at runtime
    for p, role in zip(players.values(), roles):
        p["role"] = role

def check_win(players):
    alive = [p for p in players.values() if p["alive"]]
    wolves = [p for p in alive if p["role"] == "werewolf"]
    if not wolves:                     return "Villagers"
    if len(wolves) >= len(alive) - len(wolves): return "Werewolves"
    return None
```

## 10. Phase flow, end-to-end

1. **Lobby (Telegram DMs):** each player DMs the bot `join <name>`. This both enrolls
   them *and* captures their `conversation_id` — the key trick that lets us DM them later
   without cold-initiating to a stranger.
2. **Roles (Telegram DMs):** GM DMs each player their secret role privately.
3. **Night (Telegram DMs):** GM privately prompts werewolf/seer/doctor; each replies with
   a target; Seer gets a private result. Public room sees only "night falls."
4. **Dawn (Discord):** GM narrates who died (or was saved) in the shared room.
5. **Day (Discord):** open discussion in `#town-square`; players type accusations/votes;
   GM tallies the lynch.
6. Repeat night→day until a win condition fires; GM announces the winner publicly.

The **private channel and public channel are doing different jobs simultaneously** — the
literal embodiment of "one handler across two channels, no duplication."

## 11. 15-day build plan

| Days | Milestone |
|---|---|
| **1** | Verify SDK reality (§12): get sandbox key, connect Telegram + Discord, echo-bot on both, confirm `conversation_id` is stable and the three flagged signatures. |
| **2–4** | `GameEngine` state machine + `roles.py`; unit-test night/day resolution with a fake client (self-host `docker compose up` + `fake` provider). |
| **5–6** | Wire real Telegram DMs for lobby/roles/night; real Discord room for day/vote. |
| **7–8** | Featherless narration + intent parsing; tune prompts so loose human text parses reliably. |
| **9–10** | Full live playtest with 5 real people; fix edge cases (ties, disconnects, invalid picks). |
| **11–12** | Polish narration, add `blocks` rich cards for role reveals, timers for phase deadlines. |
| **13** | Record the demo video (§13). Write public README. |
| **14** | Buffer / stretch goal (add WhatsApp or a second game mode). |
| **15** | Final submission: public repo + video, before **Aug 17 @ 12:00am IST**. |

## 12. Three things to verify on Day 1 (don't assume)

The docs are explicit about the single-handler model and `message.text/.sender/.conversation_id`,
but leave three specifics to the SDK reference. Confirm these before building on them:

1. **Reading which channel/platform a message came from.** Our design *avoids* depending on
   this by routing via a `conversation_id` registry (known public thread vs. registered player
   DMs). But check if `message` exposes a `channel`/`platform`/`connection` field — it makes
   `_public` vs `_private` routing even cleaner.
2. **Exact proactive-send signature.** README lists `send_message(...)` (Python) /
   `sendMessage(conversationId, text, ...)` (TS). Confirm the Python parameter order/name
   (`send_message(conversation_id, text=...)`) — we use it for all GM-initiated messages.
3. **Mapping a Discord day-phase sender back to an enrolled player.** In the public room,
   `message.sender` identifies the Discord user; we need to link that to the player who
   enrolled via Telegram DM. Plan: during `join`, ask the player to also post once in
   `#town-square` (or provide their Discord handle) so we can bind the two identities.
   Verify what `message.sender` contains on each platform to finalize this bind.

Everything else in §9 uses only documented surface.

## 13. Demo video plan (because mocked demos are NOT judged)

- Split screen: **two phones** (two players' Telegram DMs) + the **Discord `#town-square`**.
- Show enrollment → secret roles landing in *different* DMs → a night kill chosen privately →
  the public room reacting → a live vote → a real win condition.
- On-screen callout: *"same bot, two channels, one handler — the private role could not be
  delivered on the public channel."* That single sentence is the creativity argument.
- Keep it under ~2 minutes and **un-cut where possible** so it's obviously live, not staged.

## 14. Submission checklist

- [ ] Public GitHub repo (secrets gitignored, `.env.example` present).
- [ ] `README.md` with what-it-is + run instructions + video link.
- [ ] Demo video (live, not mocked) uploaded and linked.
- [ ] Runs on **≥ 2 channels** (Discord + Telegram) through **one** `@client.on_message`.
- [ ] Confirm team is students, size 1–2, one submission.
- [ ] Submit before **Aug 17 @ 12:00am IST**.
- [ ] (Nice) Star the caspian-sdk repo — the organizers asked.

## 15. Stretch goals (only if core is rock-solid)

- **Third channel with zero handler changes** — add `connect_email()` or the hosted WhatsApp
  path; the same handler picks it up (great "look how portable" moment for judges).
- **Second game mode** — Secret Hitler / One Night Werewolf reuse the same public+private spine.
- **Rich `blocks` role cards** and **phase-deadline timers** for players who go quiet.
- **Spectator mode** in a second Discord channel for the audience/judges to watch hidden state.
