import os

import pandas as pd
import psycopg2
from dotenv import load_dotenv

load_dotenv()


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
    df['roll_std_1h'] = df['price'].rolling(12). 
    return df

if __name__ == "__main__":
    df = load_prices()
    df = build_features(df)
    print(df.shape)
    print(df.head())
    print(df.tail())