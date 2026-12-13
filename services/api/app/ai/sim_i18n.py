"""Simulaattorin kielituki (vaihe 5, docs/PHASE5.md).

Simulaattori on sääntöpohjainen eikä käytä kielimallia. Muille kielille kuin suomi:
- kiinteät vastaukset (ohje, rakennesuunnittelu, tilaus, tarjouksen tila, hinnoittelu) ovat lokalisoituja
  (en täysi; sv/de perusvastaukset; luonnoskäännökset `draft_translation`, ammattikäännös tarvitaan),
- tärkeimmät komennot tunnistetaan käyttäjän kielellä (`normalize_command` muuntaa ne suomenkieliseksi
  kanoniseksi komennoksi, jonka sääntöpohjainen tulkki jo tuntee),
- yksityiskohtaiset työkalu- ja virheviestit tulevat moottorilta suomeksi; vastaukseen lisätään siitä huomautus.
Täysi monikielisyys vaatii Claude-tilan (kielimalli vastaa käyttäjän kielellä, ks. prompts.language_block).
"""
from __future__ import annotations

import re
from typing import Callable

PREFIX = {
    "fi": "(Simulaattoritila – kielimalli ei ole käytössä, komennot tulkitaan säännöillä.)",
    "en": "(Simulator mode – the language model is not in use; commands are interpreted by rules.)",
    "sv": "(Simulatorläge – språkmodellen används inte; kommandon tolkas med regler.)",
    "de": "(Simulatormodus – das Sprachmodell wird nicht verwendet; Befehle werden regelbasiert interpretiert.)",
}
DETAIL_NOTE = {
    "en": "Note: the simulator shows tool results and detailed messages in Finnish; full multi-language replies need the Claude mode.",
    "sv": "Obs: simulatorn visar verktygsresultat och detaljerade meddelanden på finska; fullständiga flerspråkiga svar kräver Claude-läge.",
    "de": "Hinweis: Der Simulator zeigt Werkzeugergebnisse und detaillierte Meldungen auf Finnisch an; vollständige mehrsprachige Antworten erfordern den Claude-Modus.",
}
HELP = {
    "en": ("I did not recognise the command. In simulator mode I understand for example:\n"
           "- design a 6 x 8 m cabin\n- design a 60 m² cabin with two bedrooms, a sauna and a 25 m² terrace\n"
           "- add a window 1200 x 1200 to the east wall / add a door to the west wall\n"
           "- set roof pitch to 25 degrees\n- calculate materials / optimise cutting / how much does it cost / make a quote / "
           "areas / validate\n(Finnish commands also work.)"),
    "sv": ("Jag kände inte igen kommandot. I simulatorläge förstår jag till exempel:\n- designa en stuga 6 x 8 m\n"
           "- beräkna material / hur mycket kostar det / gör en offert\n(Finska kommandon fungerar också.)"),
    "de": ("Ich habe den Befehl nicht erkannt. Im Simulatormodus verstehe ich zum Beispiel:\n- entwirf ein Blockhaus 6 x 8 m\n"
           "- Material berechnen / was kostet das / Angebot erstellen\n(Finnische Befehle funktionieren ebenfalls.)"),
}
STRUCTURAL = {
    "en": ("AI does not replace a qualified structural designer. Load-bearing capacity, snow and wind loads, bracing, fire and energy "
           "requirements (Eurocodes) require a separate structural calculation and approval by a structural engineer. The design "
           "is a draft until reviewed and approved. I make no claim that it complies with any country's building regulations."),
    "sv": ("AI ersätter inte en behörig konstruktör. Bärförmåga, snö- och vindlaster, stabilisering samt brand- och energikrav "
           "(Eurokoder) kräver separat beräkning och godkännande av en konstruktör. Designen är ett utkast tills den granskats. "
           "Jag påstår inte att den uppfyller något lands byggregler."),
    "de": ("KI ersetzt keinen qualifizierten Tragwerksplaner. Tragfähigkeit, Schnee- und Windlasten, Aussteifung sowie Brand- und "
           "Energieanforderungen (Eurocodes) erfordern eine separate Berechnung und Freigabe durch einen Tragwerksplaner. Der Entwurf "
           "bleibt ein Entwurf, bis er geprüft und freigegeben ist. Ich behaupte nicht, dass er die Bauvorschriften eines Landes erfüllt."),
}
ORDER = {
    "en": ("I do not send orders or release the design to production. An order draft is created and approved separately in the user "
           "interface, and release to production requires an approved review."),
    "sv": ("Jag skickar inga beställningar och frisläpper inte designen till produktion. Ett beställningsutkast skapas och godkänns separat "
           "i användargränssnittet, och frisläppning kräver en godkänd granskning."),
    "de": ("Ich sende keine Bestellungen und gebe den Entwurf nicht zur Produktion frei. Ein Bestellentwurf wird separat in der "
           "Benutzeroberfläche erstellt und genehmigt; die Produktionsfreigabe erfordert eine genehmigte Prüfung."),
}
QUOTE_STATE = {
    "en": ("A quotation progresses in the user interface, not in chat: draft → reviewed (internal review by the owner) → sent (a status "
           "mark only; nothing is sent automatically) → accepted or rejected. I cannot review, send, accept or reject a quotation for "
           "you. I can create a new draft: say \"make a quote\"."),
    "sv": ("En offert hanteras i användargränssnittet, inte i chatten: utkast → granskad → skickad (endast statusmarkering) → godkänd eller "
           "avvisad. Jag kan inte granska, skicka, godkänna eller avvisa en offert åt dig. Jag kan skapa ett nytt utkast: säg \"gör en offert\"."),
    "de": ("Ein Angebot wird in der Benutzeroberfläche bearbeitet, nicht im Chat: Entwurf → geprüft → gesendet (nur Statusmarkierung) → "
           "angenommen oder abgelehnt. Ich kann ein Angebot nicht für Sie prüfen, senden, annehmen oder ablehnen. Ich kann einen neuen "
           "Entwurf erstellen: sagen Sie \"Angebot erstellen\"."),
}
PRICING_CUSTOMER = {
    "en": ("Margin and VAT are set by the seller; they cannot be changed in the customer's chat. I can create a quotation draft with the "
           "price list defaults: say \"make a quote\"."),
    "sv": ("Marginal och moms bestäms av säljaren; de kan inte ändras i kundens chatt. Jag kan skapa ett offertutkast med prislistans "
           "standardvärden: säg \"gör en offert\"."),
    "de": ("Marge und MwSt. legt der Verkäufer fest; sie können im Kunden-Chat nicht geändert werden. Ich kann einen Angebotsentwurf mit den "
           "Preislisten-Standardwerten erstellen: sagen Sie \"Angebot erstellen\"."),
}

_DIR_FI = {"north": "pohjois", "east": "itä", "south": "etelä", "west": "länsi"}
_DIR_DE = {"norden": "pohjois", "osten": "itä", "süden": "etelä", "westen": "länsi"}
_DIR_SV = {"norra": "pohjois", "östra": "itä", "södra": "etelä", "västra": "länsi"}


def _open_fn(kind: str, dirs: dict[str, str]) -> Callable:
    def f(m: re.Match) -> str:
        return f"lisää {kind} {m.group('dim')} {dirs[m.group('dir')]}seinään"
    return f


# (regex, korvaus) -> kanoniset suomenkieliset komennot; sovelletaan pienaakkosiin muunnettuun tekstiin
_EN: list[tuple[str, object]] = [
    (r"\b(?:load[- ]?bearing|snow loads?|wind loads?|structural(?:ly)?|eurocodes?|is it safe)\b", "kantavuus"),
    (r"\b(?:send|place|submit) (?:the |an? |my )?orders?\b|\brelease (?:it |the design )?to production\b", "lähetä tilaus"),
    (r"\b(?:send|approve|reject|review|accept) (?:the |a |my )?quot\w*", "lähetä tarjous"),
    (r"\b(?:make|create|generate|draft|prepare) (?:me )?(?:a |the )?(?:quote|quotation)\b|\bquote\b", "tee tarjous"),
    (r"\b(?:calculate|compute|show)(?: the)? (?:materials?|material list)\b|\bmaterial list\b", "laske materiaalit"),
    (r"\b(?:optimi[sz]e)(?: the)? cutting\b|\bcutting plan\b", "optimoi katkaisu"),
    (r"\bhow much (?:does it|will it|would it) cost\b|\bwhat does it cost\b|\btotal cost\b|\bprice\b", "paljonko maksaa"),
    (r"\b(?:validate|check)(?: the)? (?:design|plan)\b", "tarkista suunnitelma"),
    (r"\b(?:areas?|floor area|summary)\b", "pinta-alat"),
    (r"\b(?:set|change|make)(?: the)? roof pitch (?:to|at) (?P<n>-?\d+(?:[.,]\d+)?) ?(?:degrees|deg|°)?",
     lambda m: f"muuta katon kaltevuudeksi {m.group('n')} astetta"),
    (r"\badd (?:an? )?window (?P<dim>\d+ ?x ?\d+)(?: ?mm)? (?:to|on|in) (?:the )?(?P<dir>north|east|south|west)(?: wall)?",
     _open_fn("ikkuna", _DIR_FI)),
    (r"\badd (?:an? )?door (?:to|on|in) (?:the )?(?P<dir>north|east|south|west)(?: wall)?",
     lambda m: f"lisää ovi {_DIR_FI[m.group('dir')]}seinään"),
    (r"\b(?:design|build|plan|create|make)\b", "suunnittele"),
    (r"\b(?:cabin|cottage|house|home|building)\b", "mökki"),
    (r"\btwo bedrooms?\b", "kaksi makuuhuonetta"), (r"\bthree bedrooms?\b", "kolme makuuhuonetta"),
    (r"\bone bedroom\b|\ba bedroom\b", "yksi makuuhuone"), (r"\bterrace\b", "terassi"),
    (r"\bsq ?m\b|\bsquare met(?:er|re)s?\b", "m²"), (r"\bwith\b", ","), (r"\band\b", "ja"),
    (r"\b(?:a|an|the) ", ""),
]
_SV: list[tuple[str, object]] = [
    (r"\b(?:bärförmåga|snölast|vindlast|konstruktion|eurokod\w*)\b", "kantavuus"),
    (r"\b(?:skicka|lägg) (?:en |min )?beställning\w*\b|\bfrisläpp\w* till produktion\b", "lähetä tilaus"),
    (r"\b(?:skicka|godkänn|avvisa|granska) (?:en |min |offerten )?offert\w*", "lähetä tarjous"),
    (r"\b(?:gör|skapa|ta fram) (?:en )?offert\b|\boffert\b", "tee tarjous"),
    (r"\bberäkna material\w*\b", "laske materiaalit"), (r"\boptimera (?:kapning|kapp)\w*\b", "optimoi katkaisu"),
    (r"\bhur mycket kostar\b|\bkostnad\b|\bpris\b", "paljonko maksaa"), (r"\b(?:designa|bygg|planera|skapa)\b", "suunnittele"),
    (r"\b(?:stuga|hus|byggnad)\b", "mökki"), (r"\bytor?\b|\barea\w*\b", "pinta-alat"),
]
_DE: list[tuple[str, object]] = [
    (r"\b(?:tragfähigkeit|schneelast|windlast|statik|eurocode\w*|tragwerk\w*)\b", "kantavuus"),
    (r"\b(?:bestellung\w* (?:senden|abschicken|aufgeben)|zur produktion freigeben)\b", "lähetä tilaus"),
    (r"\bangebot\w* (?:senden|genehmigen|ablehnen|prüfen|annehmen)\b|\b(?:sende|genehmige|lehne) (?:das )?angebot\b",
     "lähetä tarjous"),
    (r"\bangebot (?:erstellen|machen)\b|\bangebot\b", "tee tarjous"),
    (r"\bmaterial\w* berechnen\b|\bberechne (?:das )?material\w*\b", "laske materiaalit"),
    (r"\bzuschnitt\w* optimieren\b|\boptimiere (?:den )?zuschnitt\b", "optimoi katkaisu"),
    (r"\bwas kostet\b|\bkosten\b|\bpreis\b", "paljonko maksaa"), (r"\b(?:entwirf|entwerfe|plane|bau\w*)\b", "suunnittele"),
    (r"\b(?:blockhaus|hütte|haus|gebäude)\b", "mökki"), (r"\bflächen?\b", "pinta-alat"),
]
_RULES = {"en": _EN, "sv": _SV, "de": _DE}


def normalize_command(text: str, lang: str) -> str:
    """Muuntaa tuetun kielen komennon suomenkieliseksi kanoniseksi komennoksi (fi: ennallaan)."""
    rules = _RULES.get(lang)
    if not rules or not text:
        return text
    t = text.lower()
    for pat, repl in rules:
        t = re.sub(pat, repl, t)  # type: ignore[arg-type]
    return re.sub(r"\s+", " ", t).strip()


def localized_replies(lang: str, fi: dict[str, str]) -> dict[str, str]:
    """{suomenkielinen vakioteksti: lokalisoitu}. Puuttuva kieli → en."""
    pick = lambda d: d.get(lang) or d.get("en")  # noqa: E731
    return {fi["HELP"]: pick(HELP), fi["ORDER"]: pick(ORDER), fi["QUOTE_STATE"]: pick(QUOTE_STATE),
            fi["STRUCTURAL"]: pick(STRUCTURAL), fi["PRICING_CUSTOMER"]: pick(PRICING_CUSTOMER)}
