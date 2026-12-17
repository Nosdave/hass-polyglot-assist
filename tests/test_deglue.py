"""Glued "schalt(e)" from speech-to-text is split off as a retry."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "custom_components" / "polyglot_assist"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_pg_{name}", PKG / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


corpus = _load("corpus")
matcher_mod = _load("matcher")

DATA = {
    "lists": {"raum": {"values": [{"in": "terrasse", "out": "light.terrasse"},
                                  {"in": "wohnzimmer", "out": "light.wohnzimmer"}]},
              "schalt": {"values": [{"in": "ein", "out": "on"}, {"in": "an", "out": "on"},
                                    {"in": "aus", "out": "off"}]}},
    "intents": {"LichtRaum": {"sentences": {"de": ["(schalt|schalte) [das] [licht] [im|in der] {raum} {schalt}"]}}},
}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Schaltterrasse ein", "Schalt terrasse ein"),
        ("Schaltewohnzimmer aus", "Schalte wohnzimmer aus"),
        ("schaltdas Licht im Wohnzimmer an", "schalt das Licht im Wohnzimmer an"),
    ],
)
def test_deglue_splits(text, expected):
    assert matcher_mod.deglue(text) == expected


@pytest.mark.parametrize(
    "text",
    ["Schalter", "Schaltet die Terrasse ein", "Schalten", "Schaltung", "Schaltjahr",
     "Schalt Terrasse ein", "Licht aus", "", "schaltab"],
)
def test_deglue_leaves_real_words(text):
    assert matcher_mod.deglue(text) is None


def test_match_retries_glued_text():
    m = matcher_mod.MultilangMatcher(corpus.build_intents(DATA))
    lists = m.static_slot_lists()
    r = m.match("Schaltterrasse ein", "de", lists)
    assert r is not None and r.intent_name == "LichtRaum"
    assert r.slots["raum"]["value"] == "light.terrasse"
    assert r.slots["schalt"]["value"] == "on"
    assert m.match_all("Schaltewohnzimmer aus", "de", lists) == {"LichtRaum"}


def test_match_prefers_text_as_heard():
    m = matcher_mod.MultilangMatcher(corpus.build_intents(DATA))
    lists = m.static_slot_lists()
    r = m.match("Schalt Terrasse aus", "de", lists)
    assert r is not None and r.slots["schalt"]["value"] == "off"
    assert m.match("Schalterterrasse", "de", lists) is None
