"""Start the new DealBridge website.

    python serve_web.py                  then open http://localhost:8000
    set HOST=0.0.0.0 & python serve_web.py    to let a phone on the same Wi-Fi open http://<this laptop's IP>:8000

It serves the built React app (web/dist) and the API (api.py) from one place, and works from any folder, because it first moves
into the DealBridge folder (the database, the data and the rule handbooks are found from there). The old Streamlit app still runs
with: streamlit run app.py
"""
import os
import sys
from pathlib import Path

import uvicorn

HERE = Path(__file__).resolve().parent

if __name__ == "__main__":
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    uvicorn.run("api:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
