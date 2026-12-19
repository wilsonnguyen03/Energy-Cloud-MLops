# Energy-Cloud-MLOps

[![Live dashboard](https://img.shields.io/badge/live-dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://energy-cloud-mlops-g7h6eqp8dbck7djdmzfslv.streamlit.app/)
[![Tests](https://github.com/wilsonnguyen03/Energy-Cloud-MLops/actions/workflows/test.yml/badge.svg)](https://github.com/wilsonnguyen03/Energy-Cloud-MLops/actions/workflows/test.yml)

Forecasts Australian electricity spot prices an hour ahead and uses those forecasts to decide when a battery should charge or discharge. Runs unattended in the cloud, retrains itself nightly, and only promotes a new model when it beats the one in production.

**[Live dashboard](https://energy-cloud-mlops-g7h6eqp8dbck7djdmzfslv.streamlit.app/)**

![dashboard](screenshots/dashboard.png)

---

## Why I built it

The National Electricity Market settles every 5 minutes, and prices swing from **-$906/MWh to $20,300/MWh** in the same region. If you can see an hour ahead, a battery buys cheap and sells dear. That makes price forecasting one of the few ML problems where the value is measurable in dollars rather than in a metric.

I also wanted a project where the model was the easy part. Most of the work here is the plumbing: getting data in reliably, keeping it correct, knowing when a model has got worse, and being able to roll back.

## Architecture

```
            ┌──────────────────────┐
            │  Open Electricity    │   5-minute dispatch prices
            │  API (NEM)           │   5 regions
            └──────────┬───────────┘
                       │  hourly, GitHub Actions
                       ▼
            ┌──────────────────────┐
            │  Postgres (Neon)     │   idempotent upsert on
            │  prices, forecasts   │   (region, interval_ts)
            └───┬──────────────┬───┘
      nightly   │              │   hourly
                ▼              ▼
    ┌───────────────────┐  ┌──────────────────────┐
    │  train.py         │  │  predict.py          │
    │  features →       │  │  champion forecasts  │
    │  LightGBM →       │  │  → forecasts table   │
    │  challenger vs    │  └──────────┬───────────┘
    │  champion         │             │
    └────┬─────────┬────┘             │
         ▼         ▼                  ▼
  ┌────────────┐ ┌──────┐  ┌──────────────────────┐
  │  MLflow    │ │  S3  │  │  Streamlit dashboard │
  │  registry  │ │      │  │  (read-only role)    │
  └────────────┘ └──────┘  └──────────────────────┘

    battery.py + arbitrage.py — dispatch policy and backtest
```

## Results

### Forecasting

Predicting SA1 price 1 hour ahead (12 dispatch intervals), on a chronological
validation split.

| Model | Val MAE | Val RMSE |
|---|---|---|
| Persistence baseline | 20.88 | 51.40 |
| LightGBM, squared-error objective | 22.23 | 54.65 |
| **LightGBM, MAE objective** | **18.38** | **40.75** |

12.0% better MAE and 20.7% better RMSE than persistence. The middle row is the
first model I trained, and it lost to the baseline. See [RESEARCH.md](RESEARCH.md)
for why the objective was the cause.

### Battery arbitrage

A 2 MWh / 1 MW battery dispatched against the forecasts over the held-out test set:
17,105 intervals, 59.4 days, never seen during training.

| Policy | Revenue | Per day | Trades | $/trade |
|---|---|---|---|---|
| Forecast-driven | $9,455.31 | $159.20 | 1,502 | $6.30 |
| **Naive (clock-based)** | **$9,670.28** | **$162.82** | 2,993 | $3.23 |

**The naive policy wins by 2.2%.** It ignores the model entirely and runs on a
clock: charge 10:00 to 15:59, discharge 18:00 to 21:59, with hours derived from
training data only.

The forecast policy earns nearly twice as much per trade but makes half as many,
because a 1-hour-ahead forecast cannot see the 6-hour midday-to-evening spread that
is the bread and butter of this market.

I am reporting this rather than tuning until the model wins. The full diagnosis,
including a wrong first explanation that cost 86% of the apparent gap, is in
[RESEARCH.md](RESEARCH.md).

## Reliability

- **Running unattended since 15 November 2026**
- **525,600 rows backfilled** for a full year, which is exactly 365 × 288 × 5, so coverage is provably complete with no gaps
- Ingestion is **idempotent**: a composite primary key on `(region, interval_ts)` with `ON CONFLICT DO UPDATE`, and a deliberately overlapping fetch window. A missed or repeated run cannot corrupt the table.
- **25 tests run on every push**, covering the battery physics, the dispatch policy and the backtest loop

That third point is why a 26.5-hour gap in GitHub Actions scheduling caused zero data loss. Scheduled workflows are best-effort and get delayed under load, so the pipeline is built to assume they will be missed.

## How the model works

**Target.** Price 12 intervals ahead, which is 1 hour. Built with `shift(-12)`.

**Features.** Current price, 1-hour and 24-hour lags, hour of day, day of week, and rolling mean and standard deviation over 1-hour and 24-hour windows.

**Split.** Chronological, 70/15/15. Never shuffled, because shuffling a time series leaks the future into training. The test set was held back until the arbitrage backtest.

**Objective.** L1 (`objective="mae"`) rather than the default L2. NEM prices are heavily right-skewed, and the squared objective biases predictions upward chasing spikes it cannot predict.

**Promotion.** Each nightly run trains a challenger and re-scores the current champion on the same validation set, then compares. Comparing against the champion's *stored* metric would be wrong, since the two were measured on different data. The challenger only takes the `champion` alias if it wins.

## Decisions and experiments

- [`DECISIONS.md`](DECISIONS.md) — every design choice with its reasoning, including the ones that turned out wrong
- [`RESEARCH.md`](RESEARCH.md) — experiments with a prediction recorded *before* each run

The entry worth reading is the arbitrage backtest. The naive benchmark beat the model, I diagnosed the forecast horizon as the cause, and a one-line threshold sweep showed my own badly-reasoned constant was responsible for 86% of the gap.

## Running it

```bash
uv sync
cp .env.example .env     # then fill in your own values

uv run python src/cloud_mlops_energy/main.py       # ingest latest prices
uv run python src/cloud_mlops_energy/train.py      # train, evaluate, maybe promote
uv run python src/cloud_mlops_energy/predict.py    # write champion forecasts
uv run python src/cloud_mlops_energy/arbitrage.py  # battery backtest
uv run pytest                                      # tests
uv run streamlit run dashboard/app.py              # dashboard
```

Needs an [Open Electricity](https://openelectricity.org.au/) API key, a Postgres database, and an S3 bucket for MLflow artifacts.

To view experiments and the current champion:

```bash
uv run --env-file .env mlflow ui \
  --backend-store-uri "postgresql+psycopg2://USER:PASSWORD@HOST/DB"
```

The `+psycopg2` matters. SQLAlchemy defaults to psycopg v3, which is not what this project installs.

## Project layout

```
src/cloud_mlops_energy/
  main.py       hourly ingestion
  backfill.py   one-off historical load
  train.py      features, training, evaluation, promotion gate
  predict.py    champion forecasts into the database
  battery.py    battery physics and dispatch policy
  arbitrage.py  backtest against the naive benchmark
dashboard/
  app.py        Streamlit dashboard, read-only database role
tests/
  test_battery.py
.github/workflows/
  ingest.yml    hourly: ingest prices, then write forecasts
  train.yml     nightly, 3am Brisbane
  test.yml      every push
```

## Security

The dashboard is public, so it connects with a dedicated Postgres role that has `SELECT` on two tables and nothing else. The ingestion and training credential is never exposed to it. S3 access uses an IAM user scoped to four actions on one bucket, and the bucket blocks all public access.

## What I would do next

- Forecast a 6-hour window maximum rather than a point an hour ahead, so the policy can see the trade that actually makes money
- Serve the champion behind FastAPI so forecasts are queryable, not just stored
- Drift monitoring: alert when live MAE degrades against the validation figure
- Prediction intervals rather than point forecasts, since a battery policy should size its bets by confidence
- Terraform the S3 bucket and IAM policy instead of clicking through the console
- Retrain per region; the model is SA1-only, and SA1 is the most volatile, so it is the hardest case

## Built with

Python · LightGBM · PostgreSQL (Neon) · MLflow · AWS S3 · GitHub Actions · Streamlit · Altair · pytest · uv
