CAPACITY_MWH = 2.0          # total energy storage
MAX_POWER_MW = 1.0          # max charge/discharge rate
ROUND_TRIP_EFF = 0.88       # energy out / energy in
DEGRADATION_COST = 10.0     # $/MWh of throughput
INTERVAL_HOURS = 5 / 60     # 5-minute dispatch
MAX_ENERGY_PER_INTERVAL = MAX_POWER_MW * INTERVAL_HOURS   # = 0.0833
MIN_PROFIT_MARGIN = 0.0

def step(soc, action, price):
    """Apply one dispatch interval.

    soc is current state of charge in MWh.
    action is 'charge', 'discharge' or 'idle'.
    price is the spot price in $/MWh for this interval.

    Returns (new_soc, cashflow). Cashflow is negative when buying,
    positive when selling.
    """
    if action == "charge":
        headroom = CAPACITY_MWH - soc
        energy = min(MAX_ENERGY_PER_INTERVAL, headroom)
        cashflow = -(price * energy) - (DEGRADATION_COST * energy)
        return soc + energy, cashflow

    if action == "discharge":
        energy = min(MAX_ENERGY_PER_INTERVAL, soc)
        cashflow = (price * energy * ROUND_TRIP_EFF) - (DEGRADATION_COST * energy)
        return soc - energy, cashflow

    return soc, 0.0

def charge_then_sell_profit(price_now, price_later):
    return (ROUND_TRIP_EFF * price_later) - price_now - (2 * DEGRADATION_COST)

def sell_then_rebuy_profit(price_now, price_later):
    return (ROUND_TRIP_EFF * price_now) - price_later - (2 * DEGRADATION_COST)

def decide(price_now, price_forecast, soc, hour=None):
    """Decide whether to charge, discharge or idle.

    price_now is the current spot price in $/MWh.
    price_forecast is the forecast for the next 1 hour or interval in $/MWh.
    soc is the current state of charge in MWh.

    Returns 'charge', 'discharge' or 'idle'.
    """
    buy_profit = charge_then_sell_profit(price_now, price_forecast)
    sell_profit = sell_then_rebuy_profit(price_now, price_forecast)

    if buy_profit > MIN_PROFIT_MARGIN and soc < CAPACITY_MWH:
        return "charge"
    if sell_profit > MIN_PROFIT_MARGIN and soc > 0.0:
        return "discharge"
    return "idle"

def backtest(prices, forecasts, hours, policy):
    soc = 0.0
    total = 0.0
    actions = {"charge": 0, "discharge": 0, "idle": 0}

    for price_now, price_forecast, hour in zip(prices, forecasts, hours):
        action = policy(price_now, price_forecast, soc, hour)
        soc, cashflow = step(soc, action, price_now)
        total += cashflow
        actions[action] += 1
        # Value whatever is left in the battery at the final price, so a
        # policy that ends holding unsold energy is not penalised for it.
    if soc > 0:
        total += (prices[-1] * soc * ROUND_TRIP_EFF) - (DEGRADATION_COST * soc)

    return total, actions, soc

CHARGE_HOURS = range(10, 16)      # 10:00 to 15:59, cheapest block
DISCHARGE_HOURS = range(18, 22)   # 18:00 to 21:59, evening peak


def naive(price_now, price_forecast, soc, hour):
    """Benchmark policy. Ignores the forecast entirely.

    Charges through the midday solar glut and discharges into the
    evening peak, on the clock alone. Hours chosen from the observed
    SA1 average price by hour: cheapest 13:00 at $8.84, dearest 19:00
    at $200.76.
    """
    if hour in CHARGE_HOURS and soc < CAPACITY_MWH:
        return "charge"
    if hour in DISCHARGE_HOURS and soc > 0.0:
        return "discharge"
    return "idle"

if __name__ == "__main__":
    print("physics")
    print(" ", step(0.0, "charge", 100))      # soc 0.0833, about -9.17
    print(" ", step(0.0, "charge", -50))      # soc 0.0833, about +3.34
    print(" ", step(2.0, "charge", 100))      # soc 2.0, 0.0, already full
    print(" ", step(1.0, "discharge", 200))   # soc 0.9167, about +13.83
    print(" ", step(0.0, "discharge", 200))   # soc 0.0, 0.0, empty

    print("\nbreak-even gap by price level")
    for p in (0, 50, 100, 300):
        need = (p + 2 * DEGRADATION_COST) / ROUND_TRIP_EFF
        print(f"  now ${p:>4}  ->  need ${need:7.2f}   gap ${need - p:6.2f}")

    print("\npolicy")
    cases = [
        (50, 200, 1.0, "big rise, should charge"),
        (50, 55, 1.0, "tiny rise, should idle"),
        (200, 50, 1.0, "big fall, should discharge"),
        (50, 200, 2.0, "big rise but full, should idle"),
        (200, 50, 0.0, "big fall but empty, should idle"),
        (50, 85, 1.0, "gap 35, clears break-even but not the margin"),
    ]
    for now, fcst, soc, note in cases:
        action = decide(now, fcst, soc)
        print(f"  now ${now:>3}  fcst ${fcst:>3}  soc {soc:>3}  ->  {action:<9} ({note})")