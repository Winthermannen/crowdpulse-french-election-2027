import json
from pathlib import Path

import pytest

from fetchers.polymarket import PolymarketError, fetch_market_odds

ROOT = Path(__file__).parent.parent
RECORDED = (ROOT / "tests/fixtures/polymarket_event.json").read_bytes()
TRACKED = json.loads((ROOT / "data/candidates.json").read_text(encoding="utf-8"))["candidates"]


def test_returns_normalised_probability_per_candidate():
    odds = fetch_market_odds(["Marine Le Pen", "David Lisnard", "Other"], get=lambda url: RECORDED)

    # Recorded prices: Le Pen 0.4995, Lisnard 0.2935; every tradable price sums to 1.013.
    assert odds.probabilities == pytest.approx(
        {"Marine Le Pen": 0.493090, "David Lisnard": 0.289733, "Other": 0.217177}, abs=1e-6
    )
    assert sum(odds.probabilities.values()) == pytest.approx(1.0, abs=1e-12)
    assert odds.market_id == "79987"
    assert odds.question == "French Presidential Election Winner"


def test_candidate_nobody_bids_on_gets_zero():
    odds = fetch_market_odds(["Bruno Retailleau", "Other"], get=lambda url: RECORDED)

    assert odds.probabilities == pytest.approx({"Bruno Retailleau": 0.0, "Other": 1.0})


def test_newly_named_outcome_without_bids_does_not_dilute_the_others():
    event = json.loads(RECORDED)
    slot = next(m for m in event["markets"] if m["groupItemTitle"] == "Person AB")
    # No bestBid, as recorded for Christine Lagarde in the first-round event (ask only).
    slot.pop("bestBid")
    slot |= {"active": True, "bestAsk": 0.09, "outcomePrices": '["0.045", "0.955"]'}

    odds = fetch_market_odds(["Marine Le Pen"], get=lambda url: json.dumps(event).encode())

    assert odds.probabilities["Marine Le Pen"] == pytest.approx(0.493090, abs=1e-6)


def test_unknown_candidate_is_an_error():
    with pytest.raises(PolymarketError, match="Emmanuel Micron"):
        fetch_market_odds(["Emmanuel Micron"], get=lambda url: RECORDED)


def test_unnamed_placeholder_is_not_a_candidate():
    with pytest.raises(PolymarketError, match="Person AB"):
        fetch_market_odds(["Person AB"], get=lambda url: RECORDED)


def test_closed_event_is_an_error():
    event = json.loads(RECORDED)
    event["closed"] = True

    with pytest.raises(PolymarketError, match="closed"):
        fetch_market_odds(["Marine Le Pen"], get=lambda url: json.dumps(event).encode())


def test_prices_that_do_not_add_up_to_about_one_are_an_error():
    event = json.loads(RECORDED)
    event["markets"] = [m for m in event["markets"] if m["groupItemTitle"] != "David Lisnard"]

    with pytest.raises(PolymarketError, match="0.7195"):
        fetch_market_odds(["Marine Le Pen"], get=lambda url: json.dumps(event).encode())


def test_unexpected_response_shape_is_an_error():
    with pytest.raises(PolymarketError):
        fetch_market_odds(["Marine Le Pen"], get=lambda url: b'{"id": "79987"}')


def test_every_tracked_candidate_is_a_real_outcome():
    odds = fetch_market_odds(TRACKED, get=lambda url: RECORDED)

    assert list(odds.probabilities) == TRACKED
    assert TRACKED[-1] == "Other"
    assert odds.probabilities["Other"] < 0.05


@pytest.mark.live
def test_live_polymarket():
    odds = fetch_market_odds(TRACKED)

    assert sum(odds.probabilities.values()) == pytest.approx(1.0)
