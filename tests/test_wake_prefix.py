"""A wake phrase passed on as text ("Okay Nabu, ...") is dropped as a retry."""
from __future__ import annotations

import pytest

from test_deglue import DATA, corpus, matcher_mod


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Okay Nabu, Schalt Terrasse ein", "Schalt Terrasse ein"),
        ("Okay, Nabu, schalt Terrasse aus.", "schalt Terrasse aus."),
        ("ok nabu schalte wohnzimmer an", "schalte wohnzimmer an"),
        ("Hey Jarvis: Schalt Terrasse ein", "Schalt Terrasse ein"),
    ],
)
def test_strip_wake(text, expected):
    assert matcher_mod.strip_wake(text) == expected


@pytest.mark.parametrize(
    "text",
    ["Okay Nabu", "Okay, Nabu?", "Schalt Terrasse ein", "Okay, Google, Licht an",
     "Nabu schalt Terrasse ein", "Hey, schalt Terrasse ein", ""],
)
def test_strip_wake_leaves_other_text(text):
    assert matcher_mod.strip_wake(text) is None


def test_match_wake_prefix_and_glued_verb():
    m = matcher_mod.MultilangMatcher(corpus.build_intents(DATA))
    lists = m.static_slot_lists()
    r = m.match("Okay Nabu, Schaltwohnzimmer aus.", "de", lists)
    assert r is not None and r.intent_name == "LichtRaum"
    assert r.slots["raum"]["value"] == "light.wohnzimmer"
    assert r.slots["schalt"]["value"] == "off"
    assert m.match_all("Okay, Nabu, schalt Terrasse ein", "de", lists) == {"LichtRaum"}
    assert m.match("Okay, Google, schalt Terrasse ein", "de", lists) is None
