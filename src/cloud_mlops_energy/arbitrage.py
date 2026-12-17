"""Backtest the battery arbitrage policies on the held-out test set."""

import mlflow

import battery

from train import (
    FEATURES,
    MODEL_NAME,
    build_features,
    load_prices,
    setup_mlflow,
    split_data,
)


def main():
    setup_mlflow()

    df = build_features(load_prices("SA1"))
    train, _, test = split_data(df)
    print(f"train ends {train['interval_ts'].max()}")
    print(f"test  runs {test['interval_ts'].min()} to {test['interval_ts'].max()}")
    print(f"test set: {len(test):,} intervals")

    champion = mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@champion")
    forecasts = champion.predict(test[FEATURES])

    prices = test["price"].tolist()
    hours = test["hour"].tolist()

    for name, policy in (("forecast", battery.decide), ("naive", battery.naive)):
        total, actions, final_soc = battery.backtest(prices, forecasts, hours, policy)
        print(f"\n{name}")
        print(f"  revenue    ${total:>12,.2f}")
        print(f"  charge     {actions['charge']:>8,}")
        print(f"  discharge  {actions['discharge']:>8,}")
        print(f"  idle       {actions['idle']:>8,}")
        print(f"  final soc  {final_soc:>8.3f} MWh")


if __name__ == "__main__":
    main()