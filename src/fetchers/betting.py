"""Recognises betting talk in news. SPEC.md, "News source", explains the filter."""

import html
import re
import unicodedata

# Wording that ties an item to betting odds or prediction markets. It errs towards dropping:
# a lost headline costs little, a leaked price ruins the crowd-versus-jury comparison.
# Matched against bare words, so hyphens and link slugs need no special handling.
BETTING = re.compile(
    r"""
    \b(?:
        \w*(?:polymarket|kalshi)\w* | metaculus | predictit | manifold\ markets
      | betfair | betclic | winamax | unibet | bwin | bet365 | zebet | netbet | betway
      | parions\ ?sport | oddschecker | smarkets | ladbrokes | paddy\ power | william\ hill
      | draftkings | fanduel
      | bookmak(?:er|eur|ing)s? | bookies?
      | pari(?:e|es|ent|er|ez|ait|aient|ant|é|és|ée|ées|eurs?|euses?)
      | paris\ (?:en\ ligne | politiques? | sportifs?)
      | (?:sites?|plateformes?|march[ée]s?)\ de\ paris
      | march[ée]s?\ pr[ée](?:dictif|visionnel)s?
      | (?:sites?|plateformes?|march[ée]s?)\ de\ pr[ée](?:diction|vision)s?
      | mis(?:e|es|ent|er|ant|é|és|ée|ées)\ (?!en\b|à\b|au\b|aux\b)
        (?:\w+\ ){0,4}(?:argent|euros?|dollars?|millions?)
      | mis(?:é|és|ée|ées)\ \d+
      | mis(?:e|es|ent|er|ant|é|és)\ sur\ (?:\w+\ ){1,4}à\ \d+
      | (?:prediction|predictive|forecasting)\ (?:markets?|sites?|platforms?)
      | event\ contracts? | implied\ probabilit(?:y|ies) | probabilités?\ implicites?
      | odds | oddsmakers? | sportsbooks? | bets? | betting | bettors? | wager\w* | punters?
      | gambl\w+
      | \d+\ (?:contre|to)\ (?:1|un|one)
      # German
      | \w*wett(?:en?|et|eten?|anbieter\w*|b[öo]rsen?|b[üu]ros?|m[äa]rkte?n?|quoten?)
      | \w*wett(?:plattform|eins[aä]tz)\w* | buchmacher\w* | gewinnquoten?
      | (?:prognose|vorhersage)\ ?(?:m[äa]rkt|b[öo]rse|plattform)\w*
      # Spanish
      | apuestas | apuestan?\ \d+ | apostador\w*
      | (?:mercado|plataforma)s?\ (?:de\ (?:predicci[óo]n|pron[óo]stico)(?:e?s)?|predictiv[oa]s?)
    )\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Needs the accents, capitals and punctuation that a link slug loses: "cote" is not "côte",
# "paris" (bets) is not "Paris", and odds are decimals.
BETTING_IN_PROSE = re.compile(
    r"""
    \bcotes?\b(?!\ (?:de\ (?:popularité|confiance|sympathie)|d['’](?:avenir|amour|opinions?)))
    | \bcotée?s?\ (?:à\ \d | \d+[.,]\d)
    | \bà\ \d+/\d+\b
    | \b\d+/\d+\ (?:favou?rite|shot|outsider)
    | \b(?:quoten?\ (?:von\ )? | cuotas?\ (?:de\ |a\ )?) \d+[.,]\d+\b
      (?!\ ?(?:%|prozent|por\ ciento))
    | \b(?-i:paris)\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Looked for with everything but the letters removed, so no spacing or decoration can hide it.
MARKET_NAME = re.compile(r"polymarket|kalshi", re.IGNORECASE)

# Lowercase Cyrillic and Greek letters that imitate Latin ones. Capitals become lowercase first.
LOOKALIKES = str.maketrans(
    # Cyrillic a, ve, ie, ka, em, en, o, er, es, te, u, ha, dze, byelorussian i, je
    "авекмнорстухѕіј"
    # Greek alpha, beta, gamma, epsilon, iota, kappa, mu, nu, omicron, rho, tau, upsilon, chi
    "αβγεικμνορτυχ",
    "abekmhopctyxsijabyeikmvoptux",
)
# Unicode names the letter inside a decorated one: "NEGATIVE SQUARED LATIN CAPITAL LETTER P",
# "LATIN LETTER SMALL CAPITAL P".
LETTER_NAME = re.compile(r"LATIN .*LETTER (?:SMALL CAPITAL )?([A-Z])\b")


def mentions_betting(visible_text: str, markup: str) -> bool:
    """Say whether an item quotes or names a betting or prediction market.

    `visible_text` is what jurors would read. `markup` is everything the feed gave for the item,
    because a tag's address or description can name the market that a visible price comes from.
    """
    for _ in range(3):  # some feeds escape their markup more than once
        markup = html.unescape(markup)
    prose = "".join(map(_plain_letter, visible_text))
    everything = f"{prose} {''.join(map(_plain_letter, markup))}"
    unaccented = unicodedata.normalize("NFKD", everything).lower().translate(LOOKALIKES)
    return bool(
        BETTING.search(re.sub(r"[\W_]+", " ", everything))
        or BETTING_IN_PROSE.search(prose)
        or MARKET_NAME.search(re.sub(r"[^a-z]", "", unaccented))
    )


def _plain_letter(char: str) -> str:
    """Return the letter that a decorated character shows, and any other character unchanged."""
    if char.isascii() or unicodedata.normalize("NFD", char) != char:
        return char
    letter = LETTER_NAME.search(unicodedata.name(char, ""))
    return letter[1].lower() if letter else char
