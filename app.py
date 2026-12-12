import os
import sys
import json
import hmac
import subprocess
import threading
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = FastAPI(title="Star Cineplex Monitor")

# Lets the GitHub Pages site talk to this server.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

TZ = ZoneInfo("Asia/Dhaka")
INTERVAL = int(os.getenv("CHECK_INTERVAL_MINUTES", "30"))
API_KEY = os.getenv("API_KEY", "")

HISTORY_FILE = BASE_DIR / "monitor_history.json"

latest_output = "Waiting for first check..."
last_check = "Not checked yet"
history = []
check_lock = threading.Lock()


def require_key(x_api_key: str = Header(default="")):
    """If API_KEY is set in .env, 'Check Now' and 'Clear History'
    need the same key."""
    if API_KEY and not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Wrong or missing key")


def load_history():
    global history

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            history = json.load(file)
    except (OSError, json.JSONDecodeError):
        history = []


def save_history():
    with open(HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(history, file, indent=2)


def run_monitor():
    global latest_output, last_check, history

    if not check_lock.acquire(blocking=False):
        return

    try:
        try:
            result = subprocess.run(
                [sys.executable, str(BASE_DIR / "monitor_once.py")],
                capture_output=True,
                text=True,
                timeout=120,
                cwd=BASE_DIR,
            )

            output = result.stdout + result.stderr

            if result.returncode != 0:
                output += f"\nMonitor exited with code {result.returncode}"

        except Exception as error:
            output = f"Monitor error: {error}"

        latest_output = output
        last_check = datetime.now(TZ).strftime("%Y-%m-%d %I:%M:%S %p")

        status_line = next(
            (
                line.strip()
                for line in output.splitlines()
                if line.strip().startswith("Status:")
            ),
            "Status: UNKNOWN",
        )

        entry = {
            "time": last_check,
            "status": status_line.replace("Status:", "").strip(),
            "output": output,
        }

        history.insert(0, entry)
        history = history[:100]
        save_history()

    finally:
        check_lock.release()


scheduler = BackgroundScheduler(timezone=TZ)


@app.on_event("startup")
def start_scheduler():
    global latest_output, last_check
    load_history()

    if history:
        latest_output = history[0]["output"]
        last_check = history[0]["time"]

    scheduler.add_job(
        run_monitor,
        "interval",
        minutes=INTERVAL,
        id="movie_monitor",
        max_instances=1,
        replace_existing=True,
    )

    scheduler.start()


@app.on_event("shutdown")
def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown()


@app.get("/")
def dashboard():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/status")
def status():
    return {"output": latest_output, "last_check": last_check}


@app.get("/history")
def get_history():
    return {"history": history}


@app.delete("/history", dependencies=[Depends(require_key)])
def delete_history():
    global history

    history = []
    save_history()

    return {"success": True}


@app.post("/check", dependencies=[Depends(require_key)])
def check_now():
    run_monitor()

    return {"output": latest_output, "last_check": last_check}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
