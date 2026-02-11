from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
import uvicorn
from pydantic import BaseModel
from typing import Optional
import asyncio
import os

async def self_api(monitor):
    app = FastAPI()

    # --- Models ---
    class PlaceTradeRequest(BaseModel):
        symbol: str
        orderType: str
        buy_price: Optional[str] = None
        amount: str
        amountType: Optional[str] = "usdt"
        tp: str
        sl: str

    class CloseTradeRequest(BaseModel):
        symbol: str
        orderType: str
        sellPrice: Optional[str] = None

    class AnalysisRequest(BaseModel):
        symbol: str
        resistance: str
        tp: str
        sl: str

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
                return {"success": False, "error": "Failed to submit analysis (symbol may already exist)"}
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
   
    frontend_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'frontend')
    if os.path.isdir(frontend_dir):
        app.mount("/frontend", StaticFiles(directory=frontend_dir, html=True), name="frontend")

    return app