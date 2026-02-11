import asyncio
from api1 import api_data
import pandas as pd
import os
from datetime import datetime, timedelta
import time

class fetch_data:
    def __init__(self):
        self.api = api_data()
        self.max_limit = 500 

    def _interval_to_milliseconds(self, interval):
        """Convert interval string to milliseconds"""
        unit = interval[-1]
        value = int(interval[:-1]) if len(interval) > 1 else 1

        if unit == 'm':
            return value * 60 * 1000
        elif unit == 'h':
            return value * 60 * 60 * 1000
        elif unit == 'd':
            return value * 24 * 60 * 60 * 1000
        elif unit == 'W':
            return value * 7 * 24 * 60 * 60 * 1000
        elif unit == 'M':
            return value * 30 * 24 * 60 * 60 * 1000
        else:
            return 60 * 1000  # Default 1m    

    async def fetch_ohlcv_data(
        self,
        symbol,
        interval,
        limit_per_request=500,
        start_date=None,
        end_date=None
    ):
        now_ms = int(datetime.now().timestamp() * 1000)

        # 🔹 FIXED TIME LOGIC
        if interval == "1m":
            if start_date is None:
                start_time = int((datetime.now() - timedelta(days=30)).timestamp() * 1000)
            else:
                start_time = int(start_date.timestamp() * 1000)
                
            if end_date is None:
                end_time = now_ms
            else:
                end_time = int(end_date.timestamp() * 1000)
        else:
            if start_date is None:
                start_time = int((datetime.now() - timedelta(days=30)).timestamp() * 1000)
            else:
                start_time = int(start_date.timestamp() * 1000)
                
            if end_date is None:
                end_time = now_ms
            else:
                end_time = int(end_date.timestamp() * 1000)

        # 🔒 SAFETY CHECK
        if start_time >= end_time:
            raise ValueError(
                f"Invalid time range: start_time >= end_time "
                f"({datetime.utcfromtimestamp(start_time/1000)} >= "
                f"{datetime.utcfromtimestamp(end_time/1000)})"
            )

        all_klines = []
        current_start = start_time
        interval_ms = self._interval_to_milliseconds(interval)

        total_time_ms = end_time - start_time
        expected_candles = int(total_time_ms / interval_ms)

        print(f"\n{'='*70}")
        print(f"Fetching {symbol} klines ({interval} interval)")
        print(f"From: {datetime.utcfromtimestamp(start_time/1000)}")
        print(f"To:   {datetime.utcfromtimestamp(end_time/1000)}")
        print(f"Expected candles: ~{expected_candles}")
        print(f"{'='*70}\n")

        batch_count = 0
        while current_start < end_time:
            batch_count += 1

            klines = await self.api.fetch_ohlcv(
                symbol=symbol,
                interval=interval,
                start_time=current_start,
                end_time=end_time,
                limit=500
            )

            if not klines:
                print(f"Batch {batch_count}: No more data available ✗")
                break

            all_klines.extend(klines)

            last_candle_close_time = klines[-1][6]
            current_start = last_candle_close_time + 1

            if last_candle_close_time >= end_time:
                print("   → Reached target end time")
                break

            await asyncio.sleep(0.3)

        return symbol, interval, all_klines

async def main1():
    instance = fetch_data()
    timeframes = ['1m','15m' ]
    symbols = ['PIPPINUSDT']

    start_ms = 1767338100000  # Your ms value
    start_dt = datetime.fromtimestamp(start_ms / 1000)
    results = await asyncio.gather(*[
        instance.fetch_ohlcv_data(symbol, tf ,start_date= start_dt )
        for symbol in symbols for tf in timeframes
    ])

    for symbol, tf, ohlcv in results:
        all_rows = []

        for row in ohlcv:
            if len(row) >= 6:
                all_rows.append({
                    "symbol": symbol,
                    "timeframe": tf,
                    "open_time": row[0],
                    "close_time": row[6] if len(row) > 6 else None,
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                    "quote_volume": float(row[7]) if len(row) > 7 else None,
                })

        df = pd.DataFrame(all_rows)
        df["open_time"] = pd.to_datetime(df["open_time"], unit='ms')
        df["close_time"] = pd.to_datetime(df["close_time"], unit='ms')

        os.makedirs(f"new_data/{symbol}", exist_ok=True)
        df.to_csv(f"new_data/{symbol}/{tf}_ohlcv_data.csv", index=False)

        print("✅ Saved ohlcv_data.csv successfully!")
        print(df.head())

if __name__ == "__main__":
    asyncio.run(main1())
