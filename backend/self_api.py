from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uvicorn
from pydantic import BaseModel
from typing import Optional
import asyncio
import os
from starlette.middleware.base import BaseHTTPMiddleware

class NoCacheStaticMiddleware(BaseHTTPMiddleware):
    """Prevent 304 Not Modified for frontend files during development."""
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        path = request.url.path
        if "/frontend" in path or path == "/":
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

async def self_api(monitor):
    app = FastAPI()
    app.add_middleware(NoCacheStaticMiddleware)

    # --- Models ---
    class PlaceTradeRequest(BaseModel):
        symbol: str
        orderType: str
        buy_price: Optional[str] = None
        amount: str
        amountType: Optional[str] = "usdt"
        tradeMode: Optional[str] = "spot"
        leverage: Optional[int] = 1
        positionSide: Optional[str] = "long"
        tp: str
        sl: str

    class CloseTradeRequest(BaseModel):
        symbol: str
        orderType: str
        sellPrice: Optional[str] = None

    class EditOpenOrderRequest(BaseModel):
        buy_price: Optional[str] = None
        tp: Optional[str] = None
        sl: Optional[str] = None

    class AnalysisRequest(BaseModel):
        symbol: str
        resistance: str
        tp: str
        sl: str

    # --- Check Futures Symbol ---
    @app.get("/api/get-price")
    async def get_price(symbol: str):
        """Return the current market price for a symbol."""
        try:
            result = await monitor.get_symbol_price(symbol.upper())
            if result is None:
                return {"success": False, "error": "Could not fetch price"}
            return {"success": True, "price": result}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.get("/api/check-futures-symbol")
    async def check_futures_symbol(symbol: str):
        try:
            result = await monitor.check_futures_symbol(symbol)
            return result
        except Exception as e:
            return {"success": False, "error": str(e)}

    # --- Active Trades ---
    @app.get("/api/get-active-trades")
    async def get_active_trades():
        try:
            active_trades = await monitor.get_active_trades()  
            data = active_trades if active_trades else []
            if not data:
                return {"success": False, "error": "No active trades found"}
            return {"success": True, "data": data}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.get("/api/get-closed-trades")
    async def get_closed_trades():
        try:
            closed_trade = monitor.get_closed_trades()
            data = closed_trade if closed_trade else []
            if not data:
                return {"success": False, "error": "No closed trades found"}
            return {"success": True, "data": data}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.post("/api/place-trade")
    async def place_trade(data: PlaceTradeRequest):
        try:
            place_trade_data = {
                "symbol": data.symbol,
                "orderType": data.orderType,
                "buy_price": data.buy_price,
                "amount": data.amount,
                "tp": data.tp,
                "sl": data.sl
            }
            result = await monitor.place_trade(place_trade_data)
            if not result.get("success"):
                return {"success": False, "error": result.get("error", "Failed to place trade")}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}
        
    @app.post("/api/future/place-trade")
    async def future_place_trade(data: PlaceTradeRequest):
        try:
            place_trade_data = {
                "symbol": data.symbol,
                "orderType": data.orderType,
                "tradeMode": "future",
                "leverage": data.leverage,
                "positionSide": data.positionSide,
                "buy_price": data.buy_price,
                "amount": data.amount,
                "amountType": data.amountType,
                "tp": data.tp,
                "sl": data.sl
            }
            result = await monitor.place_trade(place_trade_data)
            if not result.get("success"):
                return {"success": False, "error": result.get("error", "Failed to place trade")}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}        

    @app.post("/api/close-trade")
    async def close_trade(data: CloseTradeRequest):
        try:
            close_trade_data = {
                "symbol": data.symbol,
                "orderType": data.orderType,
                "sellPrice": data.sellPrice
            }
            result = await monitor.close_trade(close_trade_data)
            if not result.get("success"):
                return {"success": False, "error": result.get("error", "Failed to close trade")}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # --- Analysis ---
    @app.get("/api/get-analysis")
    async def get_analysis():
        try:
            data = monitor.get_active_analysis()
            if not data:
                return {"success": False, "error": "No analysis found"}
            return {"success": True, "data": data}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.post("/api/submit-analysis")
    async def submit_analysis(data: AnalysisRequest):
        try:
            analysis_data = {
                'symbol' : data.symbol,
                'resistance' : data.resistance,
                'tp' : data.tp, 
                'sl' : data.sl
            }
            result = monitor.add_analysis(analysis_data)
            if not result:
                return {"success": False, "error": "Failed to submit analysis (symbol may already exist) OR symbol not available"}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.delete("/api/delete-analysis/{analysis_id}")
    async def delete_analysis(analysis_id: str):
        try:
            result = monitor.delete_analysis(analysis_id)
            if not result:
                return {"success": False, "error": "Failed to delete analysis"}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}  

    # --- Open Orders ---
    @app.get("/api/get-open-orders")
    async def get_open_orders():
        try:
            data = monitor.get_open_orders()
            if not data:
                return {"success": False, "error": "No open orders"}
            return {"success": True, "data": data}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.delete("/api/cancel-open-order/{order_id}")
    async def cancel_open_order(order_id: int):
        try:
            result = monitor.cancel_open_order(order_id)
            if not result:
                return {"success": False, "error": "Failed to cancel order"}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @app.put("/api/edit-open-order/{order_id}")
    async def edit_open_order(order_id: int, data: EditOpenOrderRequest):
        try:
            edit_data = {}
            if data.buy_price is not None:
                edit_data['buy_price'] = data.buy_price
            if data.tp is not None:
                edit_data['tp'] = data.tp
            if data.sl is not None:
                edit_data['sl'] = data.sl
            result = monitor.edit_open_order(order_id, edit_data)
            if not result:
                return {"success": False, "error": "Failed to edit order"}
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    frontend_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'frontend')
    
    if os.path.isdir(frontend_dir):
        # Serve all static assets under /frontend
        app.mount("/frontend", StaticFiles(directory=frontend_dir), name="frontend")

        index1_path = os.path.join(frontend_dir, "index1.html")

        @app.get("/", include_in_schema=False)
        async def serve_root():
            """Serve the main frontend file on the same FastAPI port."""
            return FileResponse(index1_path)

        @app.get("/frontend", include_in_schema=False)
        async def serve_frontend():
            """Serve the main frontend file under /frontend as well."""
            return FileResponse(index1_path)

    return app