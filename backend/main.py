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

# Configure logging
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
        self.symbol_name = []
        self.mexc_future_list = []
        self.analysis_list = []
        self.analysis_counter = 0
        self.mexc_symbol_list = []
        self.trade_executor = TradeExecutor()
        self.zone_cache = {}     
        self.monitoring_tasks = {}  
        self.price_history = {}
        self.open_orders = []  # pending limit orders waiting to fill
        self.open_order_counter = 0
        # Concurrency guards to speed up scans while respecting API limits
        self.fetch_semaphore = asyncio.Semaphore(8)      # per-symbol filter fetches
        self.scan_semaphore = asyncio.Semaphore(10)      # parallel breakout checks
        self.ohlcv_semaphore = asyncio.Semaphore(5)      # historical OHLCV downloads
        
        # self.zone_detector = ProZoneDetector()
        self.data_fetcher = fetch_data()
        self.emergency_stop = False
        self.max_loss_pct = 10.0
        self.initial_balance = self._load_paper_initial_balance()
        self.file_lock = asyncio.Lock()

    def _load_paper_initial_balance(self) -> float:
        try:
            if os.path.exists("paper_balance.json"):
                with open("paper_balance.json", "r") as f:
                    data = json.load(f)
                    return float(data.get("initial_balance", 100.0))
        except Exception as e:
            print(f"⚠️ Could not load paper initial balance: {e}")
        return 100.0
    
    async def emergency_loss_protection(self):
        while True:
            await asyncio.sleep(60)
            try:
                if not self.initial_balance:
                    continue
                async with api_data() as api:
                    current_balance = float(await api.get_account_balance())
                loss_pct = ((self.initial_balance - current_balance) / self.initial_balance) * 100
                if loss_pct > self.max_loss_pct:
                    print(f"\n🚨 EMERGENCY STOP: Loss {loss_pct:.2f}%")
                    self.emergency_stop = True
                    async with api_data() as api:
                        pm = self.trade_executor.position_manager
                        for i, slot in enumerate(pm.slots):
                            if slot["used"]:
                                await self.trade_executor.close_trade(i, slot['symbol'], "emergency_stop")
                    break
            except Exception as e:
                print(f"❌ Error in emergency protection: {e}")

    async def pre_breakout_filter(self, symbol, mid_price: float) -> bool:

        try:
            async with self.fetch_semaphore:
                result = await self.data_fetcher.fetch_ohlcv_data(symbol, "15m")
            if not result:
                logger.info(f"{symbol} | REJECTED | No OHLCV data returned")
                return False
            _, _, ohlcv = result
            if not ohlcv or len(ohlcv) < 40:
                logger.info(f"{symbol} | REJECTED | Insufficient candles: {len(ohlcv) if ohlcv else 0}")
                return False
            
            rows = [{"open": float(r[1]), "high": float(r[2]), "low": float(r[3]), 
                    "close": float(r[4]), "volume": float(r[5])} for r in ohlcv if len(r) >= 6]
            df = pd.DataFrame(rows)
            if len(df) < 40:
                logger.info(f"{symbol} | REJECTED | DataFrame too small: {len(df)}")
                return False
            
            # Use last COMPLETED candle (df.iloc[-2]), not the current forming one (df.iloc[-1])
            last_completed = df.iloc[-2]
            
            if last_completed["close"] > mid_price:
                logger.info(f"{symbol} | PASSED | Close ${last_completed['close']:.6f} > Resistance ${mid_price:.6f}")
                return True

            logger.info(f"{symbol} | REJECTED | Close ${last_completed['close']:.6f} <= Resistance ${mid_price:.6f}")
            return False

        except Exception as e:
            print(f"❌ Filter error for {symbol}: {e}")
            traceback.print_exc()
            return False        

    # async def _process_symbol_for_breakout(self, api, breakout_detector, ticker_data):
    #     """Handle breakout checks in parallel for a single symbol."""
        
    #     symbol = ticker_data['symbol']
    #     current_price = ticker_data['price']

    #     if symbol not in self.symbol_name:
    #         return False
    #     if symbol in self.trade_executor.paper_logger.active_trades or symbol in self.monitoring_tasks:
    #         return False

    #     if symbol not in self.zone_cache:
    #         await self._load_zones(symbol)
    #     if symbol not in self.zone_cache:
    #         return False

    #     zones = self.zone_cache[symbol]["zones"]
    #     nearest_zone = None
    #     min_distance = float('inf')
    #     for zone in zones:
    #         mid_price = zone['level']
    #         # Check if price is ABOVE resistance (just broke out)
    #         # distance_pct > 0 means price has broken above resistance level
    #         distance_pct = ((current_price - mid_price) / mid_price) * 100
    #         if 0 < distance_pct <= 4 and distance_pct < min_distance:
    #             nearest_zone = zone
    #             min_distance = distance_pct

    #     if not nearest_zone:
    #         return False

    #     # Run filter (bounded concurrency)
    #     async with self.scan_semaphore:
    #         passed = await self.pre_breakout_filter(symbol,nearest_zone['level'])

    #     if not passed:
    #         return False

    #     print(f"\n{'='*60}")
    #     print(f"🎯 QUALITY BREAKOUT: {symbol}")
    #     print(f"   Current: ${current_price:.6f}")
    #     print(f"   Resistance: ${nearest_zone['level']:.6f}")
    #     print(f"   Distance: {min_distance:.2f}%")
    #     print(f"{'='*60}\n")

    #     task = asyncio.create_task(
    #         self._monitor_breakout(
    #             api,
    #             breakout_detector,
    #             symbol,
    #             nearest_zone['level'],
    #             nearest_zone['lower'],
    #             nearest_zone['upper']
    #         )
    #     )
    #     self.monitoring_tasks[symbol] = task
    #     return True

    async def continuous_zone_monitor(self, analysis: dict, breakout_detector):
        """
        Monitor a single analysis for breakout opportunity.
        When price is within ±5% of resistance, start breakout detection.
        """
        retry_count = 0
        max_retries = 5
        symbol = analysis['symbol']
        
        while retry_count < max_retries:
            try:
                while True:
                    if not any(a['symbol'] == symbol for a in self.analysis_list):
                        print(f"🗑️ {symbol}: Analysis deleted, stopping monitor")
                        return False
                    
                    try:
                        async with api_data() as api:
                            ticker = await api.get_tickers(symbol)
                            
                            if not ticker:
                                print(f"❌ Failed to fetch price for {symbol}, retrying...")
                                await asyncio.sleep(10)
                                continue
                            
                            current_price = float(ticker['price'])
                            resistance = float(analysis['resistance'])
                            distance_pct = ((current_price - resistance) / resistance) * 100
                            
                            if -5 <= distance_pct <= 5:
                                # Open a fresh api session for the breakout monitor
                                async with api_data() as breakout_api:
                                    await self._monitor_breakout(
                                        breakout_api,
                                        breakout_detector,
                                        symbol,
                                        resistance,
                                        float(analysis['tp']),
                                        float(analysis['sl'])
                                    )
                                return True
                            
                            print(f"📊 {symbol}: Distance {distance_pct:.1f}% from resistance, waiting...")
                        
                        await asyncio.sleep(10)
                        
                    except Exception as e:
                        print(f"❌ Scan cycle error: {e}")
                        traceback.print_exc()
                        await asyncio.sleep(60)
           
            except Exception as e:
                retry_count += 1
                print(f"❌ Critical error ({retry_count}/{max_retries}): {e}")
                traceback.print_exc()
                if retry_count >= max_retries:
                    break
                await asyncio.sleep(min(60 * (2 ** retry_count), 300))
        
        print("⛔ Monitor exited")
    
    async def symbol_list(self):
        try:
            async with api_data() as api:
                data = await api.fetch_top_symbol()
                [self.mexc_symbol_list.append(s['symbol']) for s in data]
            return True
        except Exception as e:
            print(f"❌ Error fetching symbol list: {e}")
            return []
        
    async def future_symbol_list(self):
        try:
            async with api_data() as api:
                   data = await api.fetch_future_symbol()
                   [self.mexc_future_list.append(s) for s in data]
            return True    

        except Exception as e:
            print(f"❌ Error fetching future symbol list: {e}")
            return []
        
    async def check_update(self):
        try:
            is_valid_breakout = valid_breakout()
            # Share the same paper_logger so all trades are tracked in one place
            is_valid_breakout.paper_logger = self.trade_executor.paper_logger
            is_valid_breakout.initialized = True
            print("🚀 Starting Balanced Scanner...")
                
            while True:
                print("🔄 Checking for updates...")   
                if len(self.analysis_list) > 0:
                    for analysis in self.analysis_list[:]:
                        symbol = analysis['symbol']
                        if symbol in self.monitoring_tasks or symbol in self.trade_executor.paper_logger.active_trades or symbol not in self.mexc_symbol_list:
                            continue
                        
                        task = asyncio.create_task(self.continuous_zone_monitor(analysis, is_valid_breakout))
                        self.monitoring_tasks[symbol] = task
                        
                await asyncio.sleep(10)    
        except Exception as e:
            print(f"❌ Update check error: {e}")
            traceback.print_exc()

    async def _monitor_breakout(self, api, breakout_detector, symbol, mid_price, tp,sl):
        try:
            await breakout_detector.is_breakout(api, symbol, mid_price, tp, sl)
        except asyncio.CancelledError:
            print(f"🛑 {symbol} monitoring cancelled")
        except Exception as e:
            print(f"❌ {symbol} monitor error: {e}")
        finally:
            if symbol in self.monitoring_tasks:
                del self.monitoring_tasks[symbol]
            # Remove from analysis list after trade is placed
            self.analysis_list = [a for a in self.analysis_list if a['symbol'] != symbol]

    # def _get_csv_last_timestamp(self, csv_path):
    #     try:
    #         df = pd.read_csv(csv_path)
    #         return int(pd.to_datetime(df.iloc[-1]['close_time']).timestamp() * 1000) if not df.empty else None
    #     except:
    #         return None
    
    # async def _update_ohlcv(self, symbol, timeframe):
    #     csv_path = f"data/{symbol}/{timeframe}_ohlcv_data.csv"
    #     if not os.path.exists(csv_path):
    #         return False
    #     try:
    #         last_timestamp = self._get_csv_last_timestamp(csv_path)
    #         if not last_timestamp:
    #             return False
    #         async with self.ohlcv_semaphore:
    #             start_ms = last_timestamp
    #             start_dt = datetime.fromtimestamp(start_ms / 1000) + timedelta(milliseconds=1)
    #             result = await self.data_fetcher.fetch_ohlcv_data(
    #                 symbol,
    #                 interval = timeframe,
    #                 start_date=start_dt,
    #                 end_date=None
    #             )
    #         if not result or len(result) < 3:
    #             return False
    #         _, _, new_ohlcv = result
    #         if not new_ohlcv:
    #             return True
    #         new_rows = [{"symbol": symbol, "timeframe": timeframe, "open_time": r[0], "close_time": r[6] if len(r)>6 else None,
    #                     "open": float(r[1]), "high": float(r[2]), "low": float(r[3]), "close": float(r[4]), "volume": float(r[5]),
    #                     "quote_volume": float(r[7]) if len(r)>7 else None} for r in new_ohlcv if len(r)>=6]
    #         new_df = pd.DataFrame(new_rows)
    #         new_df["open_time"] = pd.to_datetime(new_df["open_time"], unit='ms')
    #         new_df["close_time"] = pd.to_datetime(new_df["close_time"], unit='ms')
    #         existing_df = pd.read_csv(csv_path)
    #         existing_df["open_time"] = pd.to_datetime(existing_df["open_time"])
    #         existing_df["close_time"] = pd.to_datetime(existing_df["close_time"])
    #         combined_df = pd.concat([existing_df, new_df], ignore_index=True).drop_duplicates(subset=['open_time'], keep='last').sort_values('open_time')
    #         async with self.file_lock:
    #             combined_df.to_csv(csv_path, index=False)
    #         return True
    #     except:
    #         return False
    
    async def _fetch_and_save_ohlcv(self, symbol, timeframes, force_full_fetch=False):
        folder = f"data/{symbol}"
        data_exists = os.path.exists(folder) and all(os.path.exists(f"{folder}/{tf}_ohlcv_data.csv") for tf in timeframes)
        if data_exists and not force_full_fetch:
            await asyncio.gather(*[self._update_ohlcv(symbol, tf) for tf in timeframes])
            return True
        try:
            async def fetch_tf(tf):
                async with self.ohlcv_semaphore:
                    return await self.data_fetcher.fetch_ohlcv_data(symbol, tf)

            results = await asyncio.gather(*[fetch_tf(tf) for tf in timeframes])
            for ohlcv_symbol, tf, ohlcv in results:
                if not ohlcv:
                    continue
                rows = [{"symbol": symbol, "timeframe": tf, "open_time": r[0], "close_time": r[6] if len(r)>6 else None,
                        "open": float(r[1]), "high": float(r[2]), "low": float(r[3]), "close": float(r[4]), "volume": float(r[5]),
                        "quote_volume": float(r[7]) if len(r)>7 else None} for r in ohlcv if len(r)>=6]
                df = pd.DataFrame(rows)
                if df.empty:
                    continue
                df["open_time"] = pd.to_datetime(df["open_time"], unit='ms')
                df["close_time"] = pd.to_datetime(df["close_time"], unit='ms')
                os.makedirs(folder, exist_ok=True)
                df.to_csv(f"{folder}/{tf}_ohlcv_data.csv", index=False)
            return True
        except:
            return False
    
    # async def _detect_and_save_zones(self, symbol):
    #     try:
    #         folder = f"data/{symbol}"
    #         csv_path = f'{folder}/15m_ohlcv_data.csv'
    #         if not os.path.exists(csv_path):
    #             return False
    #         df = pd.read_csv(csv_path)
    #         if df.empty:
    #             return False
    #         # Pass DataFrame directly to zone detector
    #         zone = await self.zone_detector.detect_resistance_zones(df, tf_name="15m")
    #         if not zone:
    #             return False
    #         # Wrap single zone in a list for consistency
    #         zones = [zone]
    #         zone_data = {symbol: {"zones": zones, "timestamp": int(time.time()*1000), "generated_at": datetime.utcnow().isoformat()}}
    #         os.makedirs("zones_symbol", exist_ok=True)
    #         async with self.file_lock:
    #             with open(f"zones_symbol/{symbol}_zones.json", "w") as f:
    #                 json.dump(zone_data, f, indent=2)
    #         self.zone_cache[symbol] = {"zones": zones, "timestamp": int(time.time()*1000)}
    #         return True
    #     except Exception as e:
    #         print(f"❌ Zone detection error for {symbol}: {e}")
    #         return False
    
    async def initialize_data_and_zones(self):
        print("🔄 Starting initialization...")
        print(f"💰 Initial balance: ${self.initial_balance:.2f}")
        coins = await self.get_top_marketcaps()
        with open("Marketcap_data.json", "w") as f:
            json.dump(coins, f, indent=2)
        timeframes = ["15m"]
        symbols_name = await self.fetch_symbols()
        for cg_coin in coins:
            cg_symbol = cg_coin["symbol"]
            exchange_symbol = f"{cg_symbol}USDT"
            if exchange_symbol not in symbols_name or cg_symbol.upper() in ["USDT","USDC","BUSD","DAI","TUSD","PYUSD"]:
                continue
            data_exists = os.path.exists(f'data/{exchange_symbol}')
            if await self._fetch_and_save_ohlcv(exchange_symbol, timeframes, force_full_fetch=not data_exists):
                self.symbol_name.append(exchange_symbol)
                await self._detect_and_save_zones(exchange_symbol)
            await asyncio.sleep(0.05)
        print(f"✅ Init complete: {len(self.symbol_name)} symbols")
    
    # async def _load_zones(self, symbol):
    #     zone_file = f"zones_symbol/{symbol}_zones.json"
    #     if os.path.exists(zone_file):
    #         try:
    #             with open(zone_file, 'r') as f:
    #                 zone_data = json.load(f)
    #                 self.zone_cache[symbol] = {"zones": zone_data[symbol]["zones"], "timestamp": zone_data[symbol].get("timestamp", 0)}
    #                 return True
    #         except:
    #             pass
    #     return False
    
    # async def periodic_zone_updater(self, update_interval=3600):
    #     await asyncio.sleep(300)
    #     while True:
    #         print("\n🔄 Periodic update...")
    #         for symbol in self.symbol_name:
    #             if symbol not in self.monitoring_tasks:
    #                 await self._fetch_and_save_ohlcv(symbol, ["15m"])
    #                 await self._detect_and_save_zones(symbol)
    #                 await asyncio.sleep(2)
    #         await asyncio.sleep(update_interval)
    
    # async def get_top_marketcaps(self):
    #     async with api_data() as api:
    #         api.semaphore = asyncio.Semaphore(15)
    #         async def fetch_page(page):
    #             async with api.semaphore:
    #                 return await api.get_top_marketcap(page, limit=250) or []
    #         results = await asyncio.gather(*[fetch_page(p) for p in range(1, 11)])
    #         cleaned = []
    #         for data in results:
    #             for c in data:
    #                 mc, chg, vol = c.get("market_cap"), c.get("price_change_percentage_24h"), c.get("total_volume")
    #                 if mc and 7_000_000<=mc<=800_000_000 and chg and chg>0 and vol and vol>200_000:
    #                     cleaned.append({"rank": c.get("market_cap_rank"), "symbol": c.get("symbol","").upper(), "name": c.get("name"),
    #                                    "price": c.get("current_price"), "market_cap": mc, "volume_24h": vol, "change_24h": chg})
    #         cleaned.sort(key=lambda x: (x["rank"] is None, x["rank"]))
    #         return cleaned
    
    # async def fetch_symbols(self):
    #     async with api_data() as api:
    #         data = await api.fetch_top_symbol()
    #         return [s['symbol'] for s in data]

    async def cleanup_stale_trades(self):
        """Close trades that are stuck in active_trades for too long."""

        while True:
            await asyncio.sleep(300)  # every 5 minutes

            try:
                current_time = time.time()
                stale_threshold = 3600  # 1 hour max age
                stale_symbols = []

                # Identify stale trades — use list() to avoid RuntimeError on dict change
                for symbol, trade in list(self.trade_executor.paper_logger.active_trades.items()):
                    entry_ts = datetime.strptime(trade["entry_time"], "%Y-%m-%d %H:%M:%S").timestamp()
                    age = current_time - entry_ts

                    if age > stale_threshold:
                        print(f"⚠️ Stale trade: {symbol} (age: {age/60:.1f} mins)")
                        stale_symbols.append(symbol)

                # Process stale trades
                for symbol in stale_symbols:

                    trade = self.trade_executor.paper_logger.active_trades.get(symbol)
                    if not trade:
                        continue

                    entry_price = trade.get("entry_price")

                    # 1️⃣ Fetch CURRENT PRICE
                    try:
                        async with api_data() as api:
                            ticker = await api.get_tickers(symbol)
                            if not ticker:
                                print(f"❌ Failed to fetch ticker for {symbol}, skipping")
                                continue

                            current_price = float(ticker["price"])

                    except Exception as e:
                        print(f"❌ Error fetching price for {symbol}: {e}")
                        continue

                    # 2️⃣ Calculate PNL % before closing
                    profit_pct = ((current_price - entry_price) / entry_price) * 100

                    print(f"🧹 AUTO-CLOSING stale trade {symbol}")
                    print(f"   Entry: {entry_price}  →  Exit: {current_price}")
                    print(f"   PnL: {profit_pct:+.2f}%")

                    # 3️⃣ Log exit in CSV & update balance
                    try:
                        self.trade_executor.paper_logger.log_exit(
                            symbol=symbol,
                            exit_price=current_price,
                            exit_reason=f"STALE TRADE AUTO-CLOSE ({profit_pct:+.2f}%)"
                        )
                    except Exception as e:
                        print(f"❌ Error logging exit for {symbol}: {e}")

                    print(f"🧹 Completed stale-trade cleanup for {symbol}\n")

            except Exception as e:
                print(f"❌ Stale-trade cleanup error: {e}")


    async def reconcile_positions(self):
        """Verify that position manager and active_trades stay in sync."""

        while True:
            await asyncio.sleep(600)  # every 10 minutes

            try:
                print("\n🔍 Reconciling positions...")

                pm = self.trade_executor.position_manager

                pm_symbols = set(pm.get_active_symbols())
                active_symbols = set(self.trade_executor.paper_logger.active_trades.keys())

                # Differences
                only_in_pm = pm_symbols - active_symbols
                only_in_monitor = active_symbols - pm_symbols

                if only_in_pm:
                    print(f"⚠️ Orphan PM positions detected: {only_in_pm}")

                    for symbol in only_in_pm:
                        slot_id = pm.get_slot_id(symbol)

                        if slot_id is None:
                            continue
                        
                        print(f"🧹 Cleaning orphan PM trade: {symbol}")

                        # Close + log exit at market price
                        try:
                            async with api_data() as api:
                                tick = await api.get_tickers(symbol)
                                if tick:
                                    exit_price = float(tick["price"])
                                else:
                                    exit_price = 0  # fallback

                            # Log exit using paper trade logger
                            self.trade_executor.paper_logger.log_exit(
                                symbol=symbol,
                                exit_price=exit_price,
                                exit_reason="RECONCILE: Orphan PM position"
                            )

                            pm.close_slot(slot_id)

                        except Exception as e:
                            print(f"❌ Error closing orphan PM trade for {symbol}: {e}")

                if only_in_monitor:
                    print(f"⚠️ Orphan monitoring entries: {only_in_monitor}")

                    for symbol in only_in_monitor:
                        print(f"🧹 Removing orphan ACTIVE TRADE entry: {symbol}")
                        self.trade_executor.paper_logger.active_trades.pop(symbol, None)

                print("✅ Reconciliation complete")

            except Exception as e:
                print(f"❌ Error in reconciliation: {e}")

    """
    
    async def upt_symbol_list(self, update_interval: int = 43200):
        ""Periodically refresh symbol list and zones (default: every 24h)""
        # Wait once before first refresh
        await asyncio.sleep(update_interval)
        
        while True:
            print("🔄 Refreshing symbol list and zones (periodic)...")
            
            try:
                coins = await self.get_top_marketcaps()
                
                with open("Marketcap_data.json", "w") as f:
                    json.dump(coins, f, indent=2)
                
                timeframes = ["15m"]
                symbols_name = await self.fetch_symbols()
                
                print(f"Fetched: {len(coins)} coins")
                
                for cg_coin in coins:
                    cg_symbol = cg_coin["symbol"]
                    exchange_symbol = f"{cg_symbol}USDT"
                    
                    if exchange_symbol not in symbols_name:
                        continue
                    
                    if cg_symbol.upper() in ["USDT", "USDC", "BUSD", "DAI", "TUSD", "PYUSD"]:
                        continue
                    
                    data_exists = os.path.exists(f"data/{exchange_symbol}")
                    
                    if data_exists:
                        print(f"✅ Data exists for {exchange_symbol}, will update in background")
                    else:
                        print(f"📊 Fetching initial data for {exchange_symbol}")
                    
                    success = await self._fetch_and_save_ohlcv(
                        exchange_symbol,
                        timeframes,
                        force_full_fetch=not data_exists
                    )
                    
                    if not success:
                        continue
                    
                    if exchange_symbol not in self.symbol_name:
                        self.symbol_name.append(exchange_symbol)
                    
                    await self._detect_and_save_zones(exchange_symbol)
                    await asyncio.sleep(0.05)  # Rate limiting
                
                print(f"✅ Symbol refresh complete: {len(self.symbol_name)} symbols ready")
            
            except Exception as e:
                print(f"❌ Error in upt_symbol_list: {e}")
                traceback.print_exc()
            
            await asyncio.sleep(update_interval)
            
    """

    async def get_symbol_price(self, symbol: str):
        """Return the current market price for a symbol."""
        try:
            async with api_data() as api:
                tick = await api.get_tickers(symbol)
            if tick and 'price' in tick:
                return float(tick['price'])
        except Exception as e:
            print(f"❌ Error fetching price for {symbol}: {e}")
        return None

    async def get_active_trades(self):
        try:
            
            active = self.trade_executor.paper_logger.active_trades
            if not active:
                return []

            result = []
            for symbol, trade in active.items():
                entry_price = float(trade['entry_price'])
                current_price = entry_price
                trade_mode = trade.get('trade_mode', 'spot')
                leverage = trade.get('leverage', 1)
                position_side = trade.get('position_side', 'long')
                is_future = trade_mode == 'future'

                try:
                    async with api_data() as api:
                        tick = await api.get_tickers(symbol)
                    if tick:
                        current_price = float(tick['price'])
                except Exception as e:
                    print(f"❌ Error fetching current price for {symbol} in active trades {e}")

                # Calculate P&L based on trade mode
                if is_future:
                    if position_side == 'short':
                        raw_pct = ((entry_price - current_price) / entry_price) * 100
                    else:
                        raw_pct = ((current_price - entry_price) / entry_price) * 100
                    current_pct = raw_pct * leverage
                else:
                    current_pct = ((current_price - entry_price) / entry_price) * 100

                margin = float(trade.get('position_size', entry_price * float(trade['quantity'])))
                liq_price = None
                if is_future:
                    if position_side == 'long':
                        liq_price = entry_price * (1 - 1/leverage)
                    else:
                        liq_price = entry_price * (1 + 1/leverage)

                result.append({
                    "symbol": symbol,
                    "buy_price": f"${entry_price:.6f}",
                    "current_price": f"${current_price:.6f}",
                    "profit_pct": f"{current_pct:+.2f}%",
                    "slot_id": int(trade['slot_id']),
                    "quantity": float(trade['quantity']),
                    "position_size": f"${margin:.2f}",
                    "trade_mode": trade_mode,
                    "leverage": leverage,
                    "position_side": position_side,
                    "effective_capital": f"${margin * leverage:.2f}" if is_future else None,
                    "liq_price": f"${liq_price:.6f}" if liq_price else None
                })

            return result
        except Exception as e:
            print(f"❌ Error getting active trades: {e}")
            return []

    def get_closed_trades(self):
        try:
            df = pd.read_csv("paper_trades.csv")
        except FileNotFoundError:
            return []

        closed_trades = df[df['status'] == 'CLOSED']
        if closed_trades.empty:
            return []

        result = []
        for _, row in closed_trades.iterrows():
            trade_mode = str(row.get('trade_mode', 'spot')) if pd.notna(row.get('trade_mode')) else 'spot'
            leverage = int(row.get('leverage', 1)) if pd.notna(row.get('leverage')) else 1
            position_side = str(row.get('position_side', 'long')) if pd.notna(row.get('position_side')) else 'long'
            result.append({
                "symbol": row['symbol'],
                "buy_price": f"${float(row['entry_price']):.6f}",
                "sell_price": f"${float(row['price']):.6f}",
                "profit_pct": f"{float(row['profit_pct']):+.2f}%",
                "timestamp": row['timestamp'],
                "slot_id": int(row['slot_id']),
                "quantity": float(row['quantity']),
                "trade_mode": trade_mode,
                "leverage": leverage,
                "position_side": position_side
            })

        return result
    
    async def _wait_and_fill_order(self, order_id, symbol, buy_price, amount, tp, sl, trade_mode='spot', leverage=1, position_side='long', initial_price=None):
        """Background task: wait for price to reach limit buy_price, then execute trade."""
        try:
            is_short = (trade_mode == 'future' and position_side == 'short')

            # Determine fill direction based on where limit price is relative to
            # the market price at order creation time.
            #   limit_is_below = True  →  price must DROP to limit  (standard limit buy)
            #   limit_is_below = False →  price must RISE to limit  (stop-buy / short entry)
            if initial_price is not None:
                limit_is_below = buy_price < initial_price
            else:
                limit_is_below = not is_short  # fallback

            while True:
                # Check if order was cancelled
                order = next((o for o in self.open_orders if o['order_id'] == order_id), None)
                if not order or order['status'] == 'cancelled':
                    print(f"⛔ Open order cancelled: {symbol}")
                    self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]
                    return

                async with api_data() as api:
                    tick = await api.get_tickers(symbol)
                if not tick:
                    await asyncio.sleep(5)
                    continue
                current_price = float(tick["price"])
                order['current_price'] = f"${current_price:.6f}"

                # Fill when price crosses the limit level:
                #   limit below initial price → fill when price drops to it
                #   limit above initial price → fill when price rises to it
                if limit_is_below:
                    filled = current_price <= buy_price
                else:
                    filled = current_price >= buy_price

                if filled:
                    print(f"✅ Limit order filled: {symbol} @ ${buy_price:.6f} (market was ${current_price:.6f})")
                    order['status'] = 'filled'
                    await self._execute_trade(symbol, buy_price, amount, tp, sl, trade_mode, leverage, position_side)
                    self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]
                    return

                await asyncio.sleep(5)
        except Exception as e:
            print(f"❌ Error in open order monitor for {symbol}: {e}")
            self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]

    async def _execute_trade(self, symbol, buy_price, amount, tp, sl, trade_mode='spot', leverage=1, position_side='long'):
        """Shared logic to execute a trade after price is confirmed."""
        try:
            for item in self.analysis_list:
                if symbol == item['symbol']:
                    self.analysis_list.remove(item)

            if symbol in self.trade_executor.paper_logger.active_trades:
                print(f"⚠️ Active trade already exists for {symbol}, skipping")
                return {"success": False, "error": "Active trade already exists for this symbol"}

            if not self.trade_executor.paper_logger.can_enter_trade():
                print(f"⚠️ No free slots for {symbol}, skipping")
                return {"success": False, "error": "No free trading slots available"}

            used_slots = {t['slot_id'] for t in self.trade_executor.paper_logger.active_trades.values()}
            slot_id = next((i for i in range(self.trade_executor.paper_logger.max_slots) if i not in used_slots), None)
            if slot_id is None:
                print(f"⚠️ No free slots for {symbol}, skipping")
                return {"success": False, "error": "No free trading slots available"}

            quantity = self.trade_executor.paper_logger.log_entry(
                symbol, slot_id, buy_price, custom_amount=amount,
                trade_mode=trade_mode, leverage=leverage, position_side=position_side,
                tp=tp, sl=sl
            )
            if quantity is None:
                print(f"⚠️ Failed to log entry for {symbol}")
                return {"success": False, "error": "Failed to log trade entry (cooldown or insufficient balance)"}

            mode_label = f"FUTURE {position_side.upper()} {leverage}x" if trade_mode == 'future' else "SPOT"
            print(f"📈 {mode_label} Trade placed: {symbol} | Buy: ${buy_price:.6f} | TP: ${tp:.6f} | SL: ${sl:.6f}")

            async def _run_trailing():
                try:
                    async with api_data() as api:
                        breakout = valid_breakout()
                        await breakout.setup(api)
                        breakout.paper_logger = self.trade_executor.paper_logger
                        await breakout.trailing_sl_tp_monitor(
                            api, symbol, slot_id, buy_price, buy_price, quantity, tp, sl,
                            trade_mode=trade_mode, leverage=leverage, position_side=position_side
                        )
                except Exception as e:
                    print(f"❌ Trailing monitor error for {symbol}: {e}")

            asyncio.create_task(_run_trailing())
            return {"success": True}
        except Exception as e:
            print(f"❌ Execute trade error for {symbol}: {e}")
            return {"success": False, "error": str(e)}

    async def place_trade(self, trade_data):
        try:
            symbol = trade_data['symbol']
            trade_mode = trade_data.get('tradeMode', 'spot')
            leverage = int(trade_data.get('leverage', 1))
            position_side = trade_data.get('positionSide', 'long')
            
            if trade_mode == 'future':
                if symbol not in self.mexc_future_list:
                   return {"success": False, "error": "Symbol not available for futures trading"}
            else:   
                if symbol not in self.mexc_symbol_list:
                    return {"success": False, "error": "Symbol not available for trading"}
            order_type = trade_data.get('orderType', 'market')
            amount_type = trade_data.get('amountType', 'usdt')

            # Validate numeric fields before converting
            try:
                amount_raw = float(trade_data['amount'])
            except (ValueError, TypeError):
                return {"success": False, "error": f"Amount must be a number, got: '{trade_data['amount']}'"}
            try:
                tp = float(trade_data['tp'])
            except (ValueError, TypeError):
                return {"success": False, "error": f"TP must be a number, got: '{trade_data['tp']}'"}
            try:
                sl = float(trade_data['sl'])
            except (ValueError, TypeError):
                return {"success": False, "error": f"SL must be a number, got: '{trade_data['sl']}'"}

            if amount_raw <= 0:
                return {"success": False, "error": "Amount must be greater than 0"}
            if tp <= 0:
                return {"success": False, "error": "TP must be greater than 0"}
            if sl <= 0:
                return {"success": False, "error": "SL must be greater than 0"}

            if amount_type == 'qty':
                async with api_data() as api:
                    tick = await api.get_tickers(symbol)
                if not tick:
                    return {"success": False, "error": "Failed to fetch current price for quantity conversion"}
                current_price = float(tick["price"])
                amount = amount_raw * current_price  
            else:
                amount = amount_raw

            # Validate slot availability
            free_slots = self.trade_executor.paper_logger.get_free_slots()
            if free_slots <= 0:
                return {"success": False, "error": f"No free trading slots (all {self.trade_executor.paper_logger.max_slots} in use)"}

            # Validate amount against per-slot limit
            slot_value = self.trade_executor.paper_logger.slot_value
            allocated = sum(t['position_size'] for t in self.trade_executor.paper_logger.active_trades.values())
            available_balance = self.trade_executor.paper_logger.current_balance - allocated
            max_per_trade = min(slot_value, available_balance)
            if amount > max_per_trade:
                return {"success": False, "error": f"Amount ${amount:.2f} exceeds per-trade limit ${max_per_trade:.2f} (Balance: ${self.trade_executor.paper_logger.current_balance:.2f}, Per-slot: ${slot_value:.2f}, {free_slots} slots free)"}

            async with api_data() as api:
                tick = await api.get_tickers(symbol)
            if not tick:
                return {"success": False, "error": "Failed to fetch current price"}

            if order_type == 'limit':
                if not trade_data.get('buy_price'):
                    return {"success": False, "error": "Buy price required for limit order"}
                limit_price = float(trade_data['buy_price'])
                current_price = float(tick["price"])
                distance_pct = ((limit_price - current_price) / current_price) * 100
                if abs(distance_pct) > 50:
                    return {"success": False, "error": f"Limit price must be within 50% of current price (distance: {distance_pct:+.1f}%)"}

                # Validate SL/TP direction against limit price
                if trade_mode == 'future' and position_side == 'short':
                    if sl <= limit_price:
                        return {"success": False, "error": f"SHORT: SL (${sl:.6f}) must be ABOVE limit price (${limit_price:.6f})"}
                    if tp >= limit_price:
                        return {"success": False, "error": f"SHORT: TP (${tp:.6f}) must be BELOW limit price (${limit_price:.6f})"}
                else:
                    if sl >= limit_price:
                        return {"success": False, "error": f"SL (${sl:.6f}) must be BELOW limit price (${limit_price:.6f})"}
                    if tp <= limit_price:
                        return {"success": False, "error": f"TP (${tp:.6f}) must be ABOVE limit price (${limit_price:.6f})"}

                # Check for duplicate open order
                if any(o['symbol'] == symbol and o['status'] == 'open' for o in self.open_orders):
                    return {"success": False, "error": "Open order already exists for this symbol"}

                # Create open order and run in background
                self.open_order_counter += 1
                order_id = self.open_order_counter
                order = {
                    'order_id': order_id,
                    'symbol': symbol,
                    'buy_price': f"${limit_price:.6f}",
                    'current_price': f"${current_price:.6f}",
                    'amount': amount,
                    'tp': tp,
                    'sl': sl,
                    'trade_mode': trade_mode,
                    'leverage': leverage,
                    'position_side': position_side,
                    'status': 'open',
                    'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                }
                self.open_orders.append(order)
                asyncio.create_task(self._wait_and_fill_order(
                    order_id, symbol, limit_price, amount, tp, sl,
                    trade_mode, leverage, position_side, current_price
                ))

                return {"success": True, "message": f"Limit order placed: {symbol} @ ${limit_price:.6f} (waiting to fill)"}
            else:
                buy_price = float(tick["price"])

                # Validate SL/TP direction
                if trade_mode == 'future' and position_side == 'short':
                    if sl <= buy_price:
                        return {"success": False, "error": f"SHORT: SL (${sl:.6f}) must be ABOVE entry price (${buy_price:.6f})"}
                    if tp >= buy_price:
                        return {"success": False, "error": f"SHORT: TP (${tp:.6f}) must be BELOW entry price (${buy_price:.6f})"}
                else:
                    if sl >= buy_price:
                        return {"success": False, "error": f"SL (${sl:.6f}) must be BELOW entry price (${buy_price:.6f})"}
                    if tp <= buy_price:
                        return {"success": False, "error": f"TP (${tp:.6f}) must be ABOVE entry price (${buy_price:.6f})"}

                if symbol in self.trade_executor.paper_logger.active_trades:
                    return {"success": False, "error": "Active trade already exists for this symbol"}

                result = await self._execute_trade(symbol, buy_price, amount, tp, sl, trade_mode, leverage, position_side)
                if result and not result.get("success"):
                    return result
                return {"success": True, "message": f"Trade placed: {symbol} @ ${buy_price:.6f}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_open_orders(self):
        return [o for o in self.open_orders if o['status'] == 'open']

    def cancel_open_order(self, order_id):
        for order in self.open_orders:
            if order['order_id'] == order_id and order['status'] == 'open':
                order['status'] = 'cancelled'
                return True
        return False

    def edit_open_order(self, order_id, new_data):
        """Edit an open order's buy_price, tp, sl."""
        for order in self.open_orders:
            if order['order_id'] == order_id and order['status'] == 'open':
                if 'buy_price' in new_data:
                    new_bp = float(new_data['buy_price'])
                    order['buy_price'] = f"${new_bp:.6f}"
                if 'tp' in new_data:
                    order['tp'] = float(new_data['tp'])
                if 'sl' in new_data:
                    order['sl'] = float(new_data['sl'])
                print(f"✏️ Open order {order_id} ({order['symbol']}) edited: BP={order['buy_price']} TP={order['tp']} SL={order['sl']}")
                return True
        return False

    async def check_futures_symbol(self, symbol):
        """Check if a symbol exists and return max leverage info."""
        try:
            symbol = symbol.upper().strip()
            # First check if symbol exists in MEXC spot list
            if symbol not in self.mexc_symbol_list:
                return {"success": False, "error": f"{symbol} not found on exchange"}

            # Try to get futures contract detail for leverage info
            try:
                async with api_data() as api:
                    detail = await api.get_futures_detail(symbol)
                    if detail and detail.get('max_leverage'):
                        return {
                            "success": True,
                            "symbol": symbol,
                            "max_leverage": detail['max_leverage']
                        }
            except Exception as e:
                print(f"Futures detail lookup failed for {symbol}: {e}")

            # Fallback: symbol exists on spot, return default max leverage
            return {
                "success": True,
                "symbol": symbol,
                "max_leverage": 200
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
        
    async def close_trade(self, trade_data):
        try:
            symbol = trade_data['symbol']
            order_type = trade_data['orderType']
            sell_price = trade_data.get('sellPrice')

            if symbol not in self.trade_executor.paper_logger.active_trades:
                return {"success": False, "error": "No active trade found for this symbol"}

            trade = self.trade_executor.paper_logger.active_trades[symbol]
            trade_mode = trade.get('trade_mode', 'spot')
            position_side = trade.get('position_side', 'long')
            is_short = (trade_mode == 'future' and position_side == 'short')

            if order_type == 'limit':
                if not sell_price:
                    return {"success": False, "error": "Sell price required for limit order"}
                target_price = float(sell_price)

                # Fetch current price to validate direction
                async with api_data() as api:
                    tick = await api.get_tickers(symbol)
                if not tick:
                    return {"success": False, "error": "Failed to fetch current price"}
                current_price = float(tick["price"])

                # Validate: for long/spot, sell price must be ABOVE current (sell higher)
                #           for short, sell price must be BELOW current (buy back cheaper)
                if is_short:
                    if target_price >= current_price:
                        return {"success": False, "error": f"SHORT close: sell price (${target_price:.6f}) must be BELOW current price (${current_price:.6f})"}
                else:
                    if target_price <= current_price:
                        return {"success": False, "error": f"Limit sell price (${target_price:.6f}) must be ABOVE current price (${current_price:.6f})"}

                # Check for duplicate pending close order
                if any(o['symbol'] == symbol and o['status'] == 'open' and o.get('order_type') == 'close' for o in self.open_orders):
                    return {"success": False, "error": "Pending close order already exists for this symbol"}

                # Create pending close order
                self.open_order_counter += 1
                order_id = self.open_order_counter
                order = {
                    'order_id': order_id,
                    'symbol': symbol,
                    'buy_price': f"${target_price:.6f}",
                    'current_price': f"${current_price:.6f}",
                    'amount': 0,
                    'tp': 0,
                    'sl': 0,
                    'trade_mode': trade_mode,
                    'leverage': trade.get('leverage', 1),
                    'position_side': position_side,
                    'status': 'open',
                    'order_type': 'close',
                    'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                }
                self.open_orders.append(order)
                asyncio.create_task(self._wait_and_fill_close_order(
                    order_id, symbol, target_price, is_short
                ))

                return {"success": True, "message": f"Limit close order placed: {symbol} @ ${target_price:.6f} (waiting for price)"}
            else:
                # Market order: fetch current price and close immediately
                async with api_data() as api:
                    tick = await api.get_tickers(symbol)
                    if not tick:
                        return {"success": False, "error": "Failed to fetch current price"}
                    exit_price = float(tick["price"])

                print(f"📉 Closing trade: {symbol} | Exit: ${exit_price:.6f} | Type: {order_type}")
                result = self.trade_executor.paper_logger.log_exit(symbol, exit_price, f"Manual {order_type}")
                if not result:
                    return {"success": False, "error": "Failed to close trade"}

                return {"success": True, "message": f"Trade closed: {symbol} @ ${exit_price:.6f}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _wait_and_fill_close_order(self, order_id, symbol, target_price, is_short):
        """Background task: wait for price to reach target, then close the trade."""
        try:
            while True:
                order = next((o for o in self.open_orders if o['order_id'] == order_id), None)
                if not order or order['status'] == 'cancelled':
                    print(f"⛔ Close order cancelled: {symbol}")
                    self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]
                    return

                # If the trade was already closed (by TP/SL or manually), cancel this order
                if symbol not in self.trade_executor.paper_logger.active_trades:
                    print(f"⛔ Trade already closed for {symbol}, removing close order")
                    self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]
                    return

                async with api_data() as api:
                    tick = await api.get_tickers(symbol)
                if not tick:
                    await asyncio.sleep(5)
                    continue
                current_price = float(tick["price"])
                order['current_price'] = f"${current_price:.6f}"

                # For long/spot: close when price rises TO or ABOVE target
                # For short: close when price drops TO or BELOW target
                if is_short:
                    filled = current_price <= target_price
                else:
                    filled = current_price >= target_price

                if filled:
                    print(f"✅ Limit close filled: {symbol} @ ${current_price:.6f} (target was ${target_price:.6f})")
                    order['status'] = 'filled'
                    self.trade_executor.paper_logger.log_exit(symbol, current_price, f"Limit close @ ${target_price:.6f}")
                    self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]
                    return

                await asyncio.sleep(5)
        except Exception as e:
            print(f"❌ Error in close order monitor for {symbol}: {e}")
            self.open_orders = [o for o in self.open_orders if o['order_id'] != order_id]

    def get_active_analysis(self):
        try:
            return self.analysis_list
        except Exception as e:
            return []
              
    def add_analysis(self, analysis_data):
        try:
            symbol_name = analysis_data['symbol']
            resistance = analysis_data['resistance']
            tp = analysis_data['tp']
            sl = analysis_data['sl']
            
            # Check if symbol already in analysis list
            if symbol_name not in self.mexc_symbol_list:
                return False
            
            for item in self.analysis_list:
                if item['symbol'] == symbol_name:
                    return False
            
            self.analysis_counter += 1
            self.analysis_list.append({
                "analysis_id": str(self.analysis_counter),
                "symbol": symbol_name,
                "resistance": resistance,
                "tp": tp,
                "sl": sl
            })
            
            # Also add to symbol_name for breakout scanning
            if symbol_name not in self.symbol_name:
                self.symbol_name.append(symbol_name)
            
            print(f"📊 Adding analysis for {symbol_name}")
            return True
        except Exception as e:
            print(f"❌ Error adding analysis: {e}")
            return False
        
    def delete_analysis(self, analysis_id):
        try:
            found = False
            for item in self.analysis_list:
                if item['analysis_id'] == analysis_id:
                    symbol = item['symbol']
                    self.analysis_list.remove(item)
                    print(f"🗑️ Deleted analysis {analysis_id} ({symbol})")
                    
                    # Cancel monitoring task if running
                    if symbol in self.monitoring_tasks:
                        task = self.monitoring_tasks[symbol]
                        task.cancel()
                        del self.monitoring_tasks[symbol]
                        print(f"🛑 Cancelled monitoring task for {symbol}")
                    
                    # Remove from symbol_name if no other analysis uses it
                    still_in_analysis = any(a['symbol'] == symbol for a in self.analysis_list)
                    if not still_in_analysis and symbol in self.symbol_name:
                        self.symbol_name.remove(symbol)
                    
                    found = True
                    break
            
            return found
        except Exception as e:
            print(f"❌ Error deleting analysis: {e}")
            return False

    async def restart_trailing_monitors(self):
        """Restart TP/SL trailing monitors for active trades loaded from CSV after server restart."""
        active = self.trade_executor.paper_logger.active_trades
        if not active:
            return

        print(f"\n🔄 Restarting TP/SL monitors for {len(active)} active trade(s)...")

        for symbol, trade in list(active.items()):
            entry_price = float(trade['entry_price'])
            quantity = float(trade['quantity'])
            slot_id = int(trade['slot_id'])
            trade_mode = trade.get('trade_mode', 'spot')
            leverage = trade.get('leverage', 1)
            position_side = trade.get('position_side', 'long')
            tp = trade.get('tp', None)
            sl = trade.get('sl', None)

            async def _run_trailing(sym=symbol, ep=entry_price, sid=slot_id, qty=quantity,
                                     _tp=tp, _sl=sl, _tm=trade_mode, _lv=leverage, _ps=position_side):
                try:
                    async with api_data() as api:
                        breakout = valid_breakout()
                        await breakout.setup(api)
                        breakout.paper_logger = self.trade_executor.paper_logger
                        await breakout.trailing_sl_tp_monitor(
                            api, sym, sid, ep, ep, qty, _tp, _sl,
                            trade_mode=_tm, leverage=_lv, position_side=_ps
                        )
                except Exception as e:
                    print(f"❌ Restarted trailing monitor error for {sym}: {e}")

            asyncio.create_task(_run_trailing())
            mode_label = f"FUTURE {position_side.upper()} {leverage}x" if trade_mode == 'future' else "SPOT"
            tp_str = f"${tp:.6f}" if tp else "None"
            sl_str = f"${sl:.6f}" if sl else "None"
            print(f"   ✅ {symbol} ({mode_label}) | TP: {tp_str} | SL: {sl_str}")

        print(f"🔄 All trailing monitors restarted.\n")


if __name__ == "__main__":
    import uvicorn
    from self_api import self_api

    async def main():
        bot = BreakoutMonitor()
        bot.trade_executor.paper_logger.ensure_background_tasks()
        update_list = await bot.symbol_list()
        update_future_list = await bot.future_symbol_list()

        # Restart TP/SL monitors for any active trades from previous session
        await bot.restart_trailing_monitors()

        # Start FastAPI server
        app = await self_api(bot)
        config = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info")
        server = uvicorn.Server(config)

        await asyncio.gather(
            server.serve(),
            bot.check_update(),
            start_telegram_bot(),
        )

    asyncio.run(main())