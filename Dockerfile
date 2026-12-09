FROM python:3.12-slim

# Set the top-level working directory
WORKDIR /app

# Install dependencies first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend and frontend side-by-side so the relative path
#   os.path.join(os.path.dirname(__file__), '..', 'frontend')
# in self_api.py resolves to /app/frontend
COPY backend/ backend/
COPY frontend/ frontend/

# Copy root-level data files that main.py expects in CWD (backend/)
COPY paper_balance.json backend/paper_balance.json
COPY paper_trades.csv   backend/paper_trades.csv

# Create directories for trade logs and telegram user data
RUN mkdir -p backend/data backend/user_data

# main.py uses relative paths like paper_balance.json, paper_trades.csv,
# data/, breakout_filter.log, etc. — so CWD must be inside backend/
WORKDIR /app/backend

# FastAPI + uvicorn listens on port 8000
EXPOSE 8000

CMD ["python", "main.py"]
