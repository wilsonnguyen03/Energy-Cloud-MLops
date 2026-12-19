import pytest

import battery as b

ENERGY = b.MAX_ENERGY_PER_INTERVAL


# ---------- Economics ----------

def test_profit_is_zero_at_break_even():
    """The break-even sale price is (now + 2*degradation) / efficiency."""
    now = 50.0
    break_even = (now + 2 * b.DEGRADATION_COST) / b.ROUND_TRIP_EFF
    assert b.charge_then_sell_profit(now, break_even) == pytest.approx(0.0)


def test_break_even_gap_grows_with_price():
    """Efficiency is multiplicative, so the required gap is not a constant."""
    def gap(now):
        return (now + 2 * b.DEGRADATION_COST) / b.ROUND_TRIP_EFF - now

    assert gap(0) < gap(50) < gap(100) < gap(300)


def test_sell_then_rebuy_mirrors_charge_then_sell():
    """Swapping the two prices swaps the two directions."""
    assert b.sell_then_rebuy_profit(200, 50) == pytest.approx(
        b.charge_then_sell_profit(50, 200)
    )


def test_degradation_is_charged_on_both_legs():
    """With no price movement and perfect efficiency the round trip still
    costs two lots of wear."""
    eff, deg = b.ROUND_TRIP_EFF, b.DEGRADATION_COST
    expected = (eff * 100) - 100 - (2 * deg)
    assert b.charge_then_sell_profit(100, 100) == pytest.approx(expected)


# ---------- Policy ----------

def test_charges_on_a_large_rise():
    assert b.decide(50, 200, soc=1.0) == "charge"


def test_discharges_on_a_large_fall():
    assert b.decide(200, 50, soc=1.0) == "discharge"


def test_idles_when_the_move_is_too_small():
    assert b.decide(50, 55, soc=1.0) == "idle"


def test_full_battery_idles_despite_a_large_rise():
    assert b.decide(50, 200, soc=b.CAPACITY_MWH) == "idle"


def test_empty_battery_idles_despite_a_large_fall():
    assert b.decide(200, 50, soc=0.0) == "idle"


def test_margin_is_respected_either_side_of_the_threshold():
    """Derived from the constants, so this holds at any margin setting."""
    now = 50.0
    # Sale price whose profit lands exactly on the margin.
    at_margin = (now + 2 * b.DEGRADATION_COST + b.MIN_PROFIT_MARGIN) / b.ROUND_TRIP_EFF

    assert b.decide(now, at_margin - 1.0, soc=1.0) == "idle"
    assert b.decide(now, at_margin + 1.0, soc=1.0) == "charge"


# ---------- Backtest ----------

def test_empty_input_earns_nothing():
    total, actions, soc = b.backtest([], [], [], b.decide)
    assert total == 0.0
    assert soc == 0.0
    assert sum(actions.values()) == 0


def test_action_counts_sum_to_interval_count():
    n = 50
    prices = [100.0] * n
    total, actions, soc = b.backtest(prices, [100.0] * n, [12] * n, b.decide)
    assert sum(actions.values()) == n


def test_flat_prices_produce_no_trades():
    """No spread means no profitable move in either direction."""
    n = 20
    total, actions, soc = b.backtest([100.0] * n, [100.0] * n, [12] * n, b.decide)
    assert actions["idle"] == n
    assert total == 0.0
    assert soc == 0.0


def test_liquidation_runs_once_not_per_interval():
    """Regression test. A single interval that charges, then liquidates.

    If the end-of-run liquidation ever moves back inside the loop this
    test stays green on one interval but the next test catches it.
    """
    total, actions, soc = b.backtest([100.0], [10_000.0], [12], b.decide)

    charge_cash = -(100.0 * ENERGY) - (b.DEGRADATION_COST * ENERGY)
    liquidation = (100.0 * ENERGY * b.ROUND_TRIP_EFF) - (b.DEGRADATION_COST * ENERGY)

    assert actions["charge"] == 1
    assert soc == pytest.approx(ENERGY)
    assert total == pytest.approx(charge_cash + liquidation)


def test_liquidation_does_not_scale_with_interval_count():
    """The real guard against liquidating inside the loop.

    Holding the same charge over more idle intervals must not change the
    total, because nothing is bought or sold while idling.
    """
    def run(n_idle):
        prices = [100.0] + [100.0] * n_idle
        forecasts = [10_000.0] + [100.0] * n_idle
        hours = [12] * (n_idle + 1)
        return b.backtest(prices, forecasts, hours, b.decide)[0]

    assert run(5) == pytest.approx(run(100))


def test_naive_ignores_the_forecast():
    n = 12
    hours = [12] * n
    a = b.backtest([50.0] * n, [0.0] * n, hours, b.naive)[0]
    z = b.backtest([50.0] * n, [9_999.0] * n, hours, b.naive)[0]
    assert a == pytest.approx(z)


def test_naive_idles_outside_its_windows():
    n = 12
    total, actions, soc = b.backtest([50.0] * n, [0.0] * n, [3] * n, b.naive)
    assert actions["idle"] == n
    assert total == 0.0
