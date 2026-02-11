import asyncio
import pandas as pd
from api1 import api_data
import os 
import csv
from trade_logging import Trade_Logging
from paper_trading import PaperTradingLogger

class place_trade:
    def __init__(self):
        self.max_slots = 4
        self.slots = []
        self.total_balance = 0
        self.slot_value = 0
        self.initialized = False
        self.api = None
        self.trade_logger = Trade_Logging()
 
    async def setup(self, api, balance_override: float | None = None):
        """Fetch balance and initialize slot structure only once.
        
        In paper mode we pass a balance_override (e.g. $100) so that
        no real account balance is ever queried.
        """
        
        if self.initialized:
            print("⚠️ Slots already initialized — skipping setup()")
            return
        
        self.api = api
        
        try:
            if balance_override is not None:
                self.total_balance = float(balance_override)
            else:
                balance = await self.api.get_account_balance()
                self.total_balance = float(balance)
        except Exception as e:
            print(f"❌ Error fetching balance: {e}")
            raise ValueError("Cannot fetch balance")
        
        if not self.total_balance or self.total_balance <= 0:
            raise ValueError("❌ No balance available to initialize slots")
        
        self.slot_value = self.total_balance / self.max_slots
        
        self.slots = [{
            "used": False,
            "symbol": None,
            "entry100": None,
            "qty100": 0,  
            "order_id_100": None, 
        } for _ in range(self.max_slots)]
        
        self.initialized = True
        print(f"✅ Position manager initialized: ${self.total_balance:.2f} total, ${self.slot_value:.2f} per slot")

    def get_free_slot(self):
        """Return first free slot index or None."""
        for i, s in enumerate(self.slots):
            if not s["used"]:
                return i
        print("⚠️ No free slots available")
        return None
    
    def is_symbol_in_position(self, symbol):
        """Check if symbol is already in any active position"""
        for slot in self.slots:
            if slot["used"] and slot["symbol"] == symbol:
                return True
        return False

    def allocate_slot(self, slot_id, symbol, entry100_price, qty100, order_id=None):
        """Mark slot as used after 100% entry."""
        if slot_id is None or slot_id >= len(self.slots):
            print(f"❌ Invalid slot_id: {slot_id}")
            return False
        
        self.slots[slot_id]["used"] = True
        self.slots[slot_id]["symbol"] = symbol
        self.slots[slot_id]["entry100"] = entry100_price
        self.slots[slot_id]["qty100"] = qty100
        self.slots[slot_id]["order_id_100"] = order_id
        
        print(f"✅ Allocated slot {slot_id} for {symbol}: {qty100} @ ${entry100_price:.6f}")
        return True

    def get_slot_info(self, slot_id):
        """Get complete slot information"""
        if slot_id is None or slot_id >= len(self.slots):
            return None
        return self.slots[slot_id]
    
    def get_total_qty(self, slot_id):
        if slot_id is None or slot_id >= len(self.slots):
            return 0
        
        slot = self.slots[slot_id]
        return slot["qty100"] 
    
    def get_avg_entry(self, slot_id):
        """Calculate average entry price"""
        if slot_id is None or slot_id >= len(self.slots):
            return 0
        
        slot = self.slots[slot_id]
        
        if slot["qty100"] == 0:
            return 0

        return slot["entry100"]

    def close_slot(self, slot_id):
        """Clear slot after trade is closed."""
        if slot_id is None or slot_id >= len(self.slots):
            print(f"❌ Invalid slot_id: {slot_id}")
            return False
        
        symbol = self.slots[slot_id]["symbol"]
        
        self.slots[slot_id] = {
            "used": False,
            "symbol": None,
            "entry100": None,
            "qty100": 0,
            "order_id_100": None,
        }
        
        print(f"✅ Closed slot {slot_id} for {symbol}")
        return True
        
    def print_slots(self):
        """Print current slot status"""
        print("\n" + "="*70)
        print("CURRENT POSITION SLOTS")
        print("="*70)
        
        for i, s in enumerate(self.slots):
            if s["used"]:
                avg_entry = self.get_avg_entry(i)
                total_qty = self.get_total_qty(i)
                
                print(f"\nSlot {i}: {s['symbol']}")
                print(f"  100% Entry: ${s['entry100']:.6f} | Qty: {s['qty100']}")
                print(f"  Avg Entry: ${avg_entry:.6f} | Total Qty: {total_qty}")
            else:
                print(f"\nSlot {i}: [FREE]")
        
        print("="*70 + "\n")
    
    def get_active_symbols(self):
        """Return list of symbols currently in positions"""
        return [s["symbol"] for s in self.slots if s["used"] and s["symbol"]]
    
    def get_slot_count_status(self):
        """Get slot usage statistics"""
        used = sum(1 for s in self.slots if s["used"])
        free = self.max_slots - used
        
        return {
            "total": self.max_slots,
            "used": used,
            "free": free,
            "utilization_pct": (used / self.max_slots) * 100
        }


class TradeExecutor:
    def __init__(self):
        self.api = None
        self.pm = place_trade()
        self.position_manager = self.pm  # Alias for compatibility
        self.initialized = False
        # Paper trading account (starts at $100 and compounds)
        self.paper_logger = PaperTradingLogger()

    async def setup(self, api):
        """Initialize with API connection.
        
        In paper mode we initialize slots from the paper trading balance
        instead of querying the real exchange account.
        """
        if not self.initialized:
            self.api = api
            # Use paper account balance as the source of truth
            await self.pm.setup(api, balance_override=self.paper_logger.current_balance)
            self.initialized = True

    async def _wait_for_fill(self, symbol, order_id, timeout=30):
        """Wait for order to fill or timeout"""
        for _ in range(timeout):
            try:
                status = await self.api.get_order_status(symbol, order_id)
                
                if status and status.get("status") == "FILLED":
                    actual_price = float(status.get("price", 0))
                    actual_qty = float(status.get("executedQty", 0))
                    return {"price": actual_price, "qty": actual_qty}
                
                if status and status.get("status") in ["CANCELED", "REJECTED", "EXPIRED"]:
                    print(f"❌ Order {order_id} status: {status.get('status')}")
                    return None
                
            except Exception as e:
                print(f"⚠️ Error checking order status: {e}")
            
            await asyncio.sleep(1)
        
        print(f"⏰ Order {order_id} fill timeout")
        return None

    async def calculate_quantity(self, symbol, amount):
        """Calculate quantity with safety checks to prevent exceeding amount"""
        try:
            # Get symbol info for min/max limits
            symbol_info = await self.api.get_symbol_info(symbol)
            
            if not symbol_info:
                print(f"⚠️ Could not fetch symbol info for {symbol}, using defaults")
                min_qty = 0.001
                step_size = 0.001
                min_notional = 1.1
            else:
                # Extract filters
                filters = {f['filterType']: f for f in symbol_info.get('filters', [])}
                
                lot_size = filters.get('LOT_SIZE', {})
                min_qty = float(lot_size.get('minQty', 0.001))
                step_size = float(lot_size.get('stepSize', 0.001))
                
                min_notional_filter = filters.get('MIN_NOTIONAL', {}) or filters.get('NOTIONAL', {})
                min_notional = float(min_notional_filter.get('minNotional', 1.1))
            
            # Get current price
            ticker = await self.api.get_tickers(symbol)
            price = float(ticker["price"])
            
            # Calculate raw quantity
            raw_qty = amount / price
            
            # Round down to step size to avoid exceeding amount
            precision = len(str(step_size).rstrip('0').split('.')[-1])
            qty = round(raw_qty - (raw_qty % step_size), precision)
            
            # Validate minimum quantity
            if qty < min_qty:
                print(f"❌ Quantity {qty} below minimum {min_qty} for {symbol}")
                return None
            
            # Validate minimum notional
            notional_value = qty * price
            if notional_value < min_notional:
                print(f"❌ Order value ${notional_value:.2f} below minimum ${min_notional} for {symbol}")
                return None
            
            # Final safety check: ensure cost doesn't exceed amount
            if notional_value > amount * 1.01:  # 1% tolerance for slippage
                print(f"⚠️ Calculated notional ${notional_value:.2f} exceeds amount ${amount:.2f}")
                qty = round((amount * 0.99) / price, precision)  # Use 99% of amount for safety
            
            print(f"📊 {symbol}: Amount=${amount:.2f} | Price=${price:.6f} | Qty={qty} | Notional=${qty * price:.2f}")
            
            return qty
            
        except Exception as e:
            print(f"❌ Error calculating quantity for {symbol}: {e}")
            import traceback
            traceback.print_exc()
            return None

    async def enter_100(self, symbol_name):
        """Enter 100% position (PAPER MODE: no real orders sent)."""
        print(f"\n💰 Entering 100% PAPER position for {symbol_name}")
        
        # Check if already in position (paper logger is source of truth)
        if self.paper_logger.is_symbol_in_position(symbol_name):
            print(f"⚠️ {symbol_name} already in PAPER position")
            return None
        
        # Check slot availability in paper account
        if not self.paper_logger.can_enter_trade():
            print("⚠️ No free PAPER slots available")
            return None

        # Get free slot from position manager (for compatibility with existing logic)
        slot_id = self.pm.get_free_slot()
        if slot_id is None:
            print(f"❌ No free slots available for {symbol_name}")
            return None

        # Get current price from exchange (for pricing only)
        tick = await self.api.get_tickers(symbol_name)
        if not tick:
            print(f"❌ Could not fetch ticker for {symbol_name}")
            return None
        
        current_price = float(tick["price"])

        try:
            # Log PAPER entry (this calculates position size & quantity from $100 balance)
            quantity = self.paper_logger.log_entry(symbol_name, slot_id, current_price)
            if quantity is None or quantity <= 0:
                print(f"❌ Paper entry failed for {symbol_name}")
                return None

            # Mirror the paper trade into the in-memory position manager
            self.pm.allocate_slot(
                slot_id,
                symbol_name,
                current_price,
                quantity,
                order_id=None,
            )

            # Optional: also log to real trade CSV as a PAPER trade marker
            self.pm.trade_logger.log_trade(
                symbol_name,
                "PAPER_BUY_100",
                current_price,
                quantity,
            )
            
            print(f"✅ 100% PAPER position entered: {symbol_name} | Qty: {quantity} @ ${current_price:.6f}")
            
            return slot_id
            
        except Exception as e:
            print(f"❌ Error entering PAPER position for {symbol_name}: {e}")
            import traceback
            traceback.print_exc()
            return None

    async def close_trade(self, slot_id, symbol_name, reason):
        """Close 100% position (PAPER MODE: no real orders sent)."""
        print(f"\n🔴 Closing PAPER trade for {symbol_name} → Reason: {reason}")

        try:
            slot = self.pm.slots[slot_id]
            
            if not slot["used"]:
                print(f"⚠️ Slot {slot_id} is not in use")
                return False

            total_qty = slot["qty100"]
            
            if total_qty <= 0:
                print(f"⚠️ No quantity to close for {symbol_name}")
                self.pm.close_slot(slot_id)
                return False

            # Get current price for P&L calculation
            tick = await self.api.get_tickers(symbol_name)
            if tick:
                exit_price = float(tick["price"])
            else:
                # Fallback: use entry price from slot
                exit_price = slot["entry100"]
            
            # Log exit in paper account (updates balance & CSV)
            result = self.paper_logger.log_exit(symbol_name, exit_price, reason)

            if result:
                pnl_pct = result.get("profit_pct", 0.0)
                pnl_amount = result.get("profit_usd", 0.0)

                # Optional: also log to trade_log.csv as PAPER close
                self.pm.trade_logger.log_trade(
                    symbol_name,
                    "PAPER_SELL_100",
                    exit_price,
                    total_qty,
                    pnl_pct,
                    pnl_amount,
                )

                print(f"✅ PAPER position closed: {symbol_name}")
            else:
                print(f"⚠️ Paper logger did not return result for {symbol_name}")

            # Close slot in position manager
            self.pm.close_slot(slot_id)
            
            return True
            
        except Exception as e:
            print(f"❌ Error closing PAPER trade for {symbol_name}: {e}")
            import traceback
            traceback.print_exc()
            return False