import os

import pandas as pd
import psycopg2
from dotenv import load_dotenv

from pathlib import Path
import joblib

load_dotenv()

FEATURES = [
    'price', 'lag_1h', 'lag_24h',
    'hour', 'day',
    'roll_mean_1h', 'roll_mean_24h',
    'roll_std_1h', 'roll_std_24h',
]

def load_prices(region="SA1"):
    """Load all price history for one region, oldest first."""
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    df = pd.read_sql(
        """
        SELECT interval_ts, price
        FROM prices
        WHERE region = %s
        ORDER BY interval_ts
        """,
        conn,
        params=(region,),
    )
    conn.close()
    return df

def  build_features(df):
    """Add columns of features to the dataframe: 1 hour ahead price (12 x 5 minute intervals). lag of 1 hour and 24 hour, hour and day of week aswell as 
    rolling average across 1 hour and 24 hour."""
    df = df.copy()
    df['target'] = df['price'].shift(-12)
    df['lag_1h'] = df['price'].shift(12)
    df['lag_24h'] = df['price'].shift(288)
    df['hour'] = df['interval_ts'].dt.tz_convert("Australia/Brisbane").dt.hour 
    df['day'] = df['interval_ts'].dt.tz_convert("Australia/Brisbane").dt.dayofweek
    df['roll_mean_1h'] = df['price'].rolling(12).mean()
    df['roll_mean_24h'] = df['price'].rolling(288).mean()
    df['roll_std_1h'] = df['price'].rolling(12).std()
    df['roll_std_24h'] = df['price'].rolling(288).std()
    return df

def split_data(df):
    """Split the data into train, validation and test sets."""
    df = df.copy()
    total = df.shape[0]
    train_amount = int(total * 0.70)
    val_amount = int(total * 0.85)

    train = df.iloc[:train_amount]
    val = df.iloc[train_amount:val_amount]
    test = df.iloc[val_amount:]

    return train, val, test

def metrics(predictions, actuals):
    """MAE and RMSE between any predictions and actuals."""
    errors = predictions - actuals
    mae = errors.abs().mean()
    rmse = (errors ** 2).mean() ** 0.5
    return mae, rmse

def make_xy(df):
    """Return the features and target for the model."""
    X = df[FEATURES]
    y = df['target']
    return X, y

import lightgbm as lgb


def train_model(X, y):
    """Train a gradient boosting regressor."""
    model = lgb.LGBMRegressor(
        objective="mae",
        n_estimators=500,
        learning_rate=0.05,
        random_state=42,
    )
    model.fit(X, y)
    return model

MODEL_DIR = Path("models")


def save_model(model, name="model.pkl"):
    """Write a trained model to disk."""
    MODEL_DIR.mkdir(exist_ok=True)
    path = MODEL_DIR / name
    joblib.dump(model, path)
    return path

if __name__ == "__main__":
    df = load_prices()
    df = build_features(df)

    train, val, test = split_data(df)

    X_train, y_train = make_xy(train)
    X_val, y_val = make_xy(val)
    X_test, y_test = make_xy(test)

    model = train_model(X_train, y_train)

    train_preds = pd.Series(model.predict(X_train), index=y_train.index)
    val_preds = pd.Series(model.predict(X_val), index=y_val.index)

    p_train_mae, p_train_rmse = metrics(train["price"], train["target"])
    m_train_mae, m_train_rmse = metrics(train_preds, y_train)

    p_val_mae, p_val_rmse = metrics(val["price"], val["target"])
    m_val_mae, m_val_rmse = metrics(val_preds, y_val)

    print(f"persistence train  MAE {p_train_mae:8.2f}   RMSE {p_train_rmse:8.2f}")
    print(f"model       train  MAE {m_train_mae:8.2f}   RMSE {m_train_rmse:8.2f}")
    print(f"persistence val    MAE {p_val_mae:8.2f}   RMSE {p_val_rmse:8.2f}")
    print(f"model       val    MAE {m_val_mae:8.2f}   RMSE {m_val_rmse:8.2f}")

    print("\ntrain target:")
    print(y_train.describe())
    print("\nval target:")
    print(y_val.describe())
    path = save_model(model)
    print(f"\nsaved model to {path}")