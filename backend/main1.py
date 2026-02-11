import asyncio
import json
from api1 import api_data
import time
from main2 import fetch_data
import pandas as pd
import os
import logging
from edit_paper_breakout import valid_breakout
from datetime import datetime, timedelta
from edit_place_trade import TradeExecutor
import numpy as np
import traceback
from telegram_message import start_telegram_bot

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler('breakout_filter.log', mode='a', encoding='utf-8'),
        logging.StreamHandler() 
    ]
)
logger = logging.getLogger(__name__)

class BreakoutMonitor:
    def __init__(self):
        self.symbol_name = {}
        self.trade_executor = TradeExecutor()
        self.monitoring_tasks = {}  
        self.fetch_semaphore = asyncio.Semaphore(8)      # per-symbol filter fetches
        self.scan_semaphore = asyncio.Semaphore(10)      # parallel breakout checks
        self.ohlcv_semaphore = asyncio.Semaphore(5)      # historical OHLCV downloads
        self.data_fetcher = fetch_data()
        self.emergency_stop = False
        self.max_loss_pct = 10.0
        self.initial_balance = self._load_paper_initial_balance()
        self.file_lock = asyncio.Lock()    
        self.api = api_data()
        self.paper_trades = valid_breakout()    
        
    def _load_paper_initial_balance(self) -> float:
        try:
            if os.path.exists("paper_balance.json"):
                with open("paper_balance.json", "r") as f:
                    data = json.load(f)
                    return float(data.get("initial_balance", 100.0))
        except Exception as e:
            print(f"⚠️ Could not load paper initial balance: {e}")
        return 100.0
    
    async def add_symbol(self, symbol, resistance, tp = None, sl = None) -> bool:
        
        if symbol in self.symbol_name:
            return False

        self.symbol_name[symbol] = {
            "resistance": resistance,
            "tp": tp,
            "sl": sl,
            "task": None
        }
        return True

    async def remove_symbol(self, symbol) -> bool:
        if symbol not in self.symbol_name:
            return False

        task = self.symbol_name[symbol].get("task")
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                logger.info(f"Monitoring task for {symbol} cancelled.")

        del self.symbol_name[symbol]
        return True
    
    async def monitor_symbol(self,api, symbol):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                while True:
                    scan_start = time.time()
                    try:
                        resistance = self.symbol_name[symbol]['resistance']
                        ticker = self.api.get_tickers([symbol])
                        if not ticker:
                            logger.warning(f"No ticker data for {symbol}")
                            await asyncio.sleep(10)
                            continue
                        current_price = float(ticker["price"])
                        
                        dct_pct = resistance / current_price * 100 - 100
                        
                        if -2 <= abs(dct_pct) <= 5:
                            self.monitoring_tasks[symbol] = asyncio.create_task(
                                self.paper_trades.is_breakout(api,symbol,resistance)
                                )
                            
                        
                    except Exception as e:
                        print(f"❌ Error fetching price for {symbol}: {e}")
                        continue
            
            except Exception as e:
                logger.error(f"Error in monitor_symbol for {symbol}: {e}")
                traceback.print_exc()
                retry_count += 1
                await asyncio.sleep(5)            
                    
        
    async def start_monitoring(self):
        try:
            while True:
                await asyncio.sleep(1)
                
                for symbol , data in self.symbol_name.items():
                    if data["task"] is None or data["task"].done():
                        task = asyncio.create_task(self.monitor_symbol(symbol))
                        self.monitoring_tasks= task
                        data["task"] = task
                
                completed = [s for s, t in self.monitoring_tasks.items() if t.done()]
                for s in completed:
                    del self.monitoring_tasks[s]
                
        except Exception as e:
            logger.error(f"Error in start_monitoring: {e}")
            traceback.print_exc()