"""Crowd probabilities from Polymarket. SPEC.md, "Polymarket source", explains the method."""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from fetchers.http import get_bytes

EVENT_ID = "79987"
EVENT_URL = f"https://gamma-api.polymarket.com/events/{EVENT_ID}"
OTHER = "Other"
MAX_TOTAL_ERROR = 0.1


class PolymarketError(Exception):
    """The response cannot be turned into trustworthy probabilities."""


@dataclass(frozen=True)
class MarketOdds:
    market_id: str
    question: str
    probabilities: dict[str, float]


def fetch_market_odds(
    candidates: Iterable[str], get: Callable[[str], bytes] = get_bytes
) -> MarketOdds:
    """Return each candidate's normalised probability of winning, plus `Other`.

    Raises `PolymarketError` rather than return numbers that look plausible but are not:
    the ledger is append-only, so a bad snapshot cannot be taken back.
    """
    try:
        event = json.loads(get(EVENT_URL))
        closed = event["closed"]
        prices = {
            market["groupItemTitle"]: _yes_price(market)
            for market in event["markets"]
            if market["active"] and market.get("outcomePrices")
        }
        market_id, question = event["id"], event["title"]
    except (KeyError, TypeError, ValueError) as error:
        raise PolymarketError(f"unexpected response shape: {error!r}") from error

    if closed:
        raise PolymarketError(f"event {EVENT_ID} is closed")
    total = sum(prices.values())
    if abs(total - 1) > MAX_TOTAL_ERROR:
        raise PolymarketError(f"prices sum to {total:.4f}, too far from 1 to normalise")
    listed = [name for name in candidates if name != OTHER]
    if missing := [name for name in listed if name not in prices]:
        raise PolymarketError(f"no priced Polymarket outcome for: {', '.join(missing)}")

    probabilities = {name: prices.pop(name) / total for name in listed}
    probabilities[OTHER] = sum(prices.values()) / total
    return MarketOdds(market_id, question, probabilities)


def _yes_price(market: dict) -> float:
    prices = dict(zip(json.loads(market["outcomes"]), json.loads(market["outcomePrices"])))
    price = float(prices["Yes"])
    # Below one tick nobody is bidding: the price is half an empty spread, not a belief.
    return price if price >= market["orderPriceMinTickSize"] else 0.0
