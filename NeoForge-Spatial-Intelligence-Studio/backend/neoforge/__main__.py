"""Run: python -m neoforge  (starts the local server)"""
import os
import sys

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("NEOFORGE_PORT", sys.argv[1] if len(sys.argv) > 1 else 8765))
    uvicorn.run("neoforge.main:app", host=os.environ.get("NEOFORGE_HOST", "127.0.0.1"), port=port, log_level="warning")
