from datetime import datetime, timedelta, timezone
import os

import psycopg2
from dotenv import load_dotenv
from openelectricity import OEClient
from openelectricity.types import MarketMetric
from psycopg2.extras import execute_values

load_dotenv()

NEM_TZ = timezone(timedelta(hours=10))

def create_table():
    """Create the prices table if it does not exist."""
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS prices (
            region       TEXT             NOT NULL,
            interval_ts  TIMESTAMPTZ      NOT NULL,
            price        DOUBLE PRECISION NOT NULL,
            ingested_at  TIMESTAMPTZ      NOT NULL DEFAULT NOW(),
            PRIMARY KEY (region, interval_ts)
        );
    """)
    conn.commit()
    cur.close()
    conn.close()

def store_prices(records):
    """Insert price records, updating any that already exist.

    Returns the number of records processed.
    """
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()

    execute_values(
        cur,
        """
        INSERT INTO prices (region, interval_ts, price)
        VALUES %s
        ON CONFLICT (region, interval_ts)
        DO UPDATE SET price = EXCLUDED.price, ingested_at = NOW();
        """,
        records,
    )

    conn.commit()
    cur.close()
    conn.close()
    return len(records)

def test_connection():
    """Temporary: confirm the database is reachable."""
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()
    cur.execute("SELECT version();")
    print(cur.fetchone())
    cur.close()
    conn.close()

def count_rows():
    """Temporary: how many rows are in the table."""
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM prices;")
    print("rows in table:", cur.fetchone()[0])
    cur.close()
    conn.close()

def fetch_prices(start, end):
    """Fetch 5-minute prices for all NEM regions between start and end.

    Returns a list of (region, timestamp, price) tuples.
    """
    with OEClient() as client:
        response = client.get_market(
            network_code="NEM",
            metrics=[MarketMetric.PRICE],
            interval="5m",
            date_start=start,
            date_end=end,
            primary_grouping="network_region",
        )

    records = []
    for series in response.data[0].results:
        region = series.columns.region
        for point in series.data:
            timestamp, price = point.root
            records.append((region, timestamp, price))

    return records


def main():
    create_table()

    end = datetime.now(NEM_TZ).replace(tzinfo=None)
    start = end - timedelta(hours=6)

    records = fetch_prices(start, end)
    count = store_prices(records)

    print(f"stored {count} records")
    count_rows()

if __name__ == "__main__":
    main()