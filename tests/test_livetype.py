"""Live typing into the box: which words get typed while you speak, and how
the final text is reconciled on release. Keystrokes are recorded, not sent."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from yap.livetype import LiveTyper, common_prefix_len, stable_prefix


class Box:
    """A fake text box that applies the typer's keystrokes."""

    def __init__(self, before=""):
        self.text = before
        self.keys = 0

    def type(self, s):
        self.text += s
        self.keys += len(s)

    def backspace(self, n):
        self.text = self.text[:-n] if n else self.text
        self.keys += n


def test_stable_prefix_needs_two_agreeing_previews_and_holds_back_newest():
    assert stable_prefix([], ["So", "I"]) == []
    assert stable_prefix(["So", "I"], ["So", "I", "was"]) == ["So", "I"]
    assert stable_prefix(["So", "I", "was"], ["So", "I", "was"]) == ["So", "I"]
    assert stable_prefix(["So", "I", "was."], ["So", "I", "was", "going"]) == ["So", "I"]
    assert common_prefix_len("abc", "abd") == 2


def test_words_appear_while_speaking_and_final_fixes_only_the_tail():
    box = Box("Hi Jay, ")                # text already in the field is never touched
    t = LiveTyper(box)
    for p in ["So", "So I", "So I was going", "So I was going to the",
              "So I was going to the shop.", "So I was going to the shops and"]:
        t.update(p)
    assert box.text == "Hi Jay, So I was going to the "     # settled words only
    assert t.finish("So I was going to the shops and back. ") == "done"
    assert box.text == "Hi Jay, So I was going to the shops and back. "
    assert t.fixed == 0                                     # nothing to backspace


def test_revised_word_is_corrected_with_a_few_backspaces():
    box = Box()
    t = LiveTyper(box)
    for p in ["Ask the", "Ask the guitar", "Ask the guitar player", "Ask the guitar player"]:
        t.update(p)
    assert box.text == "Ask the guitar "
    t.finish("Ask the GitHub player. ")
    assert box.text == "Ask the GitHub player. "
    assert t.fixed == len("guitar ")                         # only the changed word


def test_model_revising_typed_words_waits_for_final():
    box = Box()
    t = LiveTyper(box)
    for p in ["Their going", "Their going home", "There going home now", "There going home now"]:
        t.update(p)
    assert box.text == "Their going "                        # never rewritten mid-take
    t.finish("They're going home now. ")
    assert box.text == "They're going home now. "


def test_switching_apps_stops_typing_and_never_backspaces():
    box = Box()
    front = {"same": True}
    t = LiveTyper(box, same_target=lambda: front["same"])
    for p in ["One two", "One two three", "One two three four"]:
        t.update(p)
    assert box.text == "One two three "
    front["same"] = False                                    # you clicked another app
    t.update("One two three four five")
    t.update("One two three four five six")
    assert box.text == "One two three "
    assert t.finish("One two three four five six. ") == "moved"
    assert box.text == "One two three "                      # nothing deleted


def test_nothing_typed_means_paste_as_usual():
    t = LiveTyper(Box())
    t.update("Hello")
    assert t.finish("Hello. ") == "inject"


def test_windowed_preview_never_types():
    box = Box()
    t = LiveTyper(box)
    t.update("… later words here")
    t.update("… later words here now")
    assert box.text == ""


def test_live_typing_is_opt_in_and_per_app():
    from yap.app import App

    app = App.__new__(App)
    app.cfg = {}
    assert not app.live_typing_for("Claude")
    app.cfg = {"live_type": {"enabled": True, "skip_apps": ["Slack"]}}
    assert app.live_typing_for("Claude")
    assert not app.live_typing_for("slack")
    app._typer = None
    assert app.bubble_wanted()


def test_own_keystrokes_never_reach_the_hotkey():
    from yap import livetype, mac_tap

    assert mac_tap._OWN_EVENT_TAG == livetype.EVENT_TAG
