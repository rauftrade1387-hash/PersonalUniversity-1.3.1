import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent


def main():
    # allow: python run.py [--demo] [--port 8765]
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="reset and seed demo data")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PU_PORT", 8765)))
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    from engine import db
    if os.environ.get("PU_RESET"):
        db.init_db(force=True)
    if not db.DB_PATH.exists() or db.DB_PATH.stat().st_size < 1024:
        db.init_db()
    if a.demo:
        db.init_db(force=True)
        try:
            from tools.demo_seed import seed_demo
            seed_demo()
        except Exception as e:
            print("demo seed skipped:", e)
    import uvicorn
    print(f"Personal University → http://{a.host}:{a.port}")
    uvicorn.run("app:app", host=a.host, port=a.port, log_level="warning")

if __name__ == "__main__":
    main()
