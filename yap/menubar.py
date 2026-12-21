"""macOS menu-bar app — the icon-in-the-menu-bar dictation experience.

Architecture (important): EVERYTHING runs in THIS process — the trusted Yap.app
the user grants. The global hotkey is a Quartz CGEventTap installed on the MAIN
run loop (see ``yap/mac_tap.py``); its callback fires on the main thread, which
is the rule macOS 26 enforces for a UI app touching the Text Input Source API.
Recording, transcription and injection run in-process too, so the Accessibility /
Input-Monitoring / Microphone grants the user gives Yap.app actually apply to the
code doing the work.

This replaced the earlier design that spawned a separate ``yap run`` daemon for
the keyboard/mic work: macOS TCC does NOT extend an app's permission grant to a
process it spawns, so that child was reported "not trusted" and recorded silence.
Keeping the listener in THIS process, on the main thread, satisfies both
constraints at once — trusted AND crash-free on macOS 26.

Requires `rumps` (macOS only):  pip install "yap-dictation[macos]"
Launch with:  yap app
"""

from __future__ import annotations

import sys
import threading
from typing import Any, Optional

from . import config

# Menu-bar state glyphs (used as the title; the brand icon, if available, sits
# beside them). Kept as text so the app needs no asset files to show *something*.
_GLYPH = {"idle": "🎙", "listening": "🔴", "transcribing": "⏳", "starting": "…"}


def _request_permissions() -> None:
    """Ask macOS for the permissions yap needs so Yap.app *appears* in System
    Settings → Privacy & Security and can be granted. Because capture now runs in
    THIS process, the grant the user gives here is the grant the key tap uses."""
    try:
        try:
            from ApplicationServices import (  # type: ignore
                AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt)
        except Exception:
            from HIServices import (  # type: ignore
                AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt)
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
    except Exception as e:
        print(f"yap: could not request Accessibility ({e})", file=sys.stderr)
    try:
        import ctypes
        iokit = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/IOKit.framework/IOKit")
        iokit.IOHIDRequestAccess.restype = ctypes.c_bool
        iokit.IOHIDRequestAccess.argtypes = [ctypes.c_uint32]
        iokit.IOHIDRequestAccess(1)  # kIOHIDRequestTypeListenEvent (Input Monitoring)
    except Exception as e:
        print(f"yap: could not request Input Monitoring ({e})", file=sys.stderr)


def _tee_logs_to_file() -> None:
    """Send this process's stdout+stderr to ~/Library/Logs/yap.log so the
    double-clicked .app — which has no terminal — leaves an inspectable trace
    (engine state, the mic peak, the AVFoundation status, any error)."""
    try:
        import os
        import time
        logp = os.path.expanduser("~/Library/Logs/yap.log")
        os.makedirs(os.path.dirname(logp), exist_ok=True)
        f = open(logp, "a", buffering=1)
        sys.stdout = f
        sys.stderr = f
        from . import __version__
        print(f"\n=== yap {__version__} app start "
              f"{time.strftime('%Y-%m-%d %H:%M:%S')} ===")
    except Exception:
        pass


def _request_microphone(log=print) -> None:
    """Explicitly ask macOS for the Microphone grant via AVFoundation — the only
    way to make the prompt appear and create yap's entry in the Microphone pane
    (it has no "+" to add an app by hand, and a CoreAudio stream-open won't
    prompt). Call AFTER the run loop is up and the app is frontmost, or the
    dialog may never show. Logs each step so a silent failure is diagnosable."""
    try:
        try:
            from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
        except Exception:
            from AVFoundation import AVCaptureDevice  # type: ignore
            AVMediaTypeAudio = "soun"  # AVMediaTypeAudio constant value
    except Exception as e:
        log(f"yap: AVFoundation unavailable — cannot request Microphone ({e})")
        return
    try:
        status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio)
        log(f"yap: mic authorization status={status} "
            "(0=notDetermined 1=restricted 2=denied 3=authorized)")
        if status == 0:
            AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                AVMediaTypeAudio,
                lambda granted: log(f"yap: mic prompt answered granted={bool(granted)}"))
            log("yap: requested microphone access — the allow dialog should appear")
        elif status == 2:
            log("yap: mic is DENIED — reset it then relaunch: "
                "tccutil reset Microphone com.yap.dictation")
    except Exception as e:
        log(f"yap: microphone request failed ({e})")


def _show_in_dock() -> None:
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().setActivationPolicy_(0)  # Regular: Dock + menu bar
    except Exception as e:
        print(f"yap: could not show Dock icon ({e})", file=sys.stderr)


def _set_dock_icon(path: Optional[str]) -> bool:
    if not path:
        return False
    try:
        from AppKit import NSApplication, NSImage
        img = NSImage.alloc().initByReferencingFile_(path)
        if img is not None and img.isValid():
            NSApplication.sharedApplication().setApplicationIconImage_(img)
            return True
    except Exception as e:
        print(f"yap: could not set Dock icon ({e})", file=sys.stderr)
    return False


def run(cfg: dict[str, Any]) -> int:
    if sys.platform != "darwin":
        print("yap app: the menu-bar app is macOS-only for now. Use `yap run` "
              "elsewhere.", file=sys.stderr)
        return 2
    _tee_logs_to_file()  # capture everything to ~/Library/Logs/yap.log for the .app
    try:
        import rumps
    except Exception:
        print("yap app: needs rumps. Install it:\n"
              "  pip install rumps    (or: pipx inject yap-dictation rumps)",
              file=sys.stderr)
        return 2

    from . import mac_tap
    from .app import App
    from .hotkey import describe_mode

    _request_permissions()
    icon_path = config.icon_path(cfg)
    mode, combo = cfg["hotkey"]["mode"], cfg["hotkey"]["combo"]

    class YapBar(rumps.App):
        def __init__(self):
            super().__init__("Yap", title=_GLYPH["starting"], icon=icon_path,
                             template=False, quit_button=None)
            if not (cfg.get("app", {}) or {}).get("menubar_only"):
                _show_in_dock()
            _set_dock_icon(icon_path)
            self.app: Optional[App] = None   # in-process engine (set once warm)
            self.tap = None                  # main-thread Quartz key tap
            self.status_item = rumps.MenuItem("Starting the dictation engine…")
            self.update_info = None
            self.update_item = rumps.MenuItem("Check for updates…",
                                               callback=self._update_action)
            self.live_item = rumps.MenuItem("Type words into the box as I speak",
                                            callback=self._toggle_live)
            self.live_item.state = bool((cfg.get("live_type") or {}).get("enabled"))
            self.menu = [
                self.status_item,
                rumps.MenuItem(describe_mode(mode, combo)),
                None,
                rumps.MenuItem("Start / stop dictation", callback=self._toggle),
                rumps.MenuItem("Learn from my last correction", callback=self._relearn),
                rumps.MenuItem("Remember the copied word", callback=self._remember),
                rumps.MenuItem("Edit saved words…", callback=self._edit_words),
                None,
                self.live_item,
                None,
                rumps.MenuItem("Set up permissions…", callback=self._setup),
                self.update_item,
                rumps.MenuItem("Quit Yap", callback=self._quit),
            ]
            # Install the key tap NOW, on this (the main) thread — it's trusted the
            # moment the grants exist. Warm the heavy engine off the UI thread.
            self._install_tap()
            threading.Thread(target=self._boot, daemon=True).start()
            # Keep installed apps from silently drifting several releases behind.
            # This is a cached, once-a-day call to GitHub's public Releases API.
            threading.Thread(target=self._check_update, daemon=True).start()
            # Ask for the mic AFTER the run loop is live and the app is frontmost
            # (a pre-run-loop request often never shows its dialog). One-shot.
            self._mic_timer = rumps.Timer(self._ask_mic, 1.2)
            self._mic_timer.start()

        # -- main-thread UI marshalling -------------------------------------
        def _main(self, fn):
            try:
                from PyObjCTools import AppHelper
                AppHelper.callAfter(fn)
            except Exception:
                try:
                    fn()
                except Exception:
                    pass

        # -- first-run setup (main thread, post-launch) ---------------------
        # A new user has to grant 3 permissions and macOS won't let us do it for
        # them. Rather than leave them staring at a menu-bar icon that silently
        # does nothing, walk them through it with one-tap links to each pane.
        def _ask_mic(self, timer):
            timer.stop()
            try:
                from AppKit import NSApplication
                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            except Exception:
                pass
            from . import first_run
            if first_run.needed():
                first_run.run(print)
            else:
                _request_microphone(print)

        # -- key tap (main thread) ------------------------------------------
        def _install_tap(self):
            self.tap = mac_tap.start(cfg, on_start=self._hk_start,
                                     on_stop=self._hk_stop,
                                     on_relearn=self._hk_relearn)
            if not getattr(self.tap, "ok", False):
                from .permissions import accessibility_system_name
                self.status_item.title = (
                    f"Grant Yap {accessibility_system_name()} + Input Monitoring "
                    "in System Settings, then reopen Yap")
                why = getattr(self.tap, "error", None)
                if why:
                    print(f"yap: key tap not active: {why}", file=sys.stderr)

        # The tap fires on the main thread; guard until the engine is warm.
        def _hk_start(self):
            if self.app is not None:
                self.app.on_start()

        def _hk_stop(self):
            if self.app is not None:
                self.app.on_stop()

        def _hk_relearn(self):
            if self.app is not None:
                self.app.on_relearn()

        # -- engine lifecycle (background) ----------------------------------
        def _boot(self):
            try:
                app = App(cfg)
                app.status_cb = lambda st: self._main(lambda: self._reflect(st))
                app.notify_cb = lambda m: self._main(lambda: self._notify(m))
                # As-you-speak bubble (built lazily on the main thread).
                app.preview_cb = lambda t: self._main(lambda: self._preview(t))
                self._bubble_on = app._preview_enabled()
                # Warm the model + bring up the control socket, but NOT the pynput
                # listener — the main-thread Quartz tap above owns key capture.
                app.start_background(use_global_hotkey=False)
                self.app = app
                if getattr(self.tap, "ok", False):
                    self._main(lambda: setattr(
                        self.status_item, "title",
                        "Ready — hold your hotkey to dictate"))
            except Exception as e:
                self._main(lambda: setattr(self.status_item, "title",
                                           f"couldn't start engine: {e}"))

        def _reflect(self, state):
            self.title = _GLYPH.get(state, _GLYPH["idle"])
            b = self._get_bubble()
            if b is None:
                return
            self._ui_state = state
            # Live typing: the words go straight into the box, so the bubble
            # shrinks to just the purple voice meter.
            compact = self.app is not None and not self.app.bubble_wanted()
            if state == "listening":
                self._meter_start(b)
            else:
                self._meter_stop()
            if state == "listening":
                # Ask the focused app where the cursor is OFF the main thread: this
                # thread also runs the hotkey tap, and a slow app must never stall it.
                self._take_id = getattr(self, "_take_id", 0) + 1
                take = self._take_id

                def locate():
                    import time
                    from . import bubble as _bubble
                    t0 = time.monotonic()
                    anchor = _bubble.focus_anchor()
                    ms = (time.monotonic() - t0) * 1000

                    def show():
                        if self._take_id == take and self._ui_state == "listening":
                            b.listening(anchor, ms, compact=compact)
                    self._main(show)
                threading.Thread(target=locate, daemon=True).start()
            elif state == "transcribing":
                b.finishing()
            else:  # idle: leave the pasted words up a moment, then go
                b.hide(after=0.2 if getattr(b, "_compact", False) else 0.7)

        # -- voice meter (main thread, ~30 updates a second) -----------------
        def _meter_start(self, b):
            self._meter_stop()

            def tick(_t):
                if self.app is not None:
                    b.level(getattr(self.app.recorder, "level", 0.0))
            self._meter_timer = rumps.Timer(tick, 1 / 30)
            self._meter_timer.start()

        def _meter_stop(self):
            t = getattr(self, "_meter_timer", None)
            if t is not None:
                t.stop()
                self._meter_timer = None

        # -- live preview bubble (main thread) ------------------------------
        def _get_bubble(self):
            if not getattr(self, "_bubble_on", False):
                return None
            if getattr(self, "_bubble", None) is None:
                from . import bubble
                self._bubble = bubble.create()
                if self._bubble is None:
                    self._bubble_on = False
            return self._bubble

        def _preview(self, text):
            b = self._get_bubble()
            if b is not None:
                b.text(text)

        # -- menu actions ----------------------------------------------------
        def _toggle(self, _sender):
            if self.app is not None:
                self.app.toggle()

        def _toggle_live(self, sender):
            """Bubble <-> words typed straight into the box. Saved, and applied
            from the next dictation."""
            on = not bool(sender.state)
            saved = config.load()
            saved.setdefault("live_type", {})["enabled"] = on
            config.save(saved)
            if self.app is not None:
                self.app.cfg.setdefault("live_type", {})["enabled"] = on
            sender.state = on
            self._notify("Words will now be typed into the box as you speak" if on
                         else "Back to showing words in the bubble")

        def _relearn(self, _sender):
            if self.app is None:
                self._notify("still starting the engine…")
                return
            self.app.on_relearn()  # result is surfaced via notify_cb

        def _edit_words(self, _sender):
            if self.app is None:
                self._notify("still starting the engine…")
                return
            try:
                self.app.open_saved_words()
            except Exception as e:
                self._notify(f"Couldn't open saved words: {e}")

        def _remember(self, _sender):
            if self.app is None:
                self._notify("still starting the engine…")
                return
            self.app.on_remember()  # result is surfaced via notify_cb

        def _setup(self, _sender):
            """Re-open the guided permission setup any time (e.g. after 'Later',
            or if a grant gets revoked and dictation goes quiet)."""
            from . import first_run
            if first_run.run(print):
                self._install_tap()          # re-arm the key tap now that we're trusted

        # -- updates --------------------------------------------------------
        def _check_update(self, *, force=False, open_when_available=False):
            from . import update as _update

            info = _update.check_for_update(force=force)

            def done():
                if info is None:
                    self.update_item.title = "Check for updates…"
                    if force:
                        self._notify("Couldn't check for updates — you may be offline")
                    return
                if not info["available"]:
                    self.update_info = None
                    self.update_item.title = "Check for updates…"
                    if force:
                        self._notify(f"Yap {info['current']} is up to date")
                    return

                self.update_info = info
                self.update_item.title = (
                    f"Update available: {info['latest']} — download…")
                if open_when_available:
                    if not _update.apply(info):
                        self._notify("Couldn't open the download page")
                else:
                    self._notify(
                        f"Yap {info['latest']} is available — open the Yap menu to download")

            self._main(done)

        def _update_action(self, _sender):
            if self.update_info and self.update_info.get("available"):
                from . import update as _update
                if not _update.apply(self.update_info):
                    self._notify("Couldn't open the download page")
                return

            self.update_item.title = "Checking for updates…"
            threading.Thread(
                target=self._check_update,
                kwargs={"force": True, "open_when_available": True},
                daemon=True,
            ).start()

        def _notify(self, msg):
            self.status_item.title = msg
            try:
                rumps.notification("Yap", "", msg)
            except Exception:
                pass

        def _quit(self, _sender):
            if self.tap is not None:
                try:
                    self.tap.stop()
                except Exception:
                    pass
            import rumps as _r
            _r.quit_application()

    YapBar().run()
    return 0
