from datetime import datetime, timedelta, timezone
import time

from dotenv import load_dotenv

from main import fetch_prices, store_prices, create_table   # adjust import to your layout

load_dotenv()

NEM_TZ = timezone(timedelta(hours=10))

CHUNK_DAYS = 7
TOTAL_DAYS = 365


def backfill(total_days=TOTAL_DAYS, chunk_days=CHUNK_DAYS):
    create_table()

    end = datetime.now(NEM_TZ).replace(tzinfo=None)
    oldest = end - timedelta(days=total_days)

    chunk_end = end
    total_stored = 0

    while chunk_end > oldest:
        chunk_start = max(chunk_end - timedelta(days=chunk_days), oldest)

        try:
            records = fetch_prices(chunk_start, chunk_end)
            stored = store_prices(records)
            total_stored += stored
            print(f"{chunk_start.date()} to {chunk_end.date()}: {stored} records")
        except Exception as e:
            print(f"{chunk_start.date()} to {chunk_end.date()}: FAILED - {e}")

        chunk_end = chunk_start
        time.sleep(1)

    print(f"done, {total_stored} records processed")


if __name__ == "__main__":
    backfill(total_days=30)