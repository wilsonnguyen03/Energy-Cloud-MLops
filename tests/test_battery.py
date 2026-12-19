import pytest

import battery as b

ENERGY = b.MAX_ENERGY_PER_INTERVAL   # 0.08333 MWh per 5-minute interval


def test_charge_from_empty():
    soc, cash = b.step(0.0, "charge", 100)
    assert soc == pytest.approx(ENERGY)
    assert cash == pytest.approx(-9.1667, abs=1e-3)


def test_charge_at_negative_price_earns_money():
    """Negative prices pay you to consume, so charging is cash positive."""
    soc, cash = b.step(0.0, "charge", -50)
    assert soc == pytest.approx(ENERGY)
    assert cash > 0
    assert cash == pytest.approx(3.3333, abs=1e-3)


def test_full_battery_cannot_charge():
    soc, cash = b.step(b.CAPACITY_MWH, "charge", 100)
    assert soc == pytest.approx(b.CAPACITY_MWH)
    assert cash == pytest.approx(0.0)


def test_discharge():
    soc, cash = b.step(1.0, "discharge", 200)
    assert soc == pytest.approx(1.0 - ENERGY)
    assert cash == pytest.approx(13.8333, abs=1e-3)


def test_empty_battery_cannot_discharge():
    soc, cash = b.step(0.0, "discharge", 200)
    assert soc == pytest.approx(0.0)
    assert cash == pytest.approx(0.0)


def test_idle_changes_nothing():
    soc, cash = b.step(1.0, "idle", 200)
    assert soc == pytest.approx(1.0)
    assert cash == pytest.approx(0.0)


def test_charge_clamps_near_full():
    """With less headroom than the power limit, headroom binds."""
    headroom = ENERGY / 2
    soc, _ = b.step(b.CAPACITY_MWH - headroom, "charge", 100)
    assert soc == pytest.approx(b.CAPACITY_MWH)


def test_discharge_clamps_near_empty():
    held = ENERGY / 2
    soc, _ = b.step(held, "discharge", 200)
    assert soc == pytest.approx(0.0)