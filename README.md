# yap — free voice dictation, everywhere

[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-8A2BE2)](https://github.com/sponsors/AkuchiS)
[![Release](https://img.shields.io/github/v/release/AkuchiS/yap?color=8A2BE2)](https://github.com/AkuchiS/yap/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/AkuchiS/yap/total?color=8A2BE2)](https://github.com/AkuchiS/yap/releases)
[![License: MIT](https://img.shields.io/github/license/AkuchiS/yap?color=8A2BE2)](LICENSE)
![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Windows%20%7C%20Linux-8A2BE2)

Hold a key, talk, and what you said lands at the cursor: your editor, browser, a
chat box, the terminal, wherever you're typing. It's a free, open-source
alternative to Wispr Flow and SuperWhisper, and it runs offline by default.

What you get:

- **It stays private.** Transcription runs locally with Whisper, so there's no
  account, no cloud, no telemetry, and nothing screenshots your screen. Audio only
  leaves your machine if you deliberately switch to a cloud engine.
- **No word caps, no subscription.** Wispr's free tier stops at 2,000 words a week
  and then runs $12–15/mo. yap is MIT-licensed, with no meter and nothing to upsell.
- **Same on every OS.** macOS, Windows and Linux share one config file.
- **Quick.** Faster than real time on CPU with the `base` model, near-instant with
  a GPU or a cloud key.
- **Your keys, your endpoints.** Point it at OpenAI, Groq, or a Whisper server you
  host yourself. There's an optional LLM cleanup pass too, against any
  OpenAI-compatible API.

```
  you: (hold Right Option ⌥)  "send him the q3 numbers by friday"
  yap: Send him the Q3 numbers by Friday.        ← typed at your cursor
```

## Download — no terminal needed

Grab it for your platform — macOS is a signed, notarized app; Windows & Linux install in one line (see [Install](#install)):

| [![macOS](https://img.shields.io/badge/macOS-download_.zip-000000?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/AkuchiS/Yap/releases/latest) | [![Windows](https://img.shields.io/badge/Windows-install-0078D6?style=for-the-badge&logo=windows&logoColor=white)](#install) | [![Linux](https://img.shields.io/badge/Linux-install-FCC624?style=for-the-badge&logo=linux&logoColor=black)](#install) |
|:---:|:---:|:---:|

*macOS download is **Apple Silicon only** (M1 or later).*

> **macOS:** signed & notarized — just open it. On first launch, **Allow** the Microphone, Accessibility, and Input Monitoring prompts; after allowing Accessibility, **quit and reopen Yap once** so the hotkey activates. Then hold your hotkey and talk. Comfortable with a terminal? See [Install](#install) below.

## How it compares

| | Wispr Flow | **yap** |
|---|---|---|
| Price | $12–15/mo (free tier: 2k words/wk) | **Free, unlimited** |
| Offline mode | ❌ cloud only | ✅ **local Whisper by default** |
| Sends audio to a server | Always | Only if you opt into a cloud engine |
| Screenshots active window | Yes (for "context") | **Never** |
| Open source | ❌ | ✅ MIT |
| Platforms | Mac/Win/iOS/Android | Mac/Win/Linux |

## Install

Requires **Python 3.9–3.13** (3.14 is too new — some native deps don't have
wheels for it yet). The local engine downloads a small Whisper model on first use.

**Any OS — one line** (recommended, and the way to install on **Windows**), via
[pipx](https://pipx.pypa.io):

```bash
pipx install "yap-dictation[full] @ git+https://github.com/AkuchiS/yap"
yap run
```

The `[full]` extra pulls the desktop bits (macOS menu-bar `rumps`); plain `git+…`
installs the core CLI only, so `yap app` won't start without it.

**macOS / Linux — clone + installer** (sets up the pipx env for you):

```bash
git clone https://github.com/AkuchiS/yap.git && cd yap && ./install.sh && yap run
```

> `./install.sh` is a **bash script — macOS/Linux only**. On **Windows**, use the
> pipx one-liner above (from PowerShell or any terminal). Then hold **Right
> Option**, speak, and let go; your words land at the cursor.

### Per-OS extras

- **macOS** — grant your terminal **Accessibility** and **Microphone** permission:
  *System Settings → Privacy & Security → Accessibility / Microphone*. Without
  Accessibility, the paste keystroke is silently ignored.
- **Linux (X11)** — works out of the box. For clipboard fallback install one of
  `xclip` / `xsel`. On **Wayland**, install `wl-clipboard`; some compositors
  restrict synthetic keystrokes — use `--engine local` with
  `inject.method = "type"` if paste doesn't land.
- **Windows** — no extra steps; run from a normal terminal. **Updating:** stop yap
  first (Ctrl-C the `yap run` window / quit the app) before `pipx upgrade
  yap-dictation` — a running worker holds `yap.exe` open, so an in-place upgrade
  otherwise hits `WinError 32` (file in use).

## Usage

```bash
yap run                       # start the daemon; hold your hotkey and talk
yap app                       # tray app: menu-bar (macOS) / system tray (Win/Linux)
yap transcribe meeting.m4a    # one-shot: transcribe a file, print the text
yap vocab add PostgreSQL      # teach it your words (see below)
yap hardware                  # show your specs + the model it'll auto-pick
yap doctor                    # diagnose permissions / hotkey / mic / clipboard
yap devices                   # list microphones
yap config show               # print effective config
yap license                   # show your install date + early-adopter code
yap update                    # check GitHub for a newer release
```

### Adapts to your machine

The default model is `"auto"` — yap detects your CPU/RAM/chip and picks a size
that stays responsive: `tiny.en` on very old/light machines, `base.en` on a
2019-era laptop, `small.en` on modern hardware, GPU-accelerated if you have
CUDA. Run `yap hardware` to see the pick, or pin one with
`yap config set local.model '"small"'`.

### Picking a microphone (laptops, docks & external displays)

yap uses your system default mic, which is usually fine. Where it bites is docking
a laptop to a monitor. Plenty of monitors, USB-C docks and webcams have their own
mic built in, and the OS tends to make *that* the default the moment you plug in,
so you end up recording from a mic across the room (or one that doesn't really
work). It's not a mac quirk; Windows and Linux docks do the same thing.

The fix is to pin the mic you actually want:

```bash
yap devices                                       # list mics, and show which one yap picks
yap config set audio.device '"Studio Display"'    # match by name (substring, case-insensitive)
```

If you dock and undock a lot, give it a list instead of one name. yap re-checks on
every keypress and uses the first one that's actually plugged in, so closing the
lid (built-in mic gone) just falls through to the next:

```bash
yap config set audio.device '["MacBook Pro Microphone", "Studio Display"]'
yap config set audio.device '["Built-in", "Dell Monitor", "USB"]'   # Windows/Linux style
```

`yap devices` prints a `yap will use: …` line so you can see what it picked.

Some external mics only run at 48 kHz. yap records at whatever rate the mic offers
and resamples to 16 kHz itself, so those are fine. If the recording light comes on
but nothing gets typed, run `yap run --debug` in a terminal and it'll say why: it
couldn't open the mic, no audio arrived, or what it heard was silent.

### Plays nice with other voice apps (context-aware handoff)

yap only holds the mic *while you hold the hotkey*, so it doesn't fight your
other tools. If you run your own always-listening assistant, point the
integration hooks at it so it pauses while you dictate and resumes after:

```bash
yap config set integration.on_record_start '"myassistant pause"'
yap config set integration.on_record_stop  '"myassistant resume"'
```

Each hook runs with **context** in its environment, so the handoff can be smart
about the OS and *which app you're dictating into*:

| var | value |
|---|---|
| `YAP_EVENT` | `start` or `stop` |
| `YAP_OS` | `darwin` / `win32` / `linux` |
| `YAP_ACTIVE_APP` | the frontmost app (e.g. `Slack`, `Code`, `Terminal`) |

For example, *don't* pause your assistant when you're dictating **into** it:

```bash
yap config set integration.on_record_start \
  '"[ \"$YAP_ACTIVE_APP\" = \"MyAssistant\" ] || myassistant pause"'
yap config set integration.on_record_stop \
  '"[ \"$YAP_ACTIVE_APP\" = \"MyAssistant\" ] || myassistant resume"'
```

Same context is written to `integration.state_file` as
`{"active": bool, "os": "...", "active_app": "..."}` if you'd rather poll.

By default yap is **push-to-talk on a single key** (like Wispr's "hold to
dictate"): **hold Right Option ⌥** on macOS (Right Ctrl elsewhere), speak, and
release to transcribe.

### Per-app profiles

Dictating into different apps? Give each one its own settings. yap merges the
matching app's overrides over your base config **for that utterance**, matched by
the frontmost app's name — perfect for app-specific jargon, or turning the LLM
cleanup on in chat but off in your terminal:

```bash
yap config set 'app_profiles.Slack.cleanup.enabled' true
yap config set 'app_profiles.Terminal.vocabulary' '["kubectl","stderr","grep"]'
yap config set 'app_profiles.Code.local.language' '"en"'
```

Matching is exact first, then a case-insensitive substring (so `Slack` also matches
an app reported as `Slack — chat`). Anything you don't override falls back to base.

### Choosing a hotkey

```bash
yap config set hotkey.combo '"<alt_r>"'    # Right Option ⌥ (macOS default)
yap config set hotkey.combo '"<cmd_r>"'    # Right Command
yap config set hotkey.combo '"<f9>"'       # a function key
yap config set hotkey.combo '"<ctrl>+<alt>"'   # a two-key combo
yap config set hotkey.mode  '"toggle"'     # press to start, press to stop
```

> **Why not the Fn / 🌐 key?** It's the obvious one-finger choice, but on macOS
> the Fn key emits no real keypress — only a hidden hardware flag — so the
> cross-platform input library can't see it. Right Option gives you the same
> one-key feel and works reliably. (A native Fn backend is on the roadmap.)

### Linux: Wayland (Hyprland, GNOME, KDE)

Wayland **deliberately stops apps from grabbing global hotkeys** — it's a security
design, not a yap bug. So yap's built-in key listener can't see your keypresses in
a native Wayland session, no matter which key you pick. (X11/Xorg sessions are
unaffected — the hotkey works as normal.)

The fix is to let your **compositor** own the key and have it poke yap, which runs
a small local control socket for exactly this:

```bash
yap run            # or: yap app   — leave it running; it prints the same hint
```

Then bind a key in your compositor to **`yap toggle`** (start/stop dictation):

```ini
# Hyprland (~/.config/hypr/hyprland.conf)
bind = SUPER, D, exec, yap toggle
```

- **GNOME / KDE:** Settings → Keyboard → *Custom Shortcuts* → add one that runs
  `yap toggle`.
- **True push-to-talk** (hold to talk) on a compositor that fires on press *and*
  release — e.g. Hyprland — use the press/release trigger:
  ```ini
  bind  = SUPER, D, exec, yap ptt press
  bindrt = SUPER, D, exec, yap ptt release
  ```

`yap toggle` is silent and returns immediately, so it's clean to wire to a keybind.
Not sure which session you're in? `yap doctor` tells you and prints these steps.

## Teach it your words

Like Wispr, yap can learn the names and jargon you use so they come out right
instead of being guessed at ("PostgreSQL", not "post grey sequel"):

```bash
yap vocab add PostgreSQL Anthropic Kubernetes # bias recognition toward these
yap vocab fix "github" "GitHub"               # always rewrite a misheard word
yap vocab list
```

`vocab add` feeds Whisper a glossary hint (helps it *spell* unfamiliar words);
`vocab fix` is a guaranteed find/replace for words it *consistently* mangles.

**Casing sticks too.** Whisper writes proper nouns in lower case, so add a word
the way you want it written and yap fixes the casing every time — no retyping:

```bash
yap vocab add AkuchiS DIME PostgreSQL   # now "akuchis"/"dime" come out AkuchiS/DIME
```

### Learn from a correction

Fixed something yap got wrong? Teach it in one move: correct the text, **select and
copy** it, then press the **relearn hotkey** (default **⌘⌥L** on macOS, **Ctrl+Alt+L**
elsewhere) — or click **"Learn from my last correction"** in the menu-bar / tray. yap
diffs your clipboard against what it last typed and saves the differences: casing fixes
go to your vocabulary, spelling fixes become replacements — applied immediately, no
restart. Nothing runs in the background watching you; *you* trigger it.

```bash
yap config set hotkey.relearn '"<cmd>+<alt>+l"'   # change it, or "" to disable
```

(There's also a plain `yap relearn` on the command line if you prefer.)

### It also learns on its own

By default yap **watches what you dictate** and learns the proper nouns, jargon,
and acronyms you use repeatedly — adding them to your glossary automatically
(capped, persisted, and never one-offs). So names like `PostgreSQL` or `Kubernetes`
start coming out right after you've used them a few times, with no effort.

```bash
yap vocab learned          # see what it's picked up
yap vocab forget Foo       # drop something it learned by mistake
```

Tune or disable it in config under `learning` (`enabled`, `min_count`,
`max_words`). It only ever learns repeated words and is capped, so it can't run
away or hurt accuracy.

## Quiet vs. verbose

By default yap prints just `● listening…` and the final `✓ "transcript"`.
Want silence (e.g. running it as a background app)? `yap run --quiet`.
Debugging? `yap run --debug` narrates every stage.

## Configuration

Config is a JSON file (`yap config path` to find it). Secrets are **never**
stored here — API keys are read from environment variables. Common tweaks:

```bash
# Use a cloud engine for speed (bring your own key):
export YAP_API_KEY=gsk_...                 # e.g. a Groq key
yap config set engine '"cloud"'

# Turn on the optional LLM cleanup pass (punctuation, filler removal):
export OPENROUTER_API_KEY=sk-or-...
yap config set cleanup.enabled true

# Choose a specific microphone (index from `yap devices`):
yap config set audio.device 3

# Paste vs. direct typing:
yap config set inject.method '"type"'      # if clipboard paste misbehaves
```

Engines:

| `engine` | What runs | Cost | Privacy |
|---|---|---|---|
| `local` *(default)* | Parakeet or faster-whisper on your machine (see below) | free | audio never leaves the machine |
| `cloud` | any OpenAI-compatible `/audio/transcriptions` | your key | audio sent to that endpoint |

Which on-device model `local` runs (`local.backend`):

| Machine | `auto` *(default)* picks | Why |
|---|---|---|
| Apple Silicon Mac (M1 and later) | **Parakeet** on the GPU (MLX) | ~7× faster: 22 s of speech in ~0.3 s vs ~1.8 s (M5 Max) |
| Intel Mac, Windows, Linux | **Whisper** (faster-whisper; CUDA if you have an NVIDIA GPU) | Parakeet on a CPU is only a little faster than Whisper there |

Parakeet works on every OS. To try it on Windows, Linux or an Intel Mac:
`pip install "yap-dictation[parakeet]"`, then
`yap config set local.backend '"parakeet"'` (runs on the CPU via ONNX).
Force the original engine anywhere with `yap config set local.backend '"whisper"'`.
If Parakeet can't load (for example, offline on first run, before its one-off
download: about 2.5 GB on a Mac, 1.2 GB for the ONNX build), Yap falls back to
Whisper automatically. Parakeet ignores the Whisper vocabulary prompt; your
vocabulary still fixes spelling and casing after recognition.

Local model sizes (set `local.model`): `auto` *(default — adapts to your
machine)*, `tiny.en`, `base.en`, `small`, `medium`, `large-v3`. Bigger = more
accurate, slower, more RAM.

## Build a real, standalone app

For a proper app that shows **yap + your icon** in macOS permission dialogs (not
"Python") and needs no separate Python install, freeze it with PyInstaller. The
app bundles its own interpreter + the Whisper stack.

```bash
yap icon ~/Downloads/yap-icon.png        # (optional) your icon first

# macOS  → dist/Yap.app (local candidate; installed app stays intact)
./packaging/build_macos.sh

# Linux  → dist/yap/  (sudo apt install libportaudio2 for the mic)
./packaging/build_linux.sh

# Windows → dist\yap\yap.exe
powershell -ExecutionPolicy Bypass -File .\packaging\build_windows.ps1
```

Tips: set `YAP_BUILD_PY=python3.12` to freeze with a specific (mature) Python;
`YAP_MENUBAR_ONLY=1` hides the macOS Dock icon. After building on macOS, open the
app and grant **yap** Microphone + Accessibility + Input Monitoring — now shown
under the yap name and icon. Verify any build with `yap selftest`.
For a distributable macOS app, use the Developer ID signing and notarization
workflow in [RELEASE.md](RELEASE.md).

### Quick wrapper app (no freeze)

If you just want a Dock launcher fast and don't mind that permissions show under
"Python", `yap bundle --login` makes a lightweight `~/Applications/yap.app` that
calls your installed yap. Good for personal use; the frozen build above is the
one to ship.

## Run the CLI in the background

If you installed the command-line version instead of the signed macOS app, a
login agent can run it without a terminal window:

```bash
yap autostart          # runs yap in the background now + at every login
yap autostart --off    # turn it back off
```

Then hold your hotkey and dictate, forever. (First time, grant the Python it
points at **Input Monitoring + Accessibility** once — see below.)

> **macOS note:** the signed `Yap.app` download is the recommended route on
> macOS 26. It uses an in-process, main-thread Quartz key tap and keeps all three
> permission grants attached to the signed app. Use `yap autostart` only for a
> command-line installation.

**Other platforms:** `yap autostart` also sets up a systemd **user** service on
Linux. Windows: add a shortcut to `yap run` in the Startup folder.

## macOS permissions (read this if the hotkey "does nothing")

yap needs three macOS permissions: **Microphone** (to hear you), **Input
Monitoring** (to see your hotkey), and **Accessibility** (to type at your
cursor). The current app opens a guided setup on first launch. If a permission
still shows as missing, add yap **by hand**:

On macOS 27, **Accessibility** is shown as **Device Control and Data Access**.

1. In System Settings → Privacy & Security → **Microphone**, turn **Yap** on.
2. Go to **Input Monitoring** → click **`+`** →
   press **⌘⇧G**, enter `/Applications/Yap.app`, **Add**, toggle it **on**.
3. Do the same under **Device Control and Data Access** on macOS 27, or
   **Accessibility** on earlier macOS releases.
4. **Quit Yap fully and reopen it** — grants only take effect on relaunch.

Running the CLI (`yap run`) from a terminal instead of the app? Grant **your
terminal app** those two permissions rather than Yap.app.

**Locally rebuilt the app and it stopped working?** An ad-hoc build's identity
changes, so old grants can go stale and show "on" but not apply. Reset and
re-add: `tccutil reset All com.yap.dictation`, then repeat the steps above. The
Developer-ID signed release download keeps a stable identity across updates.

## Privacy

With the default `local` engine, yap is **100% offline** — disconnect your
network and it still works. It records audio only while you hold/toggle the
hotkey, keeps nothing on disk, and phones no one home. Cloud engines and the
optional cleanup pass are strictly opt-in and only ever talk to the endpoint
*you* configure.

## Early adopters

yap stamps the date of its first run on your machine — a tiny local
`install.json`, kept on-device and never uploaded. There's no paywall today. But
if a paid tier ever appears, everyone who installed *before* that day keeps the
free version: run `yap license` to see your install date and a portable code that
proves it.

## Support

yap is free and open source — built by a retired veteran, in his spare time,
because dictation shouldn't be locked behind a subscription. If it saves you
time, a small donation helps cover real costs (like Apple's $99/yr signing fee
for warning-free Mac builds) and keeps it moving. Totally optional. yap is free
today — and **early adopters stay free for good**: if a paid tier ever arrives,
everyone who installed before it keeps the free version (see
[Early adopters](#early-adopters)).

❤️ [**Sponsor on GitHub**](https://github.com/sponsors/AkuchiS)

## License

MIT — see [LICENSE](LICENSE). Built on
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) /
[OpenAI Whisper](https://github.com/openai/whisper).
