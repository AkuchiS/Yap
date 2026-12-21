"""'Edit saved words…': the file round-trips, and edits apply without a restart."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from yap import wordsfile


def test_render_then_parse_round_trips():
    text = wordsfile.render(["Jaz", "AkuchiS"], {"post grey sequel": "PostgreSQL"},
                            ["GitHub", "FreeLLMAPI"])
    assert wordsfile.parse(text) == (["Jaz", "AkuchiS"],
                                     {"post grey sequel": "PostgreSQL"},
                                     ["GitHub", "FreeLLMAPI"])


def test_hand_edits_are_forgiving():
    text = """# notes are ignored
[Words: always spell these like this]
Jaz
  Wall-E
[Fixes: what Yap hears -> what to type]
cube an eddies → Kubernetes
akuchi s=>AkuchiS
this line has no arrow
[Learned automatically: delete a line to make Yap forget it]
"""
    vocab, fixes, learned = wordsfile.parse(text)
    assert vocab == ["Jaz", "Wall-E"]
    assert fixes == {"cube an eddies": "Kubernetes", "akuchi s": "AkuchiS"}
    assert learned == []


def test_saving_the_file_updates_yap_and_forgets_removed_words(monkeypatch):
    monkeypatch.setenv("YAP_CONFIG_DIR", tempfile.mkdtemp())
    from yap import config
    from yap.app import App
    from yap.learn import VocabLearner

    cfg = config.load()
    cfg["vocabulary"] = ["Jaz"]
    cfg["replacements"] = {"if": "Pi now goes through FreeLLMAPI on"}
    config.save(cfg)
    learner = VocabLearner(cfg)
    for _ in range(4):
        learner.observe("We tried FreeLLMAPI and GitHub today.")
    assert set(learner.words()) >= {"FreeLLMAPI", "GitHub"}

    app = App.__new__(App)
    app.cfg, app.learner, app.notify_cb, app.verbosity = cfg, learner, None, 0
    app.engine = type("E", (), {"prompt": None})()
    app.saved_words_path().write_text(wordsfile.render(
        ["Jaz", "Veterman"], {}, ["GitHub"]), encoding="utf-8")   # deleted 'if' fix + FreeLLMAPI

    msg = app.apply_saved_words()
    saved = config.load()
    assert saved["vocabulary"] == ["Jaz", "Veterman"]
    assert saved["replacements"] == {}
    assert "FreeLLMAPI" in saved["learning"]["never_learn"]
    assert "FreeLLMAPI" not in learner.words() and "GitHub" in learner.words()
    for _ in range(6):                                  # stays forgotten
        learner.observe("FreeLLMAPI again and again.")
    assert "FreeLLMAPI" not in learner.words()
    assert "forgot 1" in msg
