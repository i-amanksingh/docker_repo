import csv
import time
import os
from datetime import datetime, timezone

class Trade_Logging:
    def __init__(self, trade_log_path: str = None):
        # Determine base folder of this script
        base_dir = os.path.dirname(os.path.abspath(__file__))

        # Default log path → E:\git-bot\Trading_bot_advance_Technical\data\trade_log.csv
        self.trade_log_path = trade_log_path or os.path.join(base_dir, "data", "trade_log.csv")

        self._ensure_directories()
        self._initialize_csv_files()

    def _ensure_directories(self):
        """Create directories if missing"""
        dir_path = os.path.dirname(self.trade_log_path)
        if not os.path.exists(dir_path):
            os.makedirs(dir_path, exist_ok=True)
            print(f"✅ Created directory: {dir_path}")

    def _initialize_csv_files(self):
        """Create CSV file with headers if not exists"""
        headers = [
            'timestamp', 'symbol', 'type', 'price', 'quantity', 'pnl_pct', 'pnl_amount'
        ]

        if not os.path.exists(self.trade_log_path):
            try:
                with open(self.trade_log_path, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                print(f"✅ Created log file: {self.trade_log_path}")
            except Exception as e:
                print(f"⚠️ Error creating CSV headers: {e}")

    def _get_timestamp(self):
        ts = int(time.time())
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        return dt.strftime('%Y-%m-%d %H:%M:%S UTC')

    def log_trade(self, symbol: str, trade_type: str, price: float, quantity: float, pnl_pct: float = 0, pnl_amount: float = 0):

        try:
            trade_row = [
                self._get_timestamp(),
                symbol,
                trade_type.upper(),
                price,
                quantity,
                pnl_pct,
                pnl_amount
            ]
            self._append_to_csv(self.trade_log_path, trade_row)
            print(f"📊 Logged {trade_type.upper()} trade for {symbol} at {price}")
        except Exception as e:
            print(f"⚠️ Error logging {trade_type} trade for {symbol}: {e}")

    def _append_to_csv(self, file_path: str, row):
        
        try:
            with open(file_path, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(row)
        except Exception as e:
            print(f"⚠️ Error appending to CSV {file_path}: {e}")
