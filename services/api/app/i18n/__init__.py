"""Kielituki (vaihe 5, docs/PHASE5.md): kielivalinta, virheviestien katalogi ja PDF-sanasto.

Tuetut kielet: fi (lähdekieli, oletus), sv, en, de. Käännökset (en/sv/de) ovat luonnoskäännöksiä (`draft_translation`);
ammattikäännös tarvitaan ennen tuotantokäyttöä. Puuttuva käännös → en → fi (→ palvelimen alkuperäinen viesti).
Ei konekäännöspalvelua ajossa: sanastot ovat JSON-tiedostoja (`errors.json`, `pdf_glossary.json`).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Optional

LANGS = ("fi", "sv", "en", "de")
DEFAULT_LANG = "fi"
_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=None)
def _catalog(name: str) -> dict[str, Any]:
    return json.loads((_DIR / f"{name}.json").read_text(encoding="utf-8"))


def translation_status() -> dict[str, str]:
    """{kieli: source | draft_translation} (sama kaikille katalogeille)."""
    return dict(_catalog("errors")["_meta"]["translation_status"])


def normalize_lang(v: Optional[str]) -> Optional[str]:
    """'fi', 'EN', 'sv-SE' → tuettu kielikoodi; muuten None."""
    if not v or not isinstance(v, str):
        return None
    p = v.strip().lower().replace("_", "-").split("-")[0]
    return p if p in LANGS else None


_AL_ITEM = re.compile(r"^\s*([A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*|\*)\s*(?:;\s*q\s*=\s*([0-9.]+))?\s*$")


def parse_accept_language(header: Optional[str]) -> list[str]:
    """Accept-Language → tuetut kielet q-arvon mukaisessa järjestyksessä (q=0 hylätään; tuntemattomat ohitetaan).
    Robusti: roskahaara ohitetaan, otsake katkaistaan 500 merkkiin, enintään 20 kohdetta."""
    if not header:
        return []
    items: list[tuple[float, int, str]] = []
    for i, part in enumerate(header[:500].split(",")[:20]):
        m = _AL_ITEM.match(part)
        if not m or m.group(1) == "*":
            continue
        try:
            q = float(m.group(2)) if m.group(2) is not None else 1.0
        except ValueError:
            continue
        lang = normalize_lang(m.group(1))
        if lang and 0 < q <= 1:
            items.append((-q, i, lang))
    out: list[str] = []
    for _, _, lang in sorted(items):
        if lang not in out:
            out.append(lang)
    return out


def resolve_language(*, explicit: Optional[str] = None, user_lang: Optional[str] = None,
                     accept_language: Optional[str] = None, org_lang: Optional[str] = None) -> str:
    """Kielen valinta: ?lang= (tuettu) > käyttäjän asetus > Accept-Language > organisaation kieli > fi.
    Käyttäjän oma asetus voittaa selaimen otsakkeen, koska selain lähettää otsakkeen aina."""
    for cand in (normalize_lang(explicit), normalize_lang(user_lang)):
        if cand:
            return cand
    al = parse_accept_language(accept_language)
    if al:
        return al[0]
    return normalize_lang(org_lang) or DEFAULT_LANG


def _chain(lang: str) -> list[str]:
    out = [lang] if lang in LANGS else []
    for x in ("en", "fi"):
        if x not in out:
            out.append(x)
    return out


def error_message(code: str, lang: str) -> Optional[tuple[str, str]]:
    """(teksti, kieli jolla teksti löytyi) virhekoodille: pyydetty → en → fi; None, jos koodia ei ole katalogissa."""
    cat = _catalog("errors")
    for l in _chain(lang):
        t = cat.get(l, {}).get(code)
        if t:
            return t, l
    return None


def localize_detail(detail: dict[str, Any], lang: str) -> dict[str, Any]:
    """Palauttaa virhesisällön (`detail`) valitulla kielellä. fi: alkuperäinen (tarkka) viesti säilyy ennallaan.
    Muu kieli: katalogin yleisviesti pyydetylle kielelle; jos kieltä ei ole → en; jos koodia ei ole lainkaan →
    alkuperäinen viesti. Lisää `lang` (viestin todellinen kieli), kun viesti on lokalisoitu tai fallbackina fi."""
    code = detail.get("code")
    if lang == DEFAULT_LANG or not isinstance(code, str):
        return detail
    found = error_message(code, lang)
    if found is None:
        return {**detail, "lang": DEFAULT_LANG}          # alkuperäinen viesti on suomea
    text, used = found
    if used == DEFAULT_LANG:
        return {**detail, "lang": DEFAULT_LANG}          # fallback: tarkka alkuperäinen suomenkielinen viesti
    return {**detail, "message": text, "lang": used}


def pdf_text(lang: str) -> Callable[..., Any]:
    """PDF-sanastohaku: L(avain, **kentät). Fallback pyydetty → en → fi. Tuntematon avain → avain itse (näkyy testissä)."""
    cat = _catalog("pdf_glossary")
    chain = _chain(lang)

    def L(key: str, **kw: Any) -> str:  # noqa: N802
        for l in chain:
            t = cat.get(l, {}).get(key)
            if t is not None:
                return t.format(**kw) if (kw and isinstance(t, str)) else t
        return key

    return L
