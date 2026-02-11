from telegram import Bot, ReplyKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters
import pandas as pd
import os
import json
import asyncio
from api1 import api_data


async def fetch_price(symbol):
    """Fetch live price using proper async context manager."""
    try:
        async with api_data() as api:
            ticker_data = await api.get_tickers(symbol)
            if ticker_data and 'price' in ticker_data:
                return float(ticker_data['price'])
    except Exception as e:
        print(f"⚠️ Error fetching price for {symbol}: {e}")
    return None


def get_real_active_trades():
    """
    Get truly active trades from CSV.
    For each symbol, checks the LATEST row — only returns it
    if that latest row is OPEN (not a stale entry from a sold trade).
    """
    try:
        df = pd.read_csv("paper_trades.csv")
    except FileNotFoundError:
        return pd.DataFrame()

    if df.empty:
        return pd.DataFrame()

    df['timestamp'] = pd.to_datetime(df['timestamp'])
    # Get last row per symbol
    latest = df.sort_values('timestamp').groupby('symbol').tail(1)
    # Only keep those whose latest status is OPEN
    active = latest[latest['status'] == 'OPEN']
    return active


def get_closed_trades_df():
    """Get all closed trades from CSV."""
    try:
        df = pd.read_csv("paper_trades.csv")
    except FileNotFoundError:
        return pd.DataFrame()

    if df.empty:
        return pd.DataFrame()

    return df[df['status'] == 'CLOSED']


def get_chat_id(filename="user_data/user_data.txt"):
    chat_ids = []
    try:
        with open(filename, "r") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 3:
                    chat_ids.append(parts[2])
    except FileNotFoundError:
        pass
    return chat_ids


bot_token = "8217388301:AAHYq-7SsMuXkd2RNXmYiJlZhwAeU00DjCQ"


async def send_message(message, bot_token=bot_token, chat_id=None):
    if chat_id is None:
        chat_id = get_chat_id()
    if not chat_id:
        return
    bot = Bot(token=bot_token)
    for chat in chat_id:
        try:
            await bot.send_message(chat_id=chat, text=message)
        except Exception as e:
            print(f"⚠️ Failed to send message to {chat}: {e}")


async def start(update, context):
    user = update.effective_user
    username = user.username or "NoUsername"
    user_id = user.id
    chat_id = update.effective_chat.id

    os.makedirs("user_data", exist_ok=True)

    try:
        with open('user_data/user_data.txt', 'r') as f:
            lines = f.readlines()
    except FileNotFoundError:
        lines = []

    already_registered = False
    for line in lines:
        parts = line.strip().split()
        if len(parts) == 3 and parts[1] == str(user_id) and parts[2] == str(chat_id):
            already_registered = True
            break

    if not already_registered:
        with open('user_data/user_data.txt', 'a') as f:
            f.write(f"{username} {user_id} {chat_id}\n")

    await update.message.reply_text("Hello! This is a Paper Trading Bot.")

    keyboard = [
        ["Active Trades", "Closed Trades"],
        ["Profitable Trades", "Loss Trades"],
        ["Current Value", "Left Balance"],
        ["Total Trades", "Realized Profit"],
        ["Stats"]
    ]

    reply_markup = ReplyKeyboardMarkup(keyboard, one_time_keyboard=False, resize_keyboard=True)
    await update.message.reply_text(
        "Please select an option:",
        reply_markup=reply_markup
    )


async def active_trade(update, context):
    """Show only truly active trades (latest row per symbol is OPEN) with live prices."""
    active_df = get_real_active_trades()

    if active_df.empty:
        await update.message.reply_text("No active trades found.")
        return

    trade_lines = []
    for idx, row in active_df.iterrows():
        symbol = row['symbol']
        entry_price = float(row['entry_price'])
        quantity = float(row['quantity'])
        position_size = float(row['position_size_usd'])

        current_price = await fetch_price(symbol)
        if current_price is None:
            current_price = entry_price  # fallback

        current_value = current_price * quantity
        profit_loss = current_value - position_size
        profit_pct = ((current_price - entry_price) / entry_price) * 100
        emoji = "🟢" if profit_pct > 0 else "🔴" if profit_pct < 0 else "⚪"

        trade_lines.append(
            f"{emoji} {symbol}\n"
            f"  Entry: ${entry_price:.6f}\n"
            f"  Current: ${current_price:.6f}\n"
            f"  Qty: {quantity:.6f}\n"
            f"  Size: ${position_size:.2f}\n"
            f"  Value: ${current_value:.2f}\n"
            f"  PnL: ${profit_loss:+.2f} ({profit_pct:+.2f}%)\n"
            f"  Slot: {row['slot_id']}\n"
            "-----------------------------"
        )

    msg = f"📊 Active Trades ({len(trade_lines)}):\n\n" + "\n".join(trade_lines)
    await _send_long_message(update, msg, trade_lines)


async def closed_trade(update, context):
    """Show all closed trades with P&L."""
    closed_df = get_closed_trades_df()

    if closed_df.empty:
        await update.message.reply_text("No closed trades found.")
        return

    # Show most recent first, limit to last 20
    closed_df = closed_df.sort_values('timestamp', ascending=False).head(20)

    trade_lines = []
    for idx, row in closed_df.iterrows():
        symbol = row['symbol']
        entry_price = float(row['entry_price']) if pd.notna(row['entry_price']) else 0
        exit_price = float(row['price'])
        profit_usd = float(row['profit_usd']) if pd.notna(row['profit_usd']) else 0
        profit_pct = float(row['profit_pct']) if pd.notna(row['profit_pct']) else 0
        exit_reason = row['exit_reason'] if pd.notna(row['exit_reason']) else 'N/A'
        emoji = "🟢" if profit_pct > 0 else "🔴" if profit_pct < 0 else "⚪"

        trade_lines.append(
            f"{emoji} {symbol}\n"
            f"  Entry: ${entry_price:.6f} → Exit: ${exit_price:.6f}\n"
            f"  PnL: ${profit_usd:+.2f} ({profit_pct:+.2f}%)\n"
            f"  Reason: {exit_reason}\n"
            f"  Time: {row['timestamp']}\n"
            "-----------------------------"
        )

    msg = f"📋 Closed Trades (last {len(trade_lines)}):\n\n" + "\n".join(trade_lines)
    await _send_long_message(update, msg, trade_lines)


async def profitable_trade(update, context):
    """
    Show ALL profitable trades — both active (with live P&L) and closed.
    Sorted by P&L% descending.
    """
    all_profits = []

    # --- Active trades with live price ---
    active_df = get_real_active_trades()
    if not active_df.empty:
        for idx, row in active_df.iterrows():
            symbol = row['symbol']
            entry_price = float(row['entry_price'])
            quantity = float(row['quantity'])
            position_size = float(row['position_size_usd'])

            current_price = await fetch_price(symbol)
            if current_price is None:
                current_price = entry_price

            pnl_usd = (current_price - entry_price) * quantity
            pnl_pct = ((current_price - entry_price) / entry_price) * 100

            if pnl_pct > 0:
                all_profits.append({
                    'symbol': symbol,
                    'type': '🔵 ACTIVE',
                    'entry': entry_price,
                    'exit': current_price,
                    'pnl_usd': pnl_usd,
                    'pnl_pct': pnl_pct,
                    'size': position_size,
                })

    # --- Closed profitable trades ---
    closed_df = get_closed_trades_df()
    if not closed_df.empty:
        for idx, row in closed_df.iterrows():
            profit_pct = float(row['profit_pct']) if pd.notna(row['profit_pct']) else 0
            profit_usd = float(row['profit_usd']) if pd.notna(row['profit_usd']) else 0

            if profit_pct > 0:
                all_profits.append({
                    'symbol': row['symbol'],
                    'type': '✅ CLOSED',
                    'entry': float(row['entry_price']),
                    'exit': float(row['price']),
                    'pnl_usd': profit_usd,
                    'pnl_pct': profit_pct,
                    'size': float(row['position_size_usd']),
                })

    if not all_profits:
        await update.message.reply_text("No profitable trades found.")
        return

    # Sort by P&L % descending
    all_profits.sort(key=lambda x: x['pnl_pct'], reverse=True)

    total_profit_usd = sum(t['pnl_usd'] for t in all_profits)

    trade_lines = []
    for t in all_profits:
        trade_lines.append(
            f"🟢 {t['symbol']} [{t['type']}]\n"
            f"  Entry: ${t['entry']:.6f} → Exit: ${t['exit']:.6f}\n"
            f"  PnL: ${t['pnl_usd']:+.2f} ({t['pnl_pct']:+.2f}%)\n"
            f"  Size: ${t['size']:.2f}\n"
            "-----------------------------"
        )

    header = (
        f"📈 All Profitable Trades ({len(all_profits)}):\n"
        f"💰 Total Profit: ${total_profit_usd:+.2f}\n\n"
    )
    msg = header + "\n".join(trade_lines)
    await _send_long_message(update, msg, trade_lines, header)


async def loss_trade(update, context):
    """
    Show ALL loss trades — both active (with live P&L) and closed.
    Sorted by P&L% ascending (worst first).
    """
    all_losses = []

    # --- Active trades with live price ---
    active_df = get_real_active_trades()
    if not active_df.empty:
        for idx, row in active_df.iterrows():
            symbol = row['symbol']
            entry_price = float(row['entry_price'])
            quantity = float(row['quantity'])
            position_size = float(row['position_size_usd'])

            current_price = await fetch_price(symbol)
            if current_price is None:
                current_price = entry_price

            pnl_usd = (current_price - entry_price) * quantity
            pnl_pct = ((current_price - entry_price) / entry_price) * 100

            if pnl_pct < 0:
                all_losses.append({
                    'symbol': symbol,
                    'type': '🔵 ACTIVE',
                    'entry': entry_price,
                    'exit': current_price,
                    'pnl_usd': pnl_usd,
                    'pnl_pct': pnl_pct,
                    'size': position_size,
                })

    # --- Closed loss trades ---
    closed_df = get_closed_trades_df()
    if not closed_df.empty:
        for idx, row in closed_df.iterrows():
            profit_pct = float(row['profit_pct']) if pd.notna(row['profit_pct']) else 0
            profit_usd = float(row['profit_usd']) if pd.notna(row['profit_usd']) else 0

            if profit_pct < 0:
                all_losses.append({
                    'symbol': row['symbol'],
                    'type': '❌ CLOSED',
                    'entry': float(row['entry_price']),
                    'exit': float(row['price']),
                    'pnl_usd': profit_usd,
                    'pnl_pct': profit_pct,
                    'size': float(row['position_size_usd']),
                })

    if not all_losses:
        await update.message.reply_text("No loss trades found.")
        return

    # Sort by P&L % ascending (worst first)
    all_losses.sort(key=lambda x: x['pnl_pct'])

    total_loss_usd = sum(t['pnl_usd'] for t in all_losses)

    trade_lines = []
    for t in all_losses:
        trade_lines.append(
            f"🔴 {t['symbol']} [{t['type']}]\n"
            f"  Entry: ${t['entry']:.6f} → Exit: ${t['exit']:.6f}\n"
            f"  PnL: ${t['pnl_usd']:+.2f} ({t['pnl_pct']:+.2f}%)\n"
            f"  Size: ${t['size']:.2f}\n"
            "-----------------------------"
        )

    header = (
        f"📉 All Loss Trades ({len(all_losses)}):\n"
        f"💸 Total Loss: ${total_loss_usd:+.2f}\n\n"
    )
    msg = header + "\n".join(trade_lines)
    await _send_long_message(update, msg, trade_lines, header)


async def current_value(update, context):
    """Real-time portfolio value: balance + floating P&L from active trades."""
    try:
        with open("paper_balance.json", "r") as f:
            config = json.load(f)
    except FileNotFoundError:
        await update.message.reply_text("No configuration file found.")
        return

    balance = float(config["balance"])
    initial_balance = float(config.get("initial_balance", 100.0))

    # Get truly active trades
    active_df = get_real_active_trades()
    open_pnl_total = 0.0
    active_value_total = 0.0

    if not active_df.empty:
        for idx, row in active_df.iterrows():
            symbol = row['symbol']
            quantity = float(row['quantity'])
            entry_price = float(row['entry_price'])
            position_size = float(row['position_size_usd'])

            current_price = await fetch_price(symbol)
            if current_price is None:
                current_price = entry_price

            current_val = current_price * quantity
            floating_pnl = current_val - position_size
            open_pnl_total += floating_pnl
            active_value_total += current_val

    live_equity = balance + open_pnl_total
    total_return = ((live_equity - initial_balance) / initial_balance) * 100

    msg = (
        f"📊 *Real-Time Portfolio Value*\n\n"
        f"• Initial Balance: ${initial_balance:.2f}\n"
        f"• Cash Balance: ${balance:.2f}\n"
        f"• Open Positions Value: ${active_value_total:.2f}\n"
        f"• Floating PnL: ${open_pnl_total:+.2f}\n"
        f"------------------------------------\n"
        f"💰 *Total Live Equity:* ${live_equity:.2f}\n"
        f"📈 *Total Return:* {total_return:+.2f}%"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def left_balance(update, context):
    """Show available balance and slot info."""
    try:
        with open("paper_balance.json", "r") as f:
            config = json.load(f)
    except FileNotFoundError:
        await update.message.reply_text("No configuration file found.")
        return

    balance = float(config["balance"])
    slot_value = float(config.get("slot_value", balance / 4))
    active_count = int(config.get("active_trades", 0))
    max_slots = 4
    free_slots = max_slots - active_count

    msg = (
        f"💰 *Account Balance*\n\n"
        f"• Balance: ${balance:.2f}\n"
        f"• Slot Value: ${slot_value:.2f}\n"
        f"• Active Trades: {active_count}/{max_slots}\n"
        f"• Free Slots: {free_slots}\n"
        f"• Available to Trade: ${slot_value * free_slots:.2f}"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def total_trades(update, context):
    """Show total trades with breakdown."""
    try:
        df = pd.read_csv("paper_trades.csv")
    except FileNotFoundError:
        await update.message.reply_text("No trades found.")
        return

    total_entries = len(df[df['action'] == 'MARKET_BUY'])
    closed_df = df[df['status'] == 'CLOSED']
    total_closed = len(closed_df)
    active_df = get_real_active_trades()
    total_active = len(active_df)

    wins = len(closed_df[closed_df['profit_pct'] > 0]) if not closed_df.empty else 0
    losses = len(closed_df[closed_df['profit_pct'] < 0]) if not closed_df.empty else 0
    win_rate = (wins / total_closed * 100) if total_closed > 0 else 0

    msg = (
        f"📊 *Trade Summary*\n\n"
        f"• Total Entries: {total_entries}\n"
        f"• Active: {total_active}\n"
        f"• Closed: {total_closed}\n"
        f"• Wins: {wins} | Losses: {losses}\n"
        f"• Win Rate: {win_rate:.1f}%"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def profit(update, context):
    """Show realized profit from closed trades."""
    try:
        df = pd.read_csv("paper_trades.csv")
    except FileNotFoundError:
        await update.message.reply_text("No trades found.")
        return

    closed_df = df[df['status'] == 'CLOSED']

    if closed_df.empty:
        await update.message.reply_text("No closed trades yet. Realized profit: $0.00")
        return

    total_profit = closed_df['profit_usd'].sum()
    total_wins = closed_df[closed_df['profit_usd'] > 0]['profit_usd'].sum()
    total_losses = abs(closed_df[closed_df['profit_usd'] < 0]['profit_usd'].sum())

    try:
        with open("paper_balance.json", "r") as f:
            config = json.load(f)
        initial = float(config.get("initial_balance", 100.0))
        current = float(config.get("balance", initial))
        total_return_pct = ((current - initial) / initial) * 100
    except FileNotFoundError:
        total_return_pct = 0.0

    profit_factor = (total_wins / total_losses) if total_losses > 0 else float('inf')

    msg = (
        f"💵 *Realized Profit*\n\n"
        f"• Total Realized: ${total_profit:+.2f}\n"
        f"• Gross Wins: ${total_wins:.2f}\n"
        f"• Gross Losses: -${total_losses:.2f}\n"
        f"• Profit Factor: {profit_factor:.2f}\n"
        f"• Total Return: {total_return_pct:+.2f}%"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def stats(update, context):
    """Comprehensive trading statistics."""
    try:
        df = pd.read_csv("paper_trades.csv")
    except FileNotFoundError:
        await update.message.reply_text("No trades found.")
        return

    try:
        with open("paper_balance.json", "r") as f:
            config = json.load(f)
        initial = float(config.get("initial_balance", 100.0))
        current = float(config.get("balance", initial))
    except FileNotFoundError:
        initial = 100.0
        current = 100.0

    closed_df = df[df['status'] == 'CLOSED']
    active_df = get_real_active_trades()

    total_closed = len(closed_df)
    total_active = len(active_df)

    if total_closed == 0:
        msg = (
            f"📊 *Trading Statistics*\n\n"
            f"• Balance: ${current:.2f}\n"
            f"• Active Trades: {total_active}\n"
            f"• No closed trades yet."
        )
        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    wins = closed_df[closed_df['profit_pct'] > 0]
    losses = closed_df[closed_df['profit_pct'] < 0]
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = (win_count / total_closed * 100)

    total_pnl = closed_df['profit_usd'].sum()
    avg_win_pct = wins['profit_pct'].mean() if not wins.empty else 0
    avg_loss_pct = losses['profit_pct'].mean() if not losses.empty else 0
    avg_pnl_usd = closed_df['profit_usd'].mean()

    best_trade = closed_df.loc[closed_df['profit_pct'].idxmax()]
    worst_trade = closed_df.loc[closed_df['profit_pct'].idxmin()]

    gross_wins = wins['profit_usd'].sum() if not wins.empty else 0
    gross_losses = abs(losses['profit_usd'].sum()) if not losses.empty else 0
    profit_factor = (gross_wins / gross_losses) if gross_losses > 0 else float('inf')

    total_return = ((current - initial) / initial) * 100

    msg = (
        f"📊 *Complete Trading Statistics*\n\n"
        f"💰 *Account*\n"
        f"  Initial: ${initial:.2f}\n"
        f"  Current: ${current:.2f}\n"
        f"  Return: {total_return:+.2f}%\n\n"
        f"📈 *Trades*\n"
        f"  Total Closed: {total_closed}\n"
        f"  Active: {total_active}\n"
        f"  Wins: {win_count} | Losses: {loss_count}\n"
        f"  Win Rate: {win_rate:.1f}%\n\n"
        f"💵 *P&L*\n"
        f"  Total Realized: ${total_pnl:+.2f}\n"
        f"  Avg Win: {avg_win_pct:+.2f}%\n"
        f"  Avg Loss: {avg_loss_pct:+.2f}%\n"
        f"  Avg PnL/Trade: ${avg_pnl_usd:+.4f}\n"
        f"  Profit Factor: {profit_factor:.2f}\n\n"
        f"🏆 *Best Trade*\n"
        f"  {best_trade['symbol']}: {float(best_trade['profit_pct']):+.2f}% (${float(best_trade['profit_usd']):+.2f})\n\n"
        f"💀 *Worst Trade*\n"
        f"  {worst_trade['symbol']}: {float(worst_trade['profit_pct']):+.2f}% (${float(worst_trade['profit_usd']):+.2f})"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def _send_long_message(update, full_msg, trade_lines, header=""):
    """Helper to split long messages for Telegram's 4096 char limit."""
    if len(full_msg) < 4000:
        await update.message.reply_text(full_msg)
    else:
        # Send header first, then individual trades
        if header:
            await update.message.reply_text(header)
        for trade_msg in trade_lines:
            await update.message.reply_text(trade_msg)


async def call_message(update, context):
    message = update.message.text.strip()
    handlers = {
        "Active Trades": active_trade,
        "Closed Trades": closed_trade,
        "Close Trades": closed_trade,       # backward compat
        "Profitable Trades": profitable_trade,
        "Loss Trades": loss_trade,
        "Current Value": current_value,
        "Current value": current_value,     # backward compat
        "Left Balance": left_balance,
        "Total Trades": total_trades,
        "Realized Profit": profit,
        "Stats": stats,
    }

    handler = handlers.get(message)
    if handler:
        await handler(update, context)
    else:
        await update.message.reply_text("Unknown option. Use /start to see available commands.")


async def start_telegram_bot():
    print("Starting Telegram Bot...")
    app = ApplicationBuilder().token(bot_token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, call_message))
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(start_telegram_bot())
    