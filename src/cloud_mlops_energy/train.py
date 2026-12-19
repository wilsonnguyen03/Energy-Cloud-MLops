import os

import pandas as pd
import psycopg2
from dotenv import load_dotenv

from pathlib import Path
import joblib

import boto3
import mlflow

from mlflow import MlflowClient

load_dotenv()

FEATURES = [
    'price', 'lag_1h', 'lag_24h',
    'hour', 'day',
    'roll_mean_1h', 'roll_mean_24h',
    'roll_std_1h', 'roll_std_24h',
]

EXPERIMENT_NAME = "energy-price-forecast"
MODEL_NAME = "energy-price-forecaster"

def get_champion():
    """Load the current champion model, or None if there isn't one yet."""
    try:
        return mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@champion")
    except Exception:
        return None


def promote(version):
    """Point the champion alias at this version."""
    mlflow.MlflowClient().set_registered_model_alias(
        MODEL_NAME, "champion", version
    )

def setup_mlflow():
    """Point MLflow at Postgres for metadata and S3 for artifacts."""
    uri = os.getenv("DATABASE_URL").replace(
        "postgresql://", "postgresql+psycopg2://", 1
    )
    mlflow.set_tracking_uri(uri)

    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(
            EXPERIMENT_NAME,
            artifact_location=f"s3://{os.getenv('S3_BUCKET')}/mlflow-artifacts",
        )

    mlflow.set_experiment(EXPERIMENT_NAME)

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

def  build_features(df, include_target=True):
    """Add columns of features to the dataframe: 1 hour ahead price (12 x 5 minute intervals). lag of 1 hour and 24 hour, hour and day of week aswell as 
    rolling average across 1 hour and 24 hour."""
    df = df.copy()
    if include_target:
        df['target'] = df['price'].shift(-12)
    df['lag_1h'] = df['price'].shift(12)
    df['lag_24h'] = df['price'].shift(288)
    df['hour'] = df['interval_ts'].dt.tz_convert("Australia/Brisbane").dt.hour 
    df['day'] = df['interval_ts'].dt.tz_convert("Australia/Brisbane").dt.day_of_week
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




def test_s3():
    """Temporary: confirm we can write to and read from the bucket."""
    s3 = boto3.client("s3")
    bucket = os.getenv("S3_BUCKET")

    s3.upload_file("models/model.pkl", bucket, "test/model.pkl")
    print("uploaded")

    response = s3.list_objects_v2(Bucket=bucket)
    for obj in response.get("Contents", []):
        print(obj["Key"], obj["Size"], "bytes")



if __name__ == "__main__":
    setup_mlflow()
    
    client = MlflowClient()
    for v in client.search_model_versions(f"name='{MODEL_NAME}'"):
        print(f"version {v.version}  aliases: {v.aliases}")

    df = load_prices()
    df = build_features(df)

    train, val, test = split_data(df)

    X_train, y_train = make_xy(train)
    X_val, y_val = make_xy(val)
    X_test, y_test = make_xy(test)

    with mlflow.start_run():
        mlflow.log_params({
            "objective": "mae",
            "n_estimators": 500,
            "learning_rate": 0.05,
            "region": "SA1",
            "horizon_intervals": 12,
            "n_features": len(FEATURES),
        })

        model = train_model(X_train, y_train)

        train_preds = pd.Series(model.predict(X_train), index=y_train.index)
        val_preds = pd.Series(model.predict(X_val), index=y_val.index)

        p_train_mae, p_train_rmse = metrics(train["price"], train["target"])
        m_train_mae, m_train_rmse = metrics(train_preds, y_train)
        p_val_mae, p_val_rmse = metrics(val["price"], val["target"])
        m_val_mae, m_val_rmse = metrics(val_preds, y_val)

        mlflow.log_metrics({
            "train_mae": m_train_mae,
            "train_rmse": m_train_rmse,
            "val_mae": m_val_mae,
            "val_rmse": m_val_rmse,
            "persistence_val_mae": p_val_mae,
            "persistence_val_rmse": p_val_rmse,
        })

        info = mlflow.lightgbm.log_model(
            model,
            name="model",
            registered_model_name=MODEL_NAME,
        )
        champion = get_champion()

        if champion is None:
            promote(info.registered_model_version)
            mlflow.log_param("promoted", "first_model")
        else:
            champ_preds = pd.Series(
                champion.predict(X_val), index=y_val.index
            )
            champ_mae, _ = metrics(champ_preds, y_val)

            if m_val_mae < champ_mae:
                promote(info.registered_model_version)
                mlflow.log_param("promoted", "beat_champion")
            else:
                mlflow.log_param("promoted", "rejected")

            mlflow.log_metric("champion_val_mae", champ_mae)

        print(f"persistence train  MAE {p_train_mae:8.2f}   RMSE {p_train_rmse:8.2f}")
        print(f"model       train  MAE {m_train_mae:8.2f}   RMSE {m_train_rmse:8.2f}")
        print(f"persistence val    MAE {p_val_mae:8.2f}   RMSE {p_val_rmse:8.2f}")
        print(f"model       val    MAE {m_val_mae:8.2f}   RMSE {m_val_rmse:8.2f}")