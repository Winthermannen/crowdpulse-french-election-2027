import pytest

from mcp_server.divergence import Forecast, flag_divergences


def forecast(candidate="Jordan Bardella", crowd=0.20, claude=0.20, gemini=0.20, deepseek=0.20):
    return Forecast(
        candidate=candidate,
        crowd_prob=crowd,
        ai_claude=claude,
        ai_gemini=gemini,
        ai_deepseek=deepseek,
    )


def flagged(*forecasts):
    return [each.candidate for each in flag_divergences(forecasts)]


def test_nothing_is_flagged_when_jury_and_crowd_agree():
    assert flagged(forecast("Gabriel Attal"), forecast("Jordan Bardella", claude=0.22)) == []


def test_flags_only_the_diverging_candidate():
    calm = forecast("Gabriel Attal")
    diverging = forecast("Jordan Bardella", crowd=0.20, claude=0.30, gemini=0.25, deepseek=0.26)

    [found] = flag_divergences([calm, diverging])

    assert found.candidate == "Jordan Bardella"
    assert found.ai_avg == pytest.approx(0.27)
    assert found.diff == pytest.approx(0.07)


def test_flags_several_candidates_in_both_directions():
    forecasts = [
        forecast("Gabriel Attal", crowd=0.05, claude=0.10, gemini=0.10, deepseek=0.10),
        forecast("Jordan Bardella"),
        forecast("Marine Le Pen", crowd=0.50, claude=0.40, gemini=0.40, deepseek=0.40),
    ]

    assert flagged(*forecasts) == ["Gabriel Attal", "Marine Le Pen"]
    assert flag_divergences(forecasts)[1].diff == pytest.approx(-0.10)


def test_one_outlying_juror_is_not_a_divergence_when_the_average_agrees():
    assert flagged(forecast(crowd=0.20, claude=0.30, gemini=0.15, deepseek=0.15)) == []


@pytest.mark.parametrize(
    ("crowd", "jury"),
    [
        (0.20, 0.23),
        (0.23, 0.20),
        # In binary floats these differences land just below 0.03.
        (0.26, 0.29),
        (0.29, 0.26),
        (0.54, 0.57),
        (0.93, 0.96),
        # And this one just above.
        (0.36, 0.39),
        (0.0, 0.03),
    ],
)
def test_exactly_three_points_is_flagged(crowd, jury):
    assert flagged(forecast(crowd=crowd, claude=jury, gemini=jury, deepseek=jury))


def test_exactly_three_points_is_flagged_when_jurors_disagree():
    assert flagged(forecast(crowd=0.26, claude=0.19, gemini=0.31, deepseek=0.37))


@pytest.mark.parametrize("jury", [0.2299, 0.229999, 0.22999999, 0.17000001])
def test_just_below_three_points_is_not_flagged(jury):
    assert flagged(forecast(crowd=0.20, claude=jury, gemini=jury, deepseek=jury)) == []
