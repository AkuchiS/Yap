"""The dictation daemon: wire hotkey -> record -> transcribe -> clean -> inject."""

from __future__ import annotations

import sys
import threading
import time
from typing import Any, Optional

import numpy as np

from . import cleanup, config
from .audio import Recorder
from .hotkey import HotkeyListener, combo_warning, describe_mode
from .inject import Injector
from .integration import Integration
from .learn import VocabLearner
from .stt import build_engine
from .text import apply_replacements, build_prompt, normalize_case

_LEVELS = {"quiet": 0, "normal": 1, "debug": 2}

_WAYLAND_HELP = (
    "yap: Wayland session detected — the OS blocks apps from grabbing global\n"
    "     hotkeys, so the key listener won't fire in Wayland windows (no choice of\n"
    "     key fixes this). Bind a key in your compositor to drive yap instead:\n"
    "       Hyprland :  bind = SUPER, D, exec, yap toggle\n"
    "       GNOME/KDE:  add a custom shortcut that runs:  yap toggle\n"
    "     The control socket is up now, so `yap toggle` works while this runs."
)


class App:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.engine = build_engine(cfg)
        self.recorder = Recorder(cfg["audio"])
        self.injector = Injector(cfg["inject"])
        self.integration = Integration(cfg)
        self.learner = VocabLearner(cfg)
        self._refresh_prompt()  # fold any already-learned words into the glossary
        self.samplerate = int(cfg["audio"].get("samplerate", 16000))
        self.verbosity = _LEVELS.get(cfg.get("verbosity", "normal"), 1)
        # Optional callback for a GUI (menu-bar app) to reflect state:
        # called with "idle" | "listening" | "transcribing".
        self.status_cb = None
        # Optional GUI notifier for one-off messages (e.g. "Learned: DIME").
        self.notify_cb = None
        # Optional live-preview sink (the menu-bar bubble): called with the words so
        # far while you're still speaking, then once with the final text.
        self.preview_cb = None
        self._take = 0                 # bumps every recording; stale previews check it
        self._typer = None             # live typing into the box (this take), if on

        self._stop_event = threading.Event()
        self._record_thread: Optional[threading.Thread] = None
        self._audio: Optional[np.ndarray] = None
        self._busy = threading.Lock()  # don't start while still transcribing
        self._last_injection = ""      # what we last typed (for `relearn`)
        self._relearn_listener = None
        self._recording = False        # is dictation currently capturing? (for toggle)
        self._ipc = None               # control socket (Wayland keybind / scripts)

    def _status(self, state: str) -> None:
        if self.status_cb:
            try:
                self.status_cb(state)
            except Exception:
                pass

    def _refresh_prompt(self) -> None:
        """Rebuild the Whisper biasing prompt from manual + auto-learned words."""
        words = list(self.cfg.get("vocabulary", [])) + self.learner.words()
        try:
            self.engine.prompt = build_prompt(words)
        except Exception:
            pass

    def _notify(self, msg: str) -> None:
        """One-off message to the user — via the GUI notifier if set, else the log."""
        if self.notify_cb:
            try:
                self.notify_cb(msg)
                return
            except Exception:
                pass
        self._log(msg, 1)

    def _said(self, msg: str) -> str:
        self._notify(msg)
        return msg

    def on_relearn(self) -> str:
        """Learn from your last correction: diff the clipboard (your fixed text)
        against what yap last typed, save the changes, and hot-apply (no restart).
        Triggered by the relearn hotkey or the menu-bar / tray item."""
        from .inject import clipboard_get
        from .learn import diff_corrections

        last = (getattr(self, "_last_injection", "") or "").strip()
        if not last:
            return self._said("Nothing to relearn yet — dictate something first.")
        corrected = (clipboard_get() or "").strip()
        if not corrected or corrected == last:
            return self._said("Copy your corrected text first, then trigger relearn.")
        fixes, casings = diff_corrections(last, corrected)
        if not fixes and not casings:
            return self._said("Couldn't spot a short word-fix there. Relearn learns brief swaps "
                              "(a mis-heard word into the right one) -- copy just the corrected word, "
                              "or use 'Remember the copied word' to save one outright.")
        cfg = config.load()
        cfg.setdefault("replacements", {}).update(fixes)
        vocab = cfg.setdefault("vocabulary", [])
        for c in casings:
            if c not in vocab:
                vocab.append(c)
        config.save(cfg)
        self.cfg = cfg  # hot-apply: the next utterance uses it (no restart)
        try:
            self._refresh_prompt()
        except Exception:
            pass
        return self._said("Learned: " + ", ".join(list(fixes.values()) + casings))

    # ---- "Edit saved words…" ------------------------------------------------
    def saved_words_path(self):
        from .wordsfile import FILE_NAME
        return config.config_dir() / FILE_NAME

    def open_saved_words(self) -> str:
        """Write the editable words file and open it in TextEdit."""
        import subprocess
        from . import wordsfile

        cfg = config.load()
        path = self.saved_words_path()
        path.write_text(wordsfile.render(cfg.get("vocabulary", []),
                                         cfg.get("replacements", {}),
                                         self.learner.words()), encoding="utf-8")
        self._words_mtime = path.stat().st_mtime
        self._watch_saved_words()
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-e", str(path)])
        return str(path)

    def _watch_saved_words(self) -> None:
        if getattr(self, "_words_watcher", None):
            return

        def loop():
            while True:
                time.sleep(1.0)
                try:
                    m = self.saved_words_path().stat().st_mtime
                except OSError:
                    continue
                if m != getattr(self, "_words_mtime", None):
                    self._words_mtime = m
                    try:
                        self._self_note(self.apply_saved_words())
                    except Exception as e:
                        self._log(f"yap: couldn't read saved words ({e})", 0)

        self._words_watcher = threading.Thread(target=loop, daemon=True)
        self._words_watcher.start()

    def _self_note(self, msg: str) -> None:
        if msg:
            self._notify(msg)

    def apply_saved_words(self) -> str:
        """Read the edited file back into Yap's settings (no restart)."""
        from . import wordsfile

        vocab, fixes, learned = wordsfile.parse(
            self.saved_words_path().read_text(encoding="utf-8"))
        cfg = config.load()
        before_learned = self.learner.words()
        keep = {w.lower() for w in learned} | {w.lower() for w in vocab}
        dropped = [w for w in before_learned if w.lower() not in keep]
        cfg["vocabulary"] = vocab
        cfg["replacements"] = fixes
        if dropped:
            lc = cfg.setdefault("learning", {})
            never = lc.setdefault("never_learn", [])
            for w in dropped:
                if w.lower() not in {n.lower() for n in never}:
                    never.append(w)
        config.save(cfg)
        self.cfg = cfg
        self.learner.refresh(cfg)
        for w in dropped:
            self.learner.forget(w)
        self._refresh_prompt()
        return (f"Saved words updated: {len(vocab)} words, {len(fixes)} fixes"
                + (f", forgot {len(dropped)}" if dropped else ""))

    def on_remember(self) -> str:
        """Foolproof: take whatever's on the clipboard and add it to the vocabulary
        outright (no diffing, no last-dictation needed). One copied word = one saved term."""
        from .inject import clipboard_get
        word = (clipboard_get() or "").strip()
        if not word:
            return self._said("Copy a word first, then choose 'Remember the copied word'.")
        if len(word) > 64 or len(word.split()) > 6:
            return self._said("That's a lot to remember as one term -- copy just the word or short phrase.")
        cfg = config.load()
        vocab = cfg.setdefault("vocabulary", [])
        if word in vocab:
            return self._said("Already remembered: " + word)
        vocab.append(word)
        config.save(cfg)
        self.cfg = cfg  # hot-apply
        try:
            self._refresh_prompt()
        except Exception:
            pass
        return self._said("Remembered: " + word)

    def stop_relearn(self) -> None:
        if self._relearn_listener is not None:
            try:
                self._relearn_listener.stop()
            except Exception:
                pass

    # ---- hotkey callbacks ---------------------------------------------------
    def on_start(self):
        if not self._busy.acquire(blocking=False):
            return  # previous transcription still running; ignore
        self._stop_event.clear()
        self._audio = None
        self.recorder.reset_live()
        self._take += 1

        def _rec():
            self._audio = self.recorder.record_until(self._stop_event)

        self._record_thread = threading.Thread(target=_rec, daemon=True)
        self._record_thread.start()
        self._recording = True
        # tell other voice apps: pause — and remember which app we're dictating into
        self._active_app = self.integration.record_started()
        self._typer = None
        if self._preview_enabled() and self.live_typing_for(self._active_app):
            from . import livetype
            self._typer = livetype.new_typer()
        self._status("listening")
        if self._preview_enabled():
            threading.Thread(target=self._preview_loop, args=(self._take,),
                             daemon=True).start()
        app_note = f" → {self._active_app}" if self._active_app else ""
        self._log(f"● listening…{app_note}", 1)

    def on_stop(self):
        # Only finish a recording that actually started. If the key went down while
        # the previous utterance was still transcribing, on_start bailed out without
        # taking the lock — finishing here would re-transcribe and re-paste the
        # PREVIOUS audio, then release a lock we never held.
        if not self._recording:
            return
        self._recording = False
        self._released = time.monotonic()   # for the "pasted N s after release" log
        self._stop_event.set()
        self._status("transcribing")
        self._log("◼ processing…", 2)
        # process off the hotkey thread so the listener stays responsive
        threading.Thread(target=self._finish, daemon=True).start()

    # ---- live preview -------------------------------------------------------
    def _preview_enabled(self) -> bool:
        """Only with a GUI to show it, and only for the LOCAL engine: previewing
        through a cloud engine would upload audio twice a second (cost + privacy)."""
        pv = self.cfg.get("preview") or {}
        return (self.preview_cb is not None and bool(pv.get("enabled", True))
                and getattr(self.engine, "name", "") == "local")

    def live_typing_for(self, app_name) -> bool:
        """Type words into the box as you speak (instead of the bubble)?"""
        lt = self.cfg.get("live_type") or {}
        if not lt.get("enabled"):
            return False
        skip = [str(a).lower() for a in (lt.get("skip_apps") or [])]
        return not (app_name and str(app_name).lower() in skip)

    def bubble_wanted(self) -> bool:
        """False while this take is being typed straight into the box."""
        return self._typer is None

    def _show_preview(self, text: str) -> None:
        typer = self._typer
        if typer is not None:
            if self._recording:
                try:
                    typer.update(text)
                except Exception as e:
                    self._log(f"yap: live typing stopped ({e})", 1)
                    typer.moved = True
            return
        if self.preview_cb:
            try:
                self.preview_cb(text)
            except Exception:
                pass

    def _polish(self, text: str, eff: dict) -> str:
        """Cheap, deterministic fix-ups shared by preview and final text."""
        text = apply_replacements(text, eff.get("replacements"))
        return normalize_case(text, list(eff.get("vocabulary", []))
                              + self.learner.casing_words())

    def _preview_loop(self, take: int) -> None:
        """While the key is held, re-transcribe the take so far and push the words
        to the bubble. Whisper decodes a whole window in ~0.5 s no matter how
        short the clip, so this refreshes roughly twice a second. The FINAL text
        is still a separate full-accuracy pass over all the audio on release."""
        pv = self.cfg.get("preview") or {}
        interval = float(pv.get("interval", 0.15))
        window = float(pv.get("window_seconds", 25))   # Whisper sees 30 s at most
        if getattr(self.engine, "backend", None):        # Parakeet: whole take, fast
            window = max(window, float(self.recorder.max_seconds))
        sr = self.samplerate
        eff = config.profile_for(self.cfg, getattr(self, "_active_app", None))
        last_secs = 0.0
        time.sleep(0.35)  # let the first audio arrive
        while self._recording and self._take == take:
            secs = self.recorder.live_seconds()
            if secs < 0.5 or secs - last_secs < 0.3:   # nothing new worth decoding
                time.sleep(0.08)
                continue
            last_secs = secs
            audio = self.recorder.snapshot(last_seconds=window)
            if audio is None:
                continue
            try:
                text = self.engine.transcribe_array(audio, sr)
            except Exception as e:
                self._log(f"yap: preview failed ({e}); final text unaffected", 2)
                return
            if not (self._recording and self._take == take):
                return  # released while decoding: the final pass takes over
            text = self._polish(text, eff)
            if secs > window and text:
                text = "… " + text
            if text:
                self._show_preview(text)
            time.sleep(interval)

    def toggle(self):
        """Flip dictation on/off. The entry point for an external trigger — a
        Wayland compositor keybind (`yap toggle`), a script, a Stream Deck —
        mirroring one press of the hotkey."""
        if self._recording:
            self.on_stop()
        else:
            self.on_start()

    def _ipc_command(self, cmd: str) -> str:
        """Dispatch a control-socket command (see `yap.ipc`). Runs on the socket
        thread; on_start/on_stop are already thread-safe (the hotkey calls them off
        the main thread too)."""
        c = (cmd or "").strip().lower()
        if c in ("toggle", ""):
            self.toggle()
            return "recording" if self._recording else "idle"
        if c in ("start", "press"):
            self.on_start()
            return "recording"
        if c in ("stop", "release"):
            self.on_stop()
            return "idle"
        if c == "relearn":
            return "ok " + self.on_relearn()
        if c in ("ping", "status"):
            return "recording" if self._recording else "idle"
        return f"err: unknown command {c!r}"

    def _log(self, msg: str, level: int = 1) -> None:
        # flush so messages appear immediately, even through a pipe
        if self.verbosity >= level:
            print(msg, file=sys.stderr, flush=True)

    def _finish_live(self, text: str) -> str:
        """Settle a live-typed take: retype only the tail that changed."""
        typer, self._typer = self._typer, None
        final = text
        if final and self.injector.trailing_space and not final.endswith((" ", "\n")):
            final += " "
        try:
            how = typer.finish(final)
        except Exception as e:
            self._log(f"yap: live typing failed at the end ({e}); text copied", 0)
            how = "moved"
        if how == "moved":
            from .inject import clipboard_set
            clipboard_set(text)
            self._notify("You switched apps mid-sentence: the text is on your clipboard")
        elif how == "done":
            self._log(f"  ⌨ typed live, fixed {typer.fixed} characters at the end", 1)
        return how

    def _finish(self):
        try:
            if self._record_thread is not None:
                self._record_thread.join()
            audio = self._audio
            if audio is None:
                self._log("… no audio captured (mic blocked or device busy?)", 1)
                return
            secs = audio.shape[0] / self.samplerate
            if audio.shape[0] < self.samplerate * 0.2:
                self._log(f"… too short ({secs:.2f}s), ignored", 2)
                return
            self._log(f"… transcribing {secs:.1f}s…", 2)
            # per-app profile: merge the frontmost app's overrides over the base for
            # this utterance (vocabulary biasing, cleanup, replacements, language).
            eff = config.profile_for(self.cfg, getattr(self, "_active_app", None))
            vocab = list(eff.get("vocabulary", [])) + self.learner.words()
            try:
                self.engine.prompt = build_prompt(vocab)
            except Exception:
                pass
            t0 = time.time()
            text = self.engine.transcribe_array(audio, self.samplerate)
            text = cleanup.maybe_clean(text, eff)
            text = apply_replacements(text, eff.get("replacements"))
            # Force casing only from words you chose (akuchis -> AkuchiS) plus learned
            # CamelCase terms (github -> GitHub). Never from other learned words: a
            # learned "More" or "New" would capitalise every ordinary "more"/"new".
            text = normalize_case(text, list(eff.get("vocabulary", []))
                                  + self.learner.casing_words())
            dt = time.time() - t0
            if not text:
                if self._typer is not None and self._typer.typed:
                    self._finish_live("")   # final heard nothing: take the live words back
                self._log("… no speech detected — try speaking louder/closer", 1)
                return
            self._log(f'✓ "{text}"', 1)
            self._log(f"  ({secs:.1f}s audio, {dt:.1f}s transcribe)", 2)
            how = self._finish_live(text) if self._typer is not None else "inject"
            if how == "inject":
                self._show_preview(text)   # the bubble settles on exactly what's pasted
                self.injector.inject(text)
                self._log("… injected at cursor", 2)
            lag = time.monotonic() - getattr(self, "_released", time.monotonic())
            gpu = getattr(self.engine, "gpu_memory_gb", lambda: 0.0)()
            self._log(f"  ⏱ {secs:.1f}s of speech, pasted {lag:.2f}s after release "
                      f"(transcribe {dt:.2f}s)" + (f", GPU {gpu:.1f} GB" if gpu else ""), 1)
            self._last_injection = text  # in-app relearn (hotkey / menu)
            try:  # also persist so the `yap relearn` CLI can use it
                (config.config_dir() / "last_injection.txt").write_text(text, encoding="utf-8")
            except Exception:
                pass
            # learn from what you just said; fold new words into future biasing
            learned = self.learner.observe(text)
            if learned:
                self._refresh_prompt()
                self._log(f"  + learned: {', '.join(learned)}", 1)
        except Exception as e:
            self._log(f"yap: error during transcription: {e}", 0)
            if self.verbosity >= _LEVELS["debug"]:
                import traceback

                traceback.print_exc()
        finally:
            self._typer = None
            # resume other voice apps, reporting the same app we paused for
            self.integration.record_stopped(getattr(self, "_active_app", None))
            self._status("idle")
            self._busy.release()

    # ---- lifecycle ----------------------------------------------------------
    def start_background(self, use_global_hotkey: bool = True):
        """Warm up and start the hotkey listener without blocking.

        Returns the listener. Used by GUIs (the menu-bar app) that own the main
        loop themselves. Call listener.stop() to shut down.

        Set ``use_global_hotkey=False`` to warm the engine and bring up the
        control socket WITHOUT the pynput listener — the macOS menu-bar app uses
        this and drives on_start/on_stop from its own main-thread Quartz key tap
        (see ``yap/mac_tap.py``), the only listener macOS 26 trusts in-process.
        Returns None in that case (the caller owns key capture).
        """
        combo = self.cfg["hotkey"]["combo"]
        mode = self.cfg["hotkey"]["mode"]
        warn = combo_warning(combo)
        if warn:
            self._log(f"yap: warning: {warn}", 0)
        t0 = time.monotonic()
        try:
            self.engine.warmup()
        except Exception as e:
            self._log(f"yap: warmup failed: {e}", 0)
            if getattr(self.engine, "backend", None):   # Parakeet couldn't load
                # (offline on first run, disk full, broken GPU stack...) — dictation
                # must still work, so drop back to Whisper rather than fail later.
                from .stt.local_whisper import LocalWhisperEngine

                self.engine = LocalWhisperEngine(self.cfg["local"],
                                                 prompt=getattr(self.engine, "prompt", None))
                try:
                    self.engine.warmup()
                except Exception as e2:
                    self._log(f"yap: Whisper warmup failed too: {e2}", 0)
        if hasattr(self.engine, "resolved_model"):
            try:
                self._log(f"yap: speech model {self.engine.resolved_model()} ready in "
                          f"{time.monotonic() - t0:.1f}s", 0)
            except Exception:
                pass
        self._status("idle")
        # optional second global hotkey: learn from your last correction
        # Control socket: lets an external trigger drive dictation. Essential on
        # Wayland (global hotkeys can't be grabbed there); harmless everywhere else.
        from . import ipc
        from .hotkey import is_wayland
        self._ipc = ipc.Server(self._ipc_command).start()
        if is_wayland():
            self._log(_WAYLAND_HELP, 0)

        if not use_global_hotkey:
            return None  # caller drives on_start/on_stop (macOS Quartz key tap)

        # ONE listener handles BOTH the dictation hotkey and relearn. Never start a
        # second pynput listener — two concurrent ones abort the process on macOS
        # 26 (both touch the Text Input Source API on different threads).
        relearn = (self.cfg.get("hotkey") or {}).get("relearn")
        listener = HotkeyListener(combo, mode, self.on_start, self.on_stop,
                                  relearn_combo=relearn,
                                  on_relearn=self.on_relearn).start()
        if not listener.started and not is_wayland():
            self._log(f"yap: global hotkey listener unavailable ({listener.error}). "
                      "Bind a key to `yap toggle` to dictate.", 0)
        return listener

    def run(self):
        combo = self.cfg["hotkey"]["combo"]
        mode = self.cfg["hotkey"]["mode"]

        self._log(f"yap {_version()} — engine: {self.engine.name}", 1)
        self._log(describe_mode(mode, combo), 1)
        self._log("Warming up model…", 1)
        listener = self.start_background()
        self._log("Ready. (Ctrl+C to quit)\n", 1)
        try:
            if listener.started:
                listener.join()
            elif self._ipc is not None:
                self._ipc.join()   # no global hotkey (Wayland/no-X): stay up for `yap toggle`
            else:
                listener.join()    # nothing to wait on; returns immediately
        except KeyboardInterrupt:
            self._log("\nyap: bye.", 1)
        finally:
            listener.stop()
            if self._ipc is not None:
                self._ipc.stop()
            self.stop_relearn()


def _version() -> str:
    from . import __version__

    return __version__
