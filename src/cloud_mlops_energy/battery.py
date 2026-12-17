CAPACITY_MWH = 2.0          # total energy storage
MAX_POWER_MW = 1.0          # max charge/discharge rate
ROUND_TRIP_EFF = 0.88       # energy out / energy in
DEGRADATION_COST = 10.0     # $/MWh of throughput
INTERVAL_HOURS = 5 / 60     # 5-minute dispatch

MAX_ENERGY_PER_INTERVAL = MAX_POWER_MW * INTERVAL_HOURS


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