"""Step 0 check: does the API key work, and can we get JSON back?

Run:  python check_llm.py
"""
from llm import ask, ask_json

print("1) Plain reply")
print(ask("In one sentence, what is a B2B sales deal?"))

print("\n2) JSON reply (this is how agents will send offers)")
offer = ask_json(
    "A seller offers 50 laptops. Make up a realistic offer with the keys "
    "price_per_unit (number, INR), discount_percent (number), advance_percent (number), "
    "payment_days (integer)."
)
print(offer)

assert isinstance(offer, dict) and "price_per_unit" in offer, "JSON did not have the expected keys"
print("\nStep 0 LLM check passed.")

