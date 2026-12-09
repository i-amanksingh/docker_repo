import asyncio
import requests
import ssl 
import csv
import time
import aiohttp
from typing import Dict, List, Optional
from dotenv import load_dotenv
import os
import time
import hmac
import hashlib
from urllib.parse import urlencode
from trade_logging import Trade_Logging


load_dotenv()
MEXC_API_KEY = os.getenv("MEXC_API_KEY")
MEXC_SECRET_KEY = os.getenv("MEXC_SECRET_KEY")

class api_data:
    def __init__(self):
        self.base_url = "https://api.mexc.com"
        self.coingecko_base_url = "https://api.coingecko.com"
        self.rate_limit_delay = 0.1
        self.session = None
        self.last_request_time = 0  
        self.trade_logging = Trade_Logging()     
              
    async def __aenter__(self):
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        
        connector = aiohttp.TCPConnector(ssl=ssl_context)
        self.session = aiohttp.ClientSession(
            connector=connector,
            headers={"Accept-Encoding": "gzip, deflate"},
        )
        return self
    
    async def __aexit__(self ,exc_type, exc, tb):
        if self.session:
            await self.session.close()

    async def _rate_limit(self):
        """Apply rate limiting"""
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        if time_since_last < self.rate_limit_delay:
            await asyncio.sleep(self.rate_limit_delay - time_since_last)
        self.last_request_time = time.time()

    async def _make_request(
        self, endpoint: str, params: Dict = None, headers: Dict = None, 
        method: str = "GET"):
        
        """Make API request with rate limiting, timeouts, retries, and session healing"""
        await self._rate_limit()

        url = endpoint if endpoint.startswith("http") else f"{self.base_url}{endpoint}"
        
        async def ensure_session():
            if not self.session or self.session.closed:
                print(f"⚠️ Session closed, creating new session for {endpoint}")
                ssl_context = ssl.create_default_context()
                ssl_context.check_hostname = False
                ssl_context.verify_mode = ssl.CERT_NONE
                connector = aiohttp.TCPConnector(ssl=ssl_context, limit=100, ttl_dns_cache=60)
                timeout = aiohttp.ClientTimeout(total=3.0, connect=1.0, sock_read=2.0)
                self.session = aiohttp.ClientSession(
                    connector=connector,
                    timeout=timeout,
                    headers={"Accept-Encoding": "gzip, deflate"},
                )

        retries = 2
        backoff = 0.15
        for attempt in range(retries + 1):
            try:
                await ensure_session()
                
                if method == "GET":
                    async with self.session.get(url, params=params, headers=headers) as response:
                        text = await response.text()
                        if response.status == 200:                    
                            return await response.json()
                        else:
                            print(f"API Error {response.status}: {endpoint} | Response: {text}")
                            
                elif method == "POST":
                    async with self.session.post(url, headers=headers) as response:
                        text = await response.text()
                        if response.status == 200:
                            return await response.json()
                        else:
                            print(f"API Error {response.status}: {endpoint} | Response: {text}")
                            
                elif method == "DELETE":
                    async with self.session.delete(url, headers=headers) as response:
                        text = await response.text()
                        if response.status == 200:
                            return await response.json()
                        else:
                            print(f"API Error {response.status}: {endpoint} | Response: {text}")

                # Retry for transient server issues
                if response.status in (429, 500, 502, 503, 504):
                    print(f"API {response.status} for {endpoint}, retrying...")
                    await asyncio.sleep(backoff * (attempt + 1))
                    continue

                print(f"API Error {response.status}: {endpoint} ")
                return None

            except Exception as e:
                err = str(e).lower()
                if any(x in err for x in ["timeout", "session is closed", "connector"]):
                    try:
                        if self.session and not self.session.closed:
                            await self.session.close()
                    except Exception:
                        pass
                    self.session = None
                    if attempt < retries:
                        await asyncio.sleep(backoff * (attempt + 1))
                        continue
                print(f"Request error: {e}")
                return None
        return None

    async def fetch_top_symbol(self, limit : int = 1000):
        endpoint = "/api/v3/ticker/24hr"
        url = endpoint

        try:
            data = await self._make_request(url) 
            usdt_symbols = [
                {
                    'symbol': item['symbol'],
                    'price': float(item['lastPrice']),
                    'priceChangePercent': float(item['priceChangePercent']),
                    'volume': float(item['volume']),
                    'quoteVolume': float(item['quoteVolume'])
                }
                for item in data
                if item['symbol'].endswith('USDT') and float(item['volume']) > 10000
            ]      
                      
            usdt_symbols.sort(key=lambda x: x['priceChangePercent'], reverse=True)
            return usdt_symbols
        except Exception as e:
            print(f"Error getting top volume symbols: {e}")
            return []

    async def get_trade_data(self,symbol ,limit):
        endpoint = "/api/v3/trades"
        params={
            "symbol": symbol, 
             "limit": limit
                }
        try:
            data = await self._make_request(endpoint=endpoint, params=params)
            return data
        except Exception as e:
            print(e)

    async def fetch_ohlcv(self, symbol, interval, start_time=None, end_time=None, limit=500):
        endpoint ="/api/v3/klines"
        params = {
                    'symbol': symbol,
                    'interval': interval,
                    'limit': min(limit, 500) 
                }
        
        if start_time:
            params["startTime"] = start_time
        if end_time:
            params["endTime"] = end_time
            
        try:
            data = await self._make_request(endpoint=endpoint , params=params)
            # Check for API error code
            if isinstance(data, dict) and data.get("code") is not None:
                print(f"No {interval} kline for {symbol}, error: {data.get('msg')}")
                return None

            if not isinstance(data, list) or len(data) < 20:
                print(f"No {interval} kline for {symbol}")
                return None
            
            return data
        
        except Exception as e:
            print(f"Error fetching {symbol}: {e}")
            return None
        
    async def fetch_orderbook(self,symbol,limit):
        endpoint = "/api/v3/depth"
        params = {
                    'symbol': symbol,
                    'limit': limit
                }
        try:
            data = await self._make_request(endpoint=endpoint , params= params)
            return data
        except Exception as e:
            print(f"Error fetching {symbol}: {e}")
            return None
        
    async def get_account_balance(self):
        """Return USDT balance from MEXC account.

        NOTE: In this project we run in paper mode, so this should not be
        required. If API keys are missing, we raise a clear error instead of
        crashing with a NoneType.encode AttributeError.
        """
        if not MEXC_API_KEY or not MEXC_SECRET_KEY:
            raise RuntimeError("MEXC_API_KEY / MEXC_SECRET_KEY not set; real account balance is unavailable.")

        endpoint = "/api/v3/account/"
        
        timestamp = int(time.time() * 1000)
        
        query = f"timestamp={timestamp}"
        
        signature = hmac.new(
            MEXC_SECRET_KEY.encode('utf-8'),
            query.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        url = f"{endpoint}?{query}&signature={signature}"
        
        headers = {
            "Accept-Encoding": "gzip, deflate",
            "X-MEXC-APIKEY": MEXC_API_KEY
        }
        
        data = await self._make_request(endpoint=url , headers= headers)
        if not data or "balances" not in data:
            raise RuntimeError("Failed to fetch account balances from MEXC API.")
        
        usdt_balance = next(
            (item for item in data['balances'] if item['asset'] == 'USDT'),
            None
        )
        if not usdt_balance:
            raise RuntimeError("USDT balance not found in MEXC account response.")
        
        return usdt_balance['free']
            
    async def place_order(self, symbol_name, side, order_type, quantity, price=None, stop_price=None):
        params = {
            "symbol": symbol_name,
            "side": side,
            "type": order_type,
            "quantity": quantity,
            "timestamp": int(time.time() * 1000),
        }

        # Add price/stopPrice only if applicable
        if price is not None:
            params["price"] = price
        if stop_price is not None:
            params["stopPrice"] = stop_price

        query_string = urlencode(params)
        signature = hmac.new(
            MEXC_SECRET_KEY.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        signed_url = f"/api/v3/order?{query_string}&signature={signature}"

        headers = {
            "Accept-Encoding": "gzip, deflate",
            "X-MEXC-APIKEY": MEXC_API_KEY,
            "Content-Type": "application/json"
        }

        data = await self._make_request(endpoint=signed_url, headers=headers, method='POST')
        return data

    async def get_tickers(self, symbol_name):
        endpoint = "/api/v3/ticker/price"
        params = {"symbol": symbol_name}

        fetch_tickers = await self._make_request(endpoint=endpoint, params=params)
        
        # Ensure valid response
        if not fetch_tickers or "price" not in fetch_tickers:
            return None
        
        return fetch_tickers

    async def get_futures_detail(self, symbol):
        """Get futures contract detail from MEXC Futures API.
        Returns dict with max_leverage or None.
        """
        try:
            # MEXC futures uses BTC_USDT format
            futures_symbol = symbol.replace('USDT', '_USDT') if 'USDT' in symbol else symbol
            url = f"https://contract.mexc.com/api/v1/contract/detail?symbol={futures_symbol}"

            async def ensure_session():
                if not self.session or self.session.closed:
                    ssl_context = ssl.create_default_context()
                    ssl_context.check_hostname = False
                    ssl_context.verify_mode = ssl.CERT_NONE
                    connector = aiohttp.TCPConnector(ssl=ssl_context)
                    self.session = aiohttp.ClientSession(connector=connector)

            await ensure_session()

            async with self.session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    if data.get('success') and data.get('data'):
                        contract = data['data']
                        # Prefer country-specific leverage limit over global max
                        true_leverage = int(
                            contract.get('countryConfigContractMaxLeverage')
                            or contract.get('maxLeverage', 200)
                        )
                        return {
                            'max_leverage': true_leverage,
                            'symbol': symbol
                        }
            return None
        except Exception as e:
            print(f"Futures detail error for {symbol}: {e}")
            return None
    
    async def check_trailing_sl(self, symbol_name, buy_price, quantity, trail_percent=1.0, breakeven_trigger=1.5):
            """
            Trailing Stop-Loss + Breakeven Logic
            - Moves SL up dynamically as price rises
            - Once profit ≥ breakeven_trigger%, SL is moved to breakeven (buy_price)
            """
            highest_price = buy_price
            sl_price = buy_price * (1 - 2.0/ 100)
            moved_to_breakeven = False

            print(f"🎯 Started trailing SL for {symbol_name}")
            print(f"Initial SL = {sl_price:.4f} ({trail_percent}% below {buy_price:.4f})")

            while True:
                ticker = await self.get_tickers(symbol_name)
                current_price = float(ticker["price"])

                # 🟢 Update highest price and trail stop
                if current_price > highest_price:
                    highest_price = current_price
                    new_sl = highest_price * (1 - trail_percent / 100)

                    if new_sl > sl_price:
                        sl_price = new_sl
                        print(f"⬆️ Trailing SL moved up to {sl_price:.4f} (new high {highest_price:.4f})")

                # 💰 Move SL to breakeven when profit exceeds threshold
                profit_pct = ((current_price - buy_price) / buy_price) * 100
                if not moved_to_breakeven and profit_pct >= breakeven_trigger:
                    if sl_price < buy_price:  # only move up, not down
                        sl_price = buy_price
                        moved_to_breakeven = True
                        print(f"🔒 SL moved to breakeven at {sl_price:.4f} (profit {profit_pct:.2f}%)")

                # 🔴 Trigger Stop-Loss
                if current_price <= sl_price:
                    print(f"⚠️ Stop loss triggered for {symbol_name} at {current_price:.4f}")
                    order = await self.place_order(
                        symbol_name,
                        side="SELL",
                        order_type="MARKET",
                        quantity=quantity
                    )
                    if order and "orderId" in order:
                        print(f"✅ MARKET SELL executed for {symbol_name} at {current_price:.4f}")
                        pnl_amount = (current_price - buy_price) * quantity
                        pnl_pct = ((current_price - buy_price) / buy_price) * 100
                        
                        await asyncio.to_thread(
                                self.trade_logging.log_trade,
                                symbol_name, 'SELL', current_price, quantity, pnl_pct, pnl_amount
                            )
                        
                        break

                await asyncio.sleep(1.5)

    async def cancel_order(self, symbol, order_id):
        
        endpoint = "/api/v3/order"
        timestamp = int(time.time() * 1000)

        params = {
            "symbol": symbol,
            "orderId": order_id,
            "timestamp": timestamp
        }

        query_string = urlencode(params)
        signature = hmac.new(
            MEXC_SECRET_KEY.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        url = f"{endpoint}?{query_string}&signature={signature}"

        headers = {
            "Accept-Encoding": "gzip, deflate",
            "X-MEXC-APIKEY": MEXC_API_KEY
        }

        response = await self._make_request(endpoint=url, headers=headers, method='DELETE')
        return response

    async def fetch_future_symbol(self): 
        url = "https://contract.mexc.com/api/v1/contract/detail"
        response = await self._make_request(endpoint=url)
        # if not response:
        #     return []
        # print(response)    
        data = response.get("data", [])
        
        perpetual_swaps = [
        f"{c['symbol'].split('_')[0]}USDT"  
        for c in data
        if int(c["automaticDelivery"]) == 0
    ]
        return perpetual_swaps
        
    async def get_order_status(self, symbol_name, order_id):
        endpoint = "/api/v3/order"
        timestamp = int(time.time() * 1000)
        params = {
            "symbol": symbol_name,
            "orderId": order_id,
            "timestamp": timestamp
        }
        query_string = urlencode(params)
        signature = hmac.new(
            MEXC_SECRET_KEY.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        url = f"{endpoint}?{query_string}&signature={signature}"
        headers = {
            "X-MEXC-APIKEY": MEXC_API_KEY
        }
        return await self._make_request(endpoint=url, headers=headers, method="GET")

    async def get_top_marketcap(self, pages, limit=250):
        endpoint = "/api/v3/coins/markets"

        async def ensure_session():
            if not self.session or self.session.closed:
                ssl_context = ssl.create_default_context()
                ssl_context.check_hostname = False
                ssl_context.verify_mode = ssl.CERT_NONE
                connector = aiohttp.TCPConnector(ssl=ssl_context, limit=100, ttl_dns_cache=60)
                timeout = aiohttp.ClientTimeout(total=5)
                self.session = aiohttp.ClientSession(connector=connector, timeout=timeout)

        await ensure_session()

        params = {
            "vs_currency": "usd",
            "order": "market_cap_desc",
            "per_page": limit,
            "page": pages,
            "sparkline": "false"
        }

        url = f"{self.coingecko_base_url}{endpoint}"

        for retry in range(3):  # retry up to 3 times
            async with self.session.get(url, params=params) as response:
                if response.status == 200:
                    return await response.json()

                if response.status == 429:
                    await asyncio.sleep(1.2)   # small retry delay
                    continue

                print(f"Error {response.status} on page {pages}")
                return []

        return []

# async def main():
#     async with api_data() as api:
#         # ✅ Place a MARKET SELL order
#         for _ in range(5):
#             order = await api.place_order(
#                 symbol_name="SOLUSDT",
#                 side="BUY",
#                 order_type="LIMIT",
#                 quantity=0.05,
#                 price = 100
#             )
#             print("Order response:", order)
#             order_id = order['orderId']
#             time.sleep(5)
#             # ✅ Cancel an open order (example)
#             response = await api.cancel_order("SOLUSDT", order_id=order_id)
#             print("Cancel response:", response)
#             time.sleep(3)
# asyncio.run(main())

# async def main():
#     async with api_data() as api:
#         order = await api.place_order(
#                 symbol_name="SOLUSDT",
#                 side="BUY",
#                 order_type="MARKET",
#                 quantity=0.05,
#             )
#         print("Order response:", order)
#         order_id = order['orderId']
#         time.sleep(5)
#         resp = await api.place_order("SOLUSDT", side="SELL", order_type="MARKET", quantity=0.05)
#         print("Direct SELL test:", resp)

# asyncio.run(main())
