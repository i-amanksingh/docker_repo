import pandas as pd
import asyncio
import time
from paper_trading import PaperTradingLogger
import json
import os
from datetime import datetime

class valid_breakout:
    def __init__(self):
        self.paper_logger = PaperTradingLogger()
        self.initialized = False
        # Rate limiter
        self._rate_lock = asyncio.Lock()
        self._last_call_ts = 0.0
        self._min_interval = 0.10

    async def setup(self, api):
        """Initialize paper trading mode"""
        if not self.initialized:
            self.initialized = True
            print("✅ PAPER TRADING MODE ACTIVE\n")

    # Rate limit helpers
    def _is_rate_limit_error(self, e: Exception) -> bool:
        msg = str(e)
        return "429" in msg or "Too Many Requests" in msg or "rate limit" in msg.lower()

    async def _rate_limited(self, func, *args, **kwargs):
        async with self._rate_lock:
            now = time.time()
            delta = now - self._last_call_ts
            if delta < self._min_interval:
                await asyncio.sleep(self._min_interval - delta)
            self._last_call_ts = time.time()
        return await func(*args, **kwargs)

    async def _safe_fetch_ohlcv(self, api, symbol, tf, limit, max_retries=3):
        for attempt in range(max_retries):
            try:
                return await self._rate_limited(api.fetch_ohlcv, symbol, tf, limit)
            except Exception as e:
                if self._is_rate_limit_error(e):
                    await asyncio.sleep(min(2 * (attempt + 1), 10))
                    continue
                else:
                    await asyncio.sleep(0.5)
        return None

    async def _safe_get_ticker(self, api, symbol, max_retries=3):
        for attempt in range(max_retries):
            try:
                return await self._rate_limited(api.get_tickers, symbol)
            except Exception as e:
                if self._is_rate_limit_error(e):
                    await asyncio.sleep(min(2 * (attempt + 1), 10))
                    continue
                else:
                    await asyncio.sleep(0.5)
        return None

    def _tf_to_ms(self, tf):
        mapping = {
            "1m": 60 * 1000,
            "5m": 5 * 60 * 1000,
            "15m": 15 * 60 * 1000,
            "30m": 30 * 60 * 1000,
            "1h": 60 * 60 * 1000,
            "60m": 60 * 60 * 1000,
        }
        return mapping.get(tf, 60 * 1000)

    async def is_candle_closed(self, api, symbol, tf):
        data = await self._safe_fetch_ohlcv(api, symbol, tf, 3)
        if not data or len(data) < 3:
            return None
        
        now_ms = int(time.time() * 1000)
        c2 = data[-1]
        close_time = c2[6] if len(c2) > 6 else c2[0] + self._tf_to_ms(tf)
        
        if close_time < now_ms:
            return {
                "open_time": c2[0],
                "open": float(c2[1]),
                "high": float(c2[2]),
                "low": float(c2[3]),
                "close": float(c2[4]),
                "volume": float(c2[5])
            }
        return None

    async def verify_resistance_zone(self, api, symbol_name, r_mid_price):
       
        raw_data = await self._safe_fetch_ohlcv(symbol=symbol_name, api=api, tf='15m', limit=70)
        
        if raw_data is None or len(raw_data) == 0:
            print(f"⚠️ Failed to fetch candles for {symbol_name}")
            return r_mid_price
        
        LOOKBACK = 60
        RECENT_SKIP = 5
        
        if len(raw_data) < LOOKBACK:
            print(f"⚠️ Not enough data for zones: {len(raw_data)} < {LOOKBACK}")
            return r_mid_price

        rows = [
            {
                "open_time": r[0],
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[5])
            }
            for r in raw_data
        ]
        df = pd.DataFrame(rows)
        
        # Take last LOOKBACK candles
        df = df.tail(LOOKBACK).copy()
        
        # Skip the latest 5 candles
        df = df.iloc[:-RECENT_SKIP]
        
        if len(df) < 20:
            print(f"⚠️ Not enough candles after skipping recent: {len(df)}")
            return r_mid_price
        
        closes = df["close"].values
        highs = df["high"].values
        lows = df["low"].values
        open_times = df["open_time"].values
        
        # Find highest close in the filtered data
        highest_close = closes.max()
        high_index = closes.argmax()
        
        # Get the high and low of the candle with highest close
        new_high = float(highs[high_index])
        new_low = float(lows[high_index])
        new_mid = float(highest_close)
        new_formed_at = int(open_times[high_index])  # timestamp when this zone formed
        
        # Check if current resistance is less than old resistance
        if new_mid > r_mid_price:
            print(f"🔄 {symbol_name}: Updating resistance zone")
            print(f"   New: mid={new_mid:.6f}, high={new_high:.6f}, low={new_low:.6f}")
            
            # Update the zone file
            zone_file_path = os.path.join("zones_symbol", f"{symbol_name.replace('/', '')}_zones.json")
            
            if os.path.exists(zone_file_path):
                try:
                    with open(zone_file_path, 'r') as f:
                        zone_data = json.load(f)
                    
                    symbol_key = symbol_name.replace('/', '')
                    
                    if symbol_key in zone_data and "zones" in zone_data[symbol_key]:
                        # Update the first zone (or the relevant one)
                        if len(zone_data[symbol_key]["zones"]) > 0:
                            zone_data[symbol_key]["zones"][0]["level"] = new_mid
                            zone_data[symbol_key]["zones"][0]["upper"] = new_high
                            zone_data[symbol_key]["zones"][0]["lower"] = new_low
                            zone_data[symbol_key]["zones"][0]["formed_at"] = new_formed_at
                            zone_data[symbol_key]["timestamp"] = int(time.time() * 1000)
                            zone_data[symbol_key]["generated_at"] = datetime.now().isoformat()
                            
                            print(f"✅ {symbol_name}: Zone file updated successfully")
                            return new_mid
                        
                except Exception as e:
                    print(f"❌ Error updating zone file for {symbol_name}: {e}")
            else:
                print(f"⚠️ Zone file not found: {zone_file_path}")
        
        # Return original values if no update needed or update failed
        return r_mid_price

    async def continuos_monitoring(self, api, symbol_name, r_mid_price):
        print(f"📡 Monitoring {symbol_name} breakout...")

        timeout_count = 0

        breakout_buffer_pct = 2.0
        breakout_level = r_mid_price * (1 + breakout_buffer_pct / 100)        
        
        while True:
            try:
                tick = await self._safe_get_ticker(api, symbol_name)
                if not tick:
                    await asyncio.sleep(1)
                    timeout_count += 1
                    continue
                
                current_price = float(tick["price"])
                distance_pct = (r_mid_price - current_price) / r_mid_price * 100
                
                if distance_pct > 7:
                    print(f"❌ Breakout invalidated for {symbol_name}")
                    return False
                
                closed = await self.is_candle_closed(api, symbol_name, "15m")
                
                if closed and closed["close"] > breakout_level:
                    print(f"🟢 {symbol_name}: Breakout CONFIRMED")
                    await asyncio.sleep(5)
                    tick2 = await self._safe_get_ticker(api, symbol_name)
                    if tick2 and float(tick2["price"]) > breakout_level:
                        return True
                
                await asyncio.sleep(1.0)
                timeout_count += 1
                
            except Exception as e:
                await asyncio.sleep(1)
                timeout_count += 1

    async def is_vol(self, df: pd.DataFrame) -> bool:
        if len(df) < 20:
            return False
        vol_ma_short = df['volume'][-5:].mean()
        vol_ma_long = df['volume'][-20:].mean()
        return vol_ma_short > (vol_ma_long * 1.2)

    async def get_df(self, api, symbol):
        data = await self._safe_fetch_ohlcv(api, symbol, '1m', 100)
        if not data:
            return pd.DataFrame()
        
        rows = [{"open": float(r[1]), "high": float(r[2]), "low": float(r[3]), 
                 "close": float(r[4]), "volume": float(r[5])} for r in data]
        return pd.DataFrame(rows)

    async def is_body_size(self, df: pd.DataFrame) -> bool:
        if len(df) < 2:
            return False
        current_df = df.iloc[-1]
        body = abs(current_df["close"] - current_df["open"])
        total_range = current_df["high"] - current_df["low"]
        return (body / (total_range + 1e-9)) > 0.5

    async def trailing_sl_tp_monitor(self, api, symbol, slot_id, entry_price, mid_price, quantity, tp=None, sl=None,
                                     trade_mode='spot', leverage=1, position_side='long'):
        """Paper trading SL/TP monitor — supports spot, futures long & short with leverage."""
        is_future = trade_mode == 'future'
        is_short = position_side == 'short'
        mode_label = f"FUTURE {position_side.upper()} {leverage}x" if is_future else "SPOT"
        print(f"\n🎯 Starting {mode_label} SL/TP monitor for {symbol}")

        def calc_profit_pct(cur):
            """Return leveraged profit % (positive = in-profit)."""
            if is_short:
                raw = ((entry_price - cur) / entry_price) * 100
            else:
                raw = ((cur - entry_price) / entry_price) * 100
            return raw * leverage if is_future else raw

        # Liquidation price (approximate, ignoring fees)
        if is_future:
            if is_short:
                liq_price = entry_price * (1 + 1 / leverage)
            else:
                liq_price = entry_price * (1 - 1 / leverage)
            print(f"   Liquidation Price: ${liq_price:.6f}")
        else:
            liq_price = None
        
        use_custom = tp is not None and sl is not None
        if use_custom:
            tp = float(tp)
            sl = float(sl)
            print(f"   Custom TP: ${tp:.6f} | Custom SL: ${sl:.6f}")
        
        candle_count = 0
        last_candle_time = None
        profit_reached_2pct = False
        tp_monitoring_active = False
        top_high = entry_price
        recent_low = entry_price

        # 🔥 10% protection state
        ten_pct_reached = False
        locked_10pct_price = entry_price * (0.90 if is_short else 1.10)

        try:
            while True:
                await asyncio.sleep(2)

                # SAFETY
                if symbol not in self.paper_logger.active_trades:
                    return
                
                tick = await self._safe_get_ticker(api, symbol)
                if not tick:
                    continue
                
                current_price = float(tick["price"])
                profit_pct = calc_profit_pct(current_price)

                # 💀 LIQUIDATION CHECK (futures only)
                if is_future and profit_pct <= -100:
                    print(f"💀 {symbol}: LIQUIDATED at ${current_price:.6f}")
                    self.paper_logger.log_exit(symbol, current_price, "LIQUIDATED")
                    self.paper_logger.print_statistics()
                    return

                # Custom TP/SL from analysis (if provided)
                if use_custom:
                    if is_short:
                        sl_hit = current_price >= sl
                        tp_hit = current_price <= tp
                    else:
                        sl_hit = current_price <= sl
                        tp_hit = current_price >= tp

                    if sl_hit:
                        print(f"🛑 {symbol}: CUSTOM STOP LOSS HIT at ${current_price:.6f}")
                        self.paper_logger.log_exit(symbol, current_price, f"SL: Hit ${sl:.6f}")
                        self.paper_logger.print_statistics()
                        return
                    if tp_hit:
                        print(f"🎯 {symbol}: CUSTOM TAKE PROFIT HIT at ${current_price:.6f}")
                        self.paper_logger.log_exit(symbol, current_price, f"TP: Hit ${tp:.6f}")
                        self.paper_logger.print_statistics()
                        return
                    await asyncio.sleep(1)
                    continue

                # 🔴 HARD STOP LOSS (2%)
                if not profit_reached_2pct:
                    if profit_pct <= -2.0:
                        print(f"🛑 {symbol}: STOP LOSS HIT ({profit_pct:.2f}%)")
                        self.paper_logger.log_exit(symbol, current_price, "SL: 2% loss")
                        self.paper_logger.print_statistics()
                        return

                # ✅ MOVE TO BREAKEVEN AFTER +2%
                if not profit_reached_2pct and profit_pct >= 2.0:
                    profit_reached_2pct = True
                    print(f"✅ {symbol}: SL moved to BREAKEVEN")

                # ⚖️ BREAKEVEN SL
                if profit_reached_2pct and profit_pct <= 0:
                    print(f"🛑 {symbol}: BREAKEVEN SL HIT")
                    self.paper_logger.log_exit(symbol, current_price, "Breakeven SL")
                    self.paper_logger.print_statistics()
                    return

                # 🔥 TRACK TOP PRICE / BEST PROFIT
                if is_short:
                    if current_price < top_high:
                        top_high = current_price  # best price for short = lowest
                else:
                    if current_price > top_high:
                        top_high = current_price

                # 🔥 ACTIVATE 10% PROTECTION
                if not ten_pct_reached and profit_pct >= 10.0:
                    ten_pct_reached = True
                    print(f"🔥 {symbol}: 10% reached → PROFIT LOCK ACTIVE")

                # 🔥 10% LOCK + TRAIL
                if ten_pct_reached:
                    if is_short:
                        drawdown_from_top = ((current_price - top_high) / top_high) * 100
                        drop_below_10pct = ((current_price - locked_10pct_price) / locked_10pct_price) * 100
                    else:
                        drawdown_from_top = ((top_high - current_price) / top_high) * 100
                        drop_below_10pct = ((locked_10pct_price - current_price) / locked_10pct_price) * 100

                    if drop_below_10pct >= 1.0:
                        print(f"🔒 {symbol}: EXIT → Fell 1% below 10% profit")
                        self.paper_logger.log_exit(symbol, current_price, "TP Lock: 10% → -1%")
                        self.paper_logger.print_statistics()
                        return

                    if drawdown_from_top >= 3.0:
                        print(f"🔒 {symbol}: EXIT → 3% drawdown from top")
                        self.paper_logger.log_exit(symbol, current_price, "TP Trail: 3% from top")
                        self.paper_logger.print_statistics()
                        return

                # COUNT CANDLES (unchanged)
                closed_candle = await self.is_candle_closed(api, symbol, "1m")
                if closed_candle:
                    current_candle_time = closed_candle["open_time"]
                    if last_candle_time is None or current_candle_time != last_candle_time:
                        candle_count += 1
                        last_candle_time = current_candle_time

                        if candle_count >= 10 and not tp_monitoring_active:
                            tp_monitoring_active = True
                            top_high = current_price
                            recent_low = current_price
                            print(f"🎯 {symbol}: TP monitoring ACTIVE")

                # EARLY TP RANGE LOGIC (2%)
                if tp_monitoring_active and not ten_pct_reached:
                    if is_short:
                        if current_price < top_high:
                            top_high = current_price
                        if current_price > recent_low:
                            recent_low = current_price
                        range_pct = ((recent_low - top_high) / top_high) * 100
                        drawdown_from_top = ((current_price - top_high) / top_high) * 100
                    else:
                        if current_price > top_high:
                            top_high = current_price
                        if current_price < recent_low:
                            recent_low = current_price
                        range_pct = ((top_high - recent_low) / recent_low) * 100
                        drawdown_from_top = ((top_high - current_price) / top_high) * 100

                    if range_pct >= 2.0 and drawdown_from_top >= 2.0:
                        print(f"🎯 {symbol}: TP HIT (2% range rule)")
                        self.paper_logger.log_exit(symbol, current_price, "TP: 2% range rule")
                        self.paper_logger.print_statistics()
                        return

                await asyncio.sleep(1)

        except Exception as e:
            print(f"❌ Error in SL/TP monitor for {symbol}: {e}")

    async def is_breakout(self, api, symbol_name, r_mid_price , tp, sl): 
         
        if not self.initialized:
            await self.setup(api)
        
        if not self.paper_logger.can_enter_trade():
            return
        
        if self.paper_logger.is_symbol_in_position(symbol_name):
            return
        
        print(f"\n{'='*70}")
        print(f"🎯 BREAKOUT DETECTION: {symbol_name}")
        print(f"Resistance: ${r_mid_price:.6f}")
        print(f"={'-' * 70}\n")
        
        if not await self.continuos_monitoring(api, symbol_name, r_mid_price):
            return
        
        momentum_timeout = 0
        last_check_time = None
        
        while momentum_timeout < 300:
            if last_check_time and (time.time() - last_check_time) < 5:
                await asyncio.sleep(1)
                momentum_timeout += 1
                continue
            
            last_check_time = time.time()
            
            df = await self.get_df(api, symbol_name)
            if df.empty or len(df) < 20:
                await asyncio.sleep(1)
                momentum_timeout += 1
                continue
            
            vol_ok = await self.is_vol(df)
            body_ok = await self.is_body_size(df)
            
            if vol_ok or body_ok:
                print(f"✅ {symbol_name}: Momentum confirmed")
                
                tick = await self._safe_get_ticker(api, symbol_name)
                if not tick:
                    return
                
                entry_price = float(tick["price"])
                slot_id = len(self.paper_logger.active_trades)
                
                quantity = self.paper_logger.log_entry(symbol_name, slot_id, entry_price, tp=tp, sl=sl)

                if quantity is None:
                    return
                
                asyncio.create_task(
                    self.trailing_sl_tp_monitor(api, symbol_name, slot_id, entry_price, r_mid_price, quantity, tp, sl)
                )
                return
            
            await asyncio.sleep(5)
            momentum_timeout += 1
        
        print(f"⏰ {symbol_name}: Momentum confirmation timeout")