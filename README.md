# 🐺 Werewolf GM

**A social-deduction game master that lives across two channels at once.**
Built for the [Caspian Buildathon](https://caspian.devpost.com/).

One AI game master referees a live game of Werewolf (Mafia) for a group of
humans. The **public town square** — day discussion, accusations, the lynch vote
— happens in a **Discord** channel everyone shares. Each player's **secret role
and night actions** happen in their **own Telegram DM**. One
[`caspian-sdk`](https://github.com/TryCaspian/caspian-sdk) handler, two channels,
two fundamentally different jobs.

Delivering a secret role to one player's DM while the whole group argues in a
shared room isn't a feature bolted onto two channels — it **is** the game. It
cannot exist on a single channel.

---

## Why two channels are load-bearing

Social deduction is *defined* by asymmetric private information plus public
discussion. Remove either channel and the game stops working:

| Channel | Role | What happens there |
|---|---|---|
| **Telegram** (private, 1:1 DMs) | the secret layer | join the lobby, receive your secret role, take night actions, get the Seer's private result |
| **Discord** (public, shared room) | the town square | dawn narration, open debate, the lynch vote |

The seer learning "Sam is a WEREWOLF" **must** land in one private DM and **must
not** appear in the public room. There is a test that asserts exactly that
([`tests/test_game.py`](tests/test_game.py) → `test_seer_learns_wolf_privately`).

## One handler, no per-channel duplication

There is exactly one `@client.on_message` handler. It routes on the *message*
(which channel, which conversation, which game phase) and does genuinely
different work for each — the opposite of copy-pasting the handler per platform.

```python
@client.on_message
def handle(message):
    game.dispatch(message)   # routes by channel + conversation + phase
```

`dispatch` sends Discord traffic to the public day/vote logic and Telegram DMs to
the private lobby/night logic. See [`werewolf_gm/engine.py`](werewolf_gm/engine.py).

## Deterministic rules, non-authoritative AI

The `GameEngine` state machine owns **all** authoritative state and rule
enforcement, so the LLM can never push the game into an illegal state.
[Featherless.ai](https://featherless.ai) (the buildathon inference partner) does
only two things, both non-authoritative and both validated by the engine before
they touch state:

1. **Narration** — atmospheric in-character GM flavor text.
2. **Loose-intent parsing** — turning "i'll go with sam" into `vote: Sam`.

If no Featherless key is configured, the GM falls back to built-in atmospheric
text and the game runs exactly the same — so you can develop and demo offline.

---

## See it run with zero setup

No API keys, no bots — watch a full game play out in your terminal. This drives
the **real** engine through the **real** dispatch path with a printing fake
client, so the routing you see is the routing that runs live:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python simulate.py
```

You'll see every message tagged `[PUBLIC]` (Discord town square) or `[DM name]`
(that player's private Telegram) — the two-channel split, made visible.

Run the tests:

```bash
python -m pytest -q        # or: python tests/test_game.py
```

---

## Run it live across real channels

### 1. Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in the values below
```

### 2. Get a Caspian key

Either use the CLI:

```bash
pipx install caspian-cli   # or: uvx caspian-cli
caspian init               # writes CASPIAN_API_KEY + CASPIAN_BASE_URL to .env
```

…or grab a sandbox key directly:

```bash
curl -s -X POST https://api.trycaspianai.com/v1/projects/sandbox \
  -H 'Content-Type: application/json' -d '{"name":"werewolf-gm"}'
# -> {"project_id":"...","api_key":"comm_sandbox_..."}
```

### 3. Get channel tokens

- **Telegram:** create a bot with [@BotFather](https://t.me/BotFather), copy the
  token into `TELEGRAM_BOT_TOKEN`.
- **Discord:** leave `DISCORD_BOT_TOKEN` blank to use Caspian's one-click shared
  bot (the app prints an `authorize_url` — open it and pick your server), or set
  your own bot token from [discord.com/developers](https://discord.com/developers).

### 4. Run

```bash
python -m werewolf_gm
```

The GM connects both channels through one client and starts listening.

---

## How to play

1. **Lobby** — each player DMs the Telegram bot `join <name>`. This enrolls them
   *and* captures their private conversation, so the GM can DM secret info later
   without cold-initiating to a stranger.
2. **Gather** — everyone posts once in the Discord channel so the GM binds the
   town square (and links each Discord name to the player who joined on Telegram).
3. **Start** — anyone sends `start` (needs ≥ 5 players). Roles are dealt privately.
4. **Night** (DMs) — the werewolf, seer, and doctor each get a private prompt
   with **tap-to-pick buttons** (one per living player) and reply. Type a name if
   you prefer — both paths run identical rule logic. The seer gets a private result.
5. **Dawn** (Discord) — the GM narrates who died (or was saved).
6. **Day** (Discord) — open debate; players **tap a vote button** or type an
   accusation; the GM tallies the lynch.
7. Repeat night → day until a faction wins.

Buttons ride on the SDK's provider-neutral `blocks`, so they render as real
tappable actions on Discord/Telegram and degrade to a text hint elsewhere. Taps
arrive on a second handler, `@client.on_interaction`, and funnel into the exact
same apply-logic as typed messages — so the two input paths can't drift apart.

## Project layout

```
werewolf_gm/
├── __main__.py    # wires CommClient, connects channels, ONE handler, listen()
├── engine.py      # GameEngine: state machine + rule enforcement (deterministic)
├── roles.py       # role assignment + win-condition checks (pure)
├── narrator.py    # Featherless: narration + intent parsing (+ offline fallback)
└── config.py      # env loading
simulate.py        # offline, no-token terminal playthrough
tests/test_game.py # full-game tests against a fake client
```

## Rules compliance

- ✅ Uses `caspian-sdk` — all messaging goes through one `CommClient`.
- ✅ Runs on **two** channels (Discord + Telegram) through **one**
  `@client.on_message`; routing is by message, not per-channel duplication.
- ✅ Public repo, secrets in `.env` (gitignored), `.env.example` committed.
- ✅ Inference on Featherless.ai (OpenAI-compatible), with an offline fallback.
# caspian
