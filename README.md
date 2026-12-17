# Energy-Cloud-MLOps

Forecasts Australian electricity spot prices an hour ahead and uses those forecasts to decide when a battery should charge or discharge. Runs unattended in the cloud, retrains itself nightly, and only promotes a new model when it beats the one in production.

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
            │  Postgres (Neon)      │  idempotent upsert on
            │  prices table         │  (region, interval_ts)
            └──────────┬───────────┘
                       │  nightly, GitHub Actions
                       ▼
    ┌──────────────────────────────────────┐
    │  train.py                             │
    │  features → LightGBM → evaluate       │
    │  challenger vs champion on same split │
    └──────────┬───────────────────┬────────┘
               │                   │
               ▼                   ▼
    ┌──────────────────┐  ┌──────────────────┐
    │  MLflow registry  │  │  S3              │
    │  (Postgres)       │  │  model artifacts │
    │  champion alias   │  └──────────────────┘
    └──────────┬───────┘
               │
               ▼
    ┌──────────────────────┐
    │  battery arbitrage    │  charge / discharge / idle
    │  backtest             │  vs naive benchmark
    └──────────────────────┘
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

### Battery arbitrage

*To be filled in once the backtest runs.*

| Policy | Revenue over backtest period |
|---|---|
| Naive: charge overnight, sell evening peak | TBD |
| Forecast-driven | TBD |

## Reliability

- **Running unattended since 15 November 2026**
- **525,600 rows backfilled** for a full year, which is exactly 365 × 288 × 5, so coverage is provably complete with no gaps
- Ingestion is **idempotent**: a composite primary key on `(region, interval_ts)` with `ON CONFLICT DO UPDATE`, and a deliberately overlapping fetch window. A missed or repeated run cannot corrupt the table.

That last point is why a 26.5-hour gap in GitHub Actions scheduling caused zero data loss. Scheduled workflows are best-effort and get delayed under load, so the pipeline is built to assume they will be missed.

## How the model works

**Target.** Price 12 intervals ahead, which is 1 hour. Built with `shift(-12)`.

**Features.** Current price, 1-hour and 24-hour lags, hour of day, day of week, and rolling mean and standard deviation over 1-hour and 24-hour windows.

**Split.** Chronological, 70/15/15. Never shuffled, because shuffling a time series leaks the future into training. The test set is computed and deliberately never touched.

**Objective.** L1 (`objective="mae"`) rather than the default L2. NEM prices are heavily right-skewed, and the squared objective biases predictions upward chasing spikes it cannot predict.

**Promotion.** Each nightly run trains a challenger and scores it against the current champion on the same validation set. The challenger only takes the `champion` alias if it wins. No automatic promotion on a worse model.

## Decisions and experiments

- [`DECISIONS.md`](DECISIONS.md) — every design choice with its reasoning, including the ones that turned out wrong
- [`RESEARCH.md`](RESEARCH.md) — experiments with a prediction recorded *before* each run

The L1/L2 entry is the one worth reading. I predicted validation MAE would improve and RMSE would get worse. MAE improved, and RMSE improved too, which I had not expected. The write-up explains why.

## Running it

```bash
uv sync
cp .env.example .env     # then fill in your own values
uv run python src/cloud_mlops_energy/main.py    # ingest
uv run python src/cloud_mlops_energy/train.py   # train and maybe promote
```

Needs an [Open Electricity](https://openelectricity.org.au/) API key, a Postgres database, and an S3 bucket for MLflow artifacts.

To view experiments and the current champion:

```bash
uv run --env-file .env mlflow ui --backend-store-uri "$DATABASE_URL"
```

## Project layout

```
src/cloud_mlops_energy/
  main.py      hourly ingestion
  backfill.py  one-off historical load
  train.py     features, training, evaluation, promotion gate
  battery.py   battery physics and arbitrage backtest
.github/workflows/
  ingest.yml   hourly
  train.yml    nightly, 3am Brisbane
```

## What I would do next

- Serve the champion behind FastAPI so forecasts are queryable, not just logged
- Drift monitoring: alert when live MAE degrades against the validation figure
- Prediction intervals rather than point forecasts, since a battery policy should size its bets by confidence
- Terraform the S3 bucket and IAM policy instead of clicking through the console
- Retrain per region; the model is SA1-only and SA1 is the most volatile, so it is the hardest case

## Built with

Python · LightGBM · PostgreSQL (Neon) · MLflow · AWS S3 · GitHub Actions · uv
