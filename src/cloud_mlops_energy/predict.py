"""Write champion-model forecasts to the database for the dashboard."""

import os
from datetime import timedelta

import mlflow
import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

from train import FEATURES, MODEL_NAME, build_features, load_prices, setup_mlflow

load_dotenv()

REGION = "SA1"
WINDOW_DAYS = 7      # overlapping window, same self-healing idea as ingestion
HORIZON = timedelta(hours=1)


def store_forecasts(rows):
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()
    execute_values(
        cur,
        """
        INSERT INTO forecasts (region, interval_ts, target_ts, predicted, model_version)
        VALUES %s
        ON CONFLICT (region, interval_ts)
        DO UPDATE SET predicted = EXCLUDED.predicted,
                      target_ts = EXCLUDED.target_ts,
                      model_version = EXCLUDED.model_version,
                      created_at = NOW();
        """,
        rows,
    )
    conn.commit()
    cur.close()
    conn.close()


def main():
    setup_mlflow()

    version = mlflow.MlflowClient().get_model_version_by_alias(MODEL_NAME, "champion").version
    champion = mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@champion")

    df = build_features(load_prices(REGION), include_target=False)
    recent = df[df["interval_ts"] >= df["interval_ts"].max() - timedelta(days=WINDOW_DAYS)]

    predictions = champion.predict(recent[FEATURES])

    rows = [
        (REGION, ts, ts + HORIZON, float(p), str(version))
        for ts, p in zip(recent["interval_ts"], predictions)
    ]
    store_forecasts(rows)
    print(f"wrote {len(rows):,} forecasts from model version {version}")


if __name__ == "__main__":
    main()