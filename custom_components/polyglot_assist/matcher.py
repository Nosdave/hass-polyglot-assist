"""Per-language Hassil sentence matcher.

Builds one ``hassil.Intents`` object per language and tries them in priority
order on each input. The first match wins. The matched language is propagated
back so the response can be rendered in that language and slot ``lang`` can be
injected into the intent dispatch.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# hassil API is sync; we always call match() inside hass.async_add_executor_job
# pylint: disable=import-error
from hassil.intents import Intents, SlotList
from hassil.recognize import recognize_all


# Speech-to-text often glues the German verb "schalt(e)" onto the next word
# ("Schaltterrasse ein", "Schaltewohnzimmer aus"). Only used as a retry when the
# text as heard does not match; real words (Schalter, schaltet, Schaltung,
# Schaltjahr ...) are left alone.
_GLUED_SCHALT = re.compile(
    r"^(\s*)(schalte|schalt)"
    r"(?!(?:er|ers|ern|et|en|est|st|ung|ungen|jahr|plan|kreis|kasten|uhr|zentrale)\b)"
    r"(?=[a-zäöüß]{3,})",
    re.IGNORECASE,
)


# Phone assistants (and sometimes a satellite) pass the wake phrase on as part
# of the text ("Okay Nabu, Küche hundert Prozent"). Only used as a retry.
_WAKE_PREFIX = re.compile(
    r"^\s*(?:o\.?\s?k\.?(?:ay)?|okay|hey|hi)[\s,]+(?:nabu|jarvis)\b[\s,.!?:;-]*",
    re.IGNORECASE,
)


def strip_wake(text: str) -> str | None:
    """Return ``text`` without a leading wake phrase, or ``None``."""
    if not text:
        return None
    fixed = _WAKE_PREFIX.sub("", text, count=1)
    return fixed if fixed != text and fixed.strip() else None


def retry_variants(text: str) -> list[str]:
    """Corrected variants of ``text`` to try when it does not match as heard."""
    out: list[str] = []
    base = strip_wake(text)
    for cand in (base, deglue(text), deglue(base) if base else None):
        if cand and cand != text and cand not in out:
            out.append(cand)
    return out


def deglue(text: str) -> str | None:
    """Return ``text`` with a glued leading "schalt(e)" split off, or ``None``."""
    if not text:
        return None
    fixed = _GLUED_SCHALT.sub(r"\1\2 ", text, count=1)
    return fixed if fixed != text else None


@dataclass(slots=True)
class MatchResult:
    """Outcome of a successful Hassil match."""

    lang: str
    intent_name: str
    slots: dict[str, dict[str, Any]] = field(default_factory=dict)
    matched_sentence: str = ""


class MultilangMatcher:
    """Holds N Hassil ``Intents`` objects, one per language."""

    def __init__(self, intents_by_lang: dict[str, Intents]) -> None:
        self._by_lang: dict[str, Intents] = intents_by_lang
        # Parsed intents file (set by the loader; used for runtime lists)
        self.config: dict[str, Any] = {}

    def match_all(
        self,
        text: str,
        hint_lang: str | None,
        slot_lists: dict[str, SlotList] | None = None,
    ) -> set[str]:
        """Every intent any language recognises for ``text`` (for checks)."""
        found: set[str] = set()
        variants = [text, *retry_variants(text)]
        for variant in variants:
            for lang in self._order(hint_lang):
                intents = self._by_lang.get(lang)
                if intents is None:
                    continue
                try:
                    for result in recognize_all(variant, intents, slot_lists=slot_lists):
                        found.add(result.intent.name)
                except Exception:  # noqa: BLE001
                    continue
            if found:
                break
        return found

    def static_slot_lists(self) -> dict[str, SlotList]:
        """Lists defined in the intents file (identical for every language)."""
        for intents in self._by_lang.values():
            return dict(intents.slot_lists)
        return {}

    @property
    def languages(self) -> list[str]:
        return list(self._by_lang.keys())

    def _order(self, hint: str | None) -> list[str]:
        """Return the iteration order of languages, hint first if present."""
        if hint and hint in self._by_lang:
            rest = [lng for lng in self._by_lang if lng != hint]
            return [hint, *rest]
        return list(self._by_lang.keys())

    def match(
        self,
        text: str,
        hint_lang: str | None,
        slot_lists: dict[str, SlotList] | None = None,
    ) -> MatchResult | None:
        """Match ``text`` against all loaded languages, hint-language first.

        Returns the first ``MatchResult`` or ``None`` on miss.
        """
        if not text or not text.strip():
            return None

        result = self._match_once(text, hint_lang, slot_lists)
        if result is None:
            for fixed in retry_variants(text):
                result = self._match_once(fixed, hint_lang, slot_lists)
                if result is not None:
                    break
        return result

    def _match_once(
        self,
        text: str,
        hint_lang: str | None,
        slot_lists: dict[str, SlotList] | None,
    ) -> MatchResult | None:
        """One pass over all languages, hint-language first."""
        for lang in self._order(hint_lang):
            intents = self._by_lang.get(lang)
            if intents is None:
                continue

            try:
                for result in recognize_all(text, intents, slot_lists=slot_lists):
                    # Tag with the source language; convert slot entities into a
                    # simple {name: {"value": v, "text": t}} dict for downstream.
                    slots: dict[str, dict[str, Any]] = {}
                    for ent_name, ent in (result.entities or {}).items():
                        slots[ent_name] = {
                            "value": ent.value,
                            "text": ent.text,
                        }
                    matched_sentence = ""
                    if result.intent_sentence is not None:
                        matched_sentence = result.intent_sentence.text
                    return MatchResult(
                        lang=lang,
                        intent_name=result.intent.name,
                        slots=slots,
                        matched_sentence=matched_sentence,
                    )
            except Exception:  # noqa: BLE001 — Hassil edge cases shouldn't crash the agent
                continue

        return None
