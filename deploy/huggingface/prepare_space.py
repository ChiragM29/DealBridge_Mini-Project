"""Run once while the Hugging Face image is built (see Dockerfile): make the demo database, build the rule handbooks' search index
(fetching the small sentence model it uses) and try the credit, pricing, unusual-deal and cash-flow models on the sample data, so the
first visitor does not wait and a broken package shows in the build log, not on the website. Everything it makes is inside the image,
so every restart of the Space starts from the same clean demo data."""
import os
import time

os.environ.setdefault("DEALBRIDGE_WORKFLOW", "1")
os.environ.setdefault("DEALBRIDGE_HANDSHAKE", "1")
t0 = time.time()
import api  # noqa: E402

path = api.db_path()
api.store(path)
eng = api.engine(path)
print(f"database and negotiation engine ready in {time.time() - t0:.0f} s; rule search uses {type(eng.seller_index.embedder).__name__}")

ins = api.insights(path)
print(f"unusual-deal check: {len(ins.unusual_deals(5))} flagged among the sample deals")
f = ins.cash_forecast(ins.default_forecast_date())
print(f"cash-flow forecast: {'ok' if f['ok'] else 'not made'} ({time.time() - t0:.0f} s in all)")
