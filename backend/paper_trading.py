import pandas as pd
import asyncio
import time
import os
import csv
import json
from datetime import datetime
from telegram_message import send_message

class PaperTradingLogger:
    """
    Professional paper trading logger with real account balance management.
    - Starts with $100, compounds profits/losses
    - Logs every 5 seconds with live balance tracking
    - Persists across restarts
    - Smart cooldown: blocks coin after 2 consecutive losses
    """
    
    def __init__(self, csv_file="paper_trades.csv", balance_file="paper_balance.json"):
        self.csv_file = csv_file
        self.balance_file = balance_file
        
        # Account settings
        self.initial_balance = 100.0
        self.max_slots = 4
        self.current_balance = self.initial_balance
        self.slot_value = self.initial_balance / self.max_slots
        
        self.active_trades = {}  # {symbol: trade_info}
        self.last_log_time = 0
        self.log_interval = 5  # Log every 5 seconds
        
        # Cooldown system: {symbol: {"losses": count, "last_loss_time": timestamp}}
        self.symbol_cooldown = {}
        self.MAX_CONSECUTIVE_LOSSES = 2  # Block after 2 losses
        self.COOLDOWN_HOURS = 4  # Block for 4 hours
        
        # Load previous state
        self._load_balance()
        self._load_active_trades()
        self._load_cooldown_from_csv()  # Load cooldown state from trade history
        
        # Deferred: start background logging once an event loop is running
        self._status_logger_started = False
    
    def ensure_background_tasks(self):
        """Call this once inside a running event loop to start background tasks."""
        if not self._status_logger_started:
            self._status_logger_started = True
            asyncio.create_task(self._periodic_status_logger())
    
    def _load_cooldown_from_csv(self):
        """Load cooldown state from recent trade history"""
        if not os.path.exists(self.csv_file):
            return
        
        try:
            df = pd.read_csv(self.csv_file)
            if df.empty:
                return
            
            # Get trades from last 4 hours
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            cutoff = datetime.now() - pd.Timedelta(hours=self.COOLDOWN_HOURS)
            recent = df[df['timestamp'] > cutoff]
            
            for symbol in recent['symbol'].unique():
                symbol_trades = recent[recent['symbol'] == symbol].sort_values('timestamp')
                closed = symbol_trades[symbol_trades['status'] == 'CLOSED']
                
                if closed.empty:
                    continue
                
                # Count recent consecutive losses
                consecutive_losses = 0
                for _, trade in closed.iloc[::-1].iterrows():  # Reverse order (newest first)
                    if trade['profit_pct'] < 0:
                        consecutive_losses += 1
                    else:
                        break
                
                if consecutive_losses >= self.MAX_CONSECUTIVE_LOSSES:
                    last_loss_time = closed.iloc[-1]['timestamp'].timestamp()
                    self.symbol_cooldown[symbol] = {
                        "losses": consecutive_losses,
                        "last_loss_time": last_loss_time
                    }
                    print(f"⏸️ Loaded cooldown: {symbol} ({consecutive_losses} losses)")
                    
        except Exception as e:
            print(f"⚠️ Error loading cooldown: {e}")
    
    def is_symbol_on_cooldown(self, symbol: str) -> bool:
        """Check if symbol is blocked due to consecutive losses"""
        if symbol not in self.symbol_cooldown:
            return False
        
        cooldown_info = self.symbol_cooldown[symbol]
        last_loss_time = cooldown_info["last_loss_time"]
        hours_since = (time.time() - last_loss_time) / 3600
        
        if hours_since >= self.COOLDOWN_HOURS:
            # Cooldown expired
            del self.symbol_cooldown[symbol]
            print(f"✅ {symbol}: Cooldown expired, ready to trade")
            return False
        
        remaining = self.COOLDOWN_HOURS - hours_since
        return True
    
    def record_trade_result(self, symbol: str, is_win: bool):
        """Update cooldown tracking after trade closes"""
        if is_win:
            # Win resets the loss counter
            if symbol in self.symbol_cooldown:
                del self.symbol_cooldown[symbol]
        else:
            # Loss - increment counter
            if symbol not in self.symbol_cooldown:
                self.symbol_cooldown[symbol] = {"losses": 0, "last_loss_time": 0}
            
            self.symbol_cooldown[symbol]["losses"] += 1
            self.symbol_cooldown[symbol]["last_loss_time"] = time.time()
            
            losses = self.symbol_cooldown[symbol]["losses"]
            if losses >= self.MAX_CONSECUTIVE_LOSSES:
                print(f"⏸️ {symbol}: COOLDOWN ACTIVATED ({losses} consecutive losses)")
                print(f"   Blocked for {self.COOLDOWN_HOURS} hours")
    
    def _load_balance(self):
        """Load account balance from JSON"""
        if os.path.exists(self.balance_file):
            try:
                with open(self.balance_file, 'r') as f:
                    data = json.load(f)
                    self.current_balance = data.get('balance', self.initial_balance)
                    self.initial_balance = data.get('initial_balance', self.initial_balance)
                    self.slot_value = self.current_balance / self.max_slots
                    
                    print(f"\n💰 LOADED PAPER ACCOUNT")
                    print(f"   Current Balance: ${self.current_balance:.2f}")
                    print(f"   Initial Balance: ${self.initial_balance:.2f}")
                    print(f"   Total Return: {((self.current_balance - self.initial_balance) / self.initial_balance * 100):+.2f}%")
                    print(f"   Slot Value: ${self.slot_value:.2f}\n")
            except Exception as e:
                print(f"⚠️ Error loading balance: {e}")
                self._save_balance()
        else:
            self._save_balance()
            print(f"\n💰 NEW PAPER ACCOUNT CREATED")
            print(f"   Starting Balance: ${self.current_balance:.2f}")
            print(f"   Slot Value: ${self.slot_value:.2f}\n")
    
    def _save_balance(self):
        """Save current balance to JSON"""
        data = {
            'balance': self.current_balance,
            'initial_balance': self.initial_balance,
            'slot_value': self.slot_value,
            'total_return_pct': ((self.current_balance - self.initial_balance) / self.initial_balance * 100),
            'active_trades': len(self.active_trades),
            'last_updated': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        with open(self.balance_file, 'w') as f:
            json.dump(data, f, indent=2)
    
    def _migrate_csv_header(self):
        """Add trade_mode, leverage, position_side, tp, sl columns to old CSV if missing."""
        try:
            with open(self.csv_file, 'r') as f:
                reader = csv.reader(f)
                rows = list(reader)
            if not rows:
                return
            header = rows[0]
            changed = False
            if 'trade_mode' not in header:
                header.extend(['trade_mode', 'leverage', 'position_side'])
                for row in rows[1:]:
                    row.extend(['spot', '1', 'long'])
                changed = True
                print("✅ Migrated paper_trades.csv → added trade_mode, leverage, position_side columns")
            if 'tp' not in header:
                header.extend(['tp', 'sl'])
                for row in rows[1:]:
                    row.extend(['', ''])
                changed = True
                print("✅ Migrated paper_trades.csv → added tp, sl columns")
            if changed:
                with open(self.csv_file, 'w', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerows(rows)
        except Exception as e:
            print(f"⚠️ CSV migration error: {e}")
    
    def _load_active_trades(self):
        """Load active trades from CSV"""
        if not os.path.exists(self.csv_file):
            with open(self.csv_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'timestamp', 'symbol', 'action', 'price', 'quantity', 
                    'position_size_usd', 'entry_price', 'profit_pct', 'profit_usd', 
                    'exit_reason', 'status', 'slot_id', 'balance_after',
                    'trade_mode', 'leverage', 'position_side', 'tp', 'sl'
                ])
            return
        
        # Migrate old CSV header if missing new columns
        self._migrate_csv_header()
        
        df = pd.read_csv(self.csv_file)
        if df.empty:
            return
        
        for symbol in df['symbol'].unique():
            symbol_trades = df[df['symbol'] == symbol].sort_values('timestamp')
            last_trade = symbol_trades.iloc[-1]
            
            if last_trade['status'] == 'OPEN':
                tm = last_trade.get('trade_mode', 'spot')
                lv = last_trade.get('leverage', 1)
                ps = last_trade.get('position_side', 'long')
                tp_val = last_trade.get('tp', None)
                sl_val = last_trade.get('sl', None)
                self.active_trades[symbol] = {
                    'slot_id': int(last_trade['slot_id']),
                    'entry_price': float(last_trade['entry_price']),
                    'quantity': float(last_trade['quantity']),
                    'position_size': float(last_trade['position_size_usd']),
                    'entry_time': last_trade['timestamp'],
                    'trade_mode': str(tm) if pd.notna(tm) else 'spot',
                    'leverage': int(lv) if pd.notna(lv) else 1,
                    'position_side': str(ps) if pd.notna(ps) else 'long',
                    'tp': float(tp_val) if pd.notna(tp_val) else None,
                    'sl': float(sl_val) if pd.notna(sl_val) else None,
                }
        
        if self.active_trades:
            print(f"🔄 RESUMED {len(self.active_trades)} ACTIVE PAPER TRADES:")
            for symbol, info in self.active_trades.items():
                print(f"   {symbol}: ${info['position_size']:.2f} @ ${info['entry_price']:.6f}")
            print()
    
    async def _periodic_status_logger(self):
        """Log account status every 5 seconds"""
        while True:
            await asyncio.sleep(self.log_interval)
            
            if self.active_trades:
                current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                return_pct = ((self.current_balance - self.initial_balance) / self.initial_balance * 100)
                
                print(f"\n⏱️  [{current_time}] PAPER ACCOUNT STATUS")
                print(f"   Balance: ${self.current_balance:.2f} ({return_pct:+.2f}%)")
                print(f"   Active Positions: {len(self.active_trades)}/{self.max_slots}")
                
                for symbol, trade in self.active_trades.items():
                    print(f"   • {symbol}: Entry ${trade['entry_price']:.6f} | Size ${trade['position_size']:.2f}")
                print()
    
    def get_free_slots(self):
        """Return number of free slots"""
        return self.max_slots - len(self.active_trades)
    
    def can_enter_trade(self):
        """Check if we can enter new trade"""
        return len(self.active_trades) < self.max_slots
    
    def can_enter_symbol(self, symbol: str) -> bool:
        """Check if specific symbol can be traded (not on cooldown)"""
        if not self.can_enter_trade():
            return False
        if self.is_symbol_on_cooldown(symbol):
            return False
        return True
    
    def log_entry(self, symbol, slot_id, entry_price, custom_amount=None, trade_mode='spot', leverage=1, position_side='long', tp=None, sl=None):

        if not self.can_enter_trade():
            print(f"\n❌ PAPER TRADE REJECTED: No free slots ({len(self.active_trades)}/{self.max_slots})\n")
            return None
        
        # Check cooldown
        if self.is_symbol_on_cooldown(symbol):
            cooldown_info = self.symbol_cooldown[symbol]
            remaining = self.COOLDOWN_HOURS - (time.time() - cooldown_info["last_loss_time"]) / 3600
            print(f"\n⏸️ PAPER TRADE REJECTED: {symbol} on cooldown ({remaining:.1f}h remaining)\n")
            return None
        
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        position_size = float(custom_amount) if custom_amount else self.slot_value
        quantity = position_size / entry_price  # margin-based qty
        
        self.active_trades[symbol] = {
            'slot_id': slot_id,
            'entry_price': entry_price,
            'quantity': quantity,
            'position_size': position_size,
            'entry_time': timestamp,
            'trade_mode': trade_mode,
            'leverage': int(leverage),
            'position_side': position_side,
            'tp': float(tp) if tp is not None else None,
            'sl': float(sl) if sl is not None else None,
        }
        
        is_future = trade_mode == 'future'
        lvg_capital = position_size * leverage if is_future else position_size
        side_label = position_side.upper() if is_future else 'SPOT'
        action = f"MARKET_{'SELL' if position_side == 'short' else 'BUY'}" if is_future else 'MARKET_BUY'
        
        asyncio.create_task(send_message(
            f"{side_label} TRADE PLACED: {symbol} @ {entry_price}"
            + (f" | {leverage}x | Effective: ${lvg_capital:.2f}" if is_future else "")
        ))
        # Append to CSV
        with open(self.csv_file, 'a', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([
                timestamp, symbol, action, entry_price, quantity,
                position_size, entry_price, 0.0, 0.0, '', 'OPEN', slot_id, self.current_balance,
                trade_mode, leverage, position_side,
                tp if tp is not None else '', sl if sl is not None else ''
            ])
        
        self._save_balance()
        
        mode_str = f"FUTURE {position_side.upper()} {leverage}x" if is_future else "SPOT"
        print(f"\n📊 PAPER {mode_str} TRADE EXECUTED")
        print(f"   Symbol: {symbol}")
        print(f"   Price: ${entry_price:.6f}")
        print(f"   Margin: ${position_size:.2f}")
        if is_future:
            print(f"   Leverage: {leverage}x | Effective Capital: ${lvg_capital:.2f}")
            liq_price = entry_price * (1 - 1/leverage) if position_side == 'long' else entry_price * (1 + 1/leverage)
            print(f"   Liquidation Price: ${liq_price:.6f}")
        print(f"   Quantity: {quantity:.8f}")
        print(f"   Timestamp: {timestamp}")
        print(f"   Account Balance: ${self.current_balance:.2f}")
        print(f"   Slots: {len(self.active_trades)}/{self.max_slots} used\n")
        
        return quantity
    
    def log_exit(self, symbol, exit_price, exit_reason):
        """
        Log MARKET SELL order
        Updates account balance with P&L
        Handles futures leverage and short positions
        """
        if symbol not in self.active_trades:
            print(f"\n⚠️ PAPER TRADE ERROR: No active position for {symbol}\n")
            return None
        
        trade = self.active_trades[symbol]
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        entry_price = trade['entry_price']
        quantity = trade['quantity']
        position_size = trade['position_size']  # margin amount
        trade_mode = trade.get('trade_mode', 'spot')
        leverage = trade.get('leverage', 1)
        position_side = trade.get('position_side', 'long')
        
        # Calculate P&L based on trade mode
        if trade_mode == 'future':
            if position_side == 'short':
                raw_pct = ((entry_price - exit_price) / entry_price) * 100
            else:
                raw_pct = ((exit_price - entry_price) / entry_price) * 100
            profit_pct = raw_pct * leverage
            profit_usd = position_size * (profit_pct / 100)
        else:
            profit_pct = ((exit_price - entry_price) / entry_price) * 100
            profit_usd = (exit_price - entry_price) * quantity
        
        # Cap loss at -100% (liquidation) for futures
        if trade_mode == 'future' and profit_pct <= -100:
            profit_pct = -100.0
            profit_usd = -position_size
        
        # UPDATE ACCOUNT BALANCE
        self.current_balance += profit_usd
        self.slot_value = self.current_balance / self.max_slots
        
        is_future = trade_mode == 'future'
        mode_label = f"FUTURE {position_side.upper()} {leverage}x" if is_future else "SPOT"
        
        asyncio.create_task(send_message(
            f"{mode_label} CLOSED: {symbol}\n"
            f"Entry: {entry_price}\nExit: {exit_price}\n"
            f"PnL: {profit_pct:+.2f}%  (${profit_usd:+.2f})"
        ))
      
        # Append to CSV
        action = f"MARKET_{'BUY' if position_side == 'short' else 'SELL'}" if is_future else 'MARKET_SELL'
        tp_val = trade.get('tp', '')
        sl_val = trade.get('sl', '')
        with open(self.csv_file, 'a', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([
                timestamp, symbol, action, exit_price, quantity,
                position_size, entry_price, profit_pct, profit_usd, exit_reason,
                'CLOSED', trade['slot_id'], self.current_balance,
                trade_mode, leverage, position_side,
                tp_val if tp_val is not None else '', sl_val if sl_val is not None else ''
            ])
        
        self._save_balance()
        
        # Remove from active trades
        del self.active_trades[symbol]
        
        # Update cooldown tracking
        is_win = profit_pct > 0
        self.record_trade_result(symbol, is_win)
        
        # Print result
        result_emoji = "🟢" if profit_pct > 0 else "🔴" if profit_pct < 0 else "⚪"
        liq_label = " [LIQUIDATED]" if (is_future and profit_pct <= -100) else ""
        
        print(f"\n{result_emoji} PAPER {mode_label} CLOSED{liq_label}")
        print(f"   Symbol: {symbol}")
        print(f"   Entry: ${entry_price:.6f} → Exit: ${exit_price:.6f}")
        print(f"   Margin: ${position_size:.2f}")
        if is_future:
            print(f"   Leverage: {leverage}x | Effective: ${position_size * leverage:.2f}")
        print(f"   Profit/Loss: {profit_pct:+.2f}% (${profit_usd:+.2f})")
        print(f"   Exit Reason: {exit_reason}")
        print(f"   Timestamp: {timestamp}")
        print(f"\n💰 NEW ACCOUNT BALANCE: ${self.current_balance:.2f}")
        
        total_return = ((self.current_balance - self.initial_balance) / self.initial_balance) * 100
        print(f"   Total Return: {total_return:+.2f}%")
        print(f"   New Slot Value: ${self.slot_value:.2f}")
        print(f"   Free Slots: {self.get_free_slots()}/{self.max_slots}\n")
        
        return {
            'profit_pct': profit_pct,
            'profit_usd': profit_usd,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'new_balance': self.current_balance
        }
    
    def get_statistics(self):
        """Get comprehensive trading statistics"""
        if not os.path.exists(self.csv_file):
            return None
        
        df = pd.read_csv(self.csv_file)
        closed_trades = df[df['status'] == 'CLOSED']
        
        if closed_trades.empty:
            return {
                'total_trades': 0,
                'win_rate': 0,
                'total_pnl': 0,
                'total_pnl_pct': 0,
                'avg_win': 0,
                'avg_loss': 0,
                'profit_factor': 0,
                'current_balance': self.current_balance,
                'initial_balance': self.initial_balance
            }
        
        wins = closed_trades[closed_trades['profit_pct'] > 0]
        losses = closed_trades[closed_trades['profit_pct'] < 0]
        
        total_trades = len(closed_trades)
        win_count = len(wins)
        loss_count = len(losses)
        
        win_rate = (win_count / total_trades * 100) if total_trades > 0 else 0
        total_pnl = closed_trades['profit_usd'].sum()
        total_pnl_pct = ((self.current_balance - self.initial_balance) / self.initial_balance) * 100
        
        avg_win = wins['profit_pct'].mean() if not wins.empty else 0
        avg_loss = losses['profit_pct'].mean() if not losses.empty else 0
        
        total_wins = wins['profit_usd'].sum() if not wins.empty else 0
        total_losses = abs(losses['profit_usd'].sum()) if not losses.empty else 0
        profit_factor = (total_wins / total_losses) if total_losses > 0 else 0
        
        return {
            'total_trades': total_trades,
            'wins': win_count,
            'losses': loss_count,
            'win_rate': win_rate,
            'total_pnl': total_pnl,
            'total_pnl_pct': total_pnl_pct,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'profit_factor': profit_factor,
            'total_wins_usd': total_wins,
            'total_losses_usd': total_losses,
            'current_balance': self.current_balance,
            'initial_balance': self.initial_balance
        }
    
    def print_statistics(self):
        """Print comprehensive statistics"""
        stats = self.get_statistics()
        
        if not stats or stats['total_trades'] == 0:
            print("\n📊 NO COMPLETED TRADES YET")
            print(f"   Balance: ${self.current_balance:.2f}")
            print(f"   Active: {len(self.active_trades)}/{self.max_slots}\n")
            return
        
        print("\n" + "="*70)
        print("📊 PAPER TRADING PERFORMANCE")
        print("="*70)
        print(f"💰 ACCOUNT: ${stats['current_balance']:.2f} (started ${stats['initial_balance']:.2f})")
        print(f"   Total Return: {stats['total_pnl_pct']:+.2f}% (${stats['total_pnl']:+.2f})")
        print(f"\n📈 TRADES: {stats['total_trades']} completed")
        print(f"   Wins: {stats['wins']} ({stats['win_rate']:.1f}%)")
        print(f"   Losses: {stats['losses']} ({100-stats['win_rate']:.1f}%)")
        print(f"\n📊 AVERAGES:")
        print(f"   Avg Win: {stats['avg_win']:+.2f}%")
        print(f"   Avg Loss: {stats['avg_loss']:+.2f}%")
        print(f"\n💵 P&L:")
        print(f"   Gross Profit: ${stats['total_wins_usd']:.2f}")
        print(f"   Gross Loss: ${stats['total_losses_usd']:.2f}")
        print(f"   Profit Factor: {stats['profit_factor']:.2f}")
        print(f"\n🎰 RISK:")
        print(f"   Active Positions: {len(self.active_trades)}/{self.max_slots}")
        print(f"   Risk Per Trade: ${self.slot_value:.2f}")
        print("="*70 + "\n")
    
    def is_symbol_in_position(self, symbol):
        """Check if symbol has active trade"""
        return symbol in self.active_trades
