## Project Bot – Backend + Frontend + Telegram Mini App

This project is a paper‑trading/analysis tool with:

- **FastAPI backend** (serves REST APIs and the frontend)
- **Static frontend** (`frontend/index1.html`) for managing analyses and trades
- **Telegram bot** for monitoring paper trades from Telegram

Everything runs on a **single port: 8000**.

---

### 1. Prerequisites

- **Python**: 3.10 or newer
- **pip**: recent version (`python -m pip install --upgrade pip`)
- (Optional but recommended) **virtual environment** support (`venv`)

---

### 2. Setup

From the project root (`E:\short_bot\webpage\project_bot`):

```bash
# 1) Create and activate a virtual environment (recommended)
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# 2) Install dependencies
pip install -r requirements.txt
```

---

### 3. Environment variables (MEXC API)

The project can use real MEXC account data via API keys (otherwise it runs in paper mode only).

Create a `.env` file in the **backend** directory (same folder as `api1.py`) with:

```bash
MEXC_API_KEY=your_mexc_api_key_here
MEXC_SECRET_KEY=your_mexc_secret_key_here
```

If these are **not** set, real balance calls will raise a clear error, but paper trading features still work.

> Note: The Telegram bot token is currently hard‑coded in `backend/telegram_message.py`.  
> If you want to change it, edit `bot_token` in that file.

---

### 4. Running the app (`backend/main.py` entrypoint)

From the **project root** (`E:\full-stack-bot\first_webpage\webpage\project_bot`), you can start the app in either of these ways:

```bash
# Option 1: run from backend folder
cd backend
python main.py

# Option 2: run directly from project root
python backend/main.py
```

In both cases, this runs **`backend/main.py`**, which:

- Starts the FastAPI server on **http://0.0.0.0:8000**
- Background **Telegram bot**
- Background scanner and paper‑trading logic

You should see logs similar to:

- `Uvicorn running on http://0.0.0.0:8000`
- `Starting Telegram Bot...`

---

### 5. Accessing the frontend

The backend serves the frontend directly:

- **Main UI**:  
  Open your browser at **`http://127.0.0.1:8000/`**  
  This serves `frontend/index1.html` and loads:
  - CSS: `/frontend/style1.css`
  - JS: `/frontend/script1.js`

- **(Alternative) Direct static path**:  
  `http://127.0.0.1:8000/frontend/index1.html`

---

### 6. API documentation

FastAPI interactive docs (Swagger UI):

- `http://127.0.0.1:8000/docs`

Here you can test endpoints such as:

- `/api/get-active-trades`
- `/api/get-closed-trades`
- `/api/submit-analysis`
- `/api/place-trade`
- `/api/close-trade`

---

### 7. Stopping the app

In the terminal where `python main.py` is running, press:

- `Ctrl + C` (once or twice) to stop Uvicorn, the scanner, and the Telegram bot.

---

### 8. Project structure (high level)

- `backend/`
  - `main.py` – entrypoint; starts FastAPI, scanner, and Telegram bot
  - `self_api.py` – defines FastAPI routes and serves the frontend
  - `api1.py` – MEXC + market data client
  - `main2.py`, `edit_paper_breakout.py`, `edit_place_trade.py`, `trade_logging.py`, etc. – trading logic
  - `telegram_message.py` – Telegram bot for monitoring paper trades
- `frontend/`
  - `index1.html` – main frontend UI
  - `style1.css` – styles
  - `script1.js` – frontend logic calling the FastAPI backend
- `paper_balance.json`, `paper_trades.csv` – paper trading state (auto‑created)
- `requirements.txt` – Python dependencies

---

### 9. Common issues

- **Blank page / frontend not loading**
  - Make sure `python backend/main.py` is running without errors.
  - Use the URL `http://127.0.0.1:8000/` (not a file path like `file://...`).

- **Dependency errors**
  - Re‑run `pip install -r requirements.txt` in the active virtual environment.

