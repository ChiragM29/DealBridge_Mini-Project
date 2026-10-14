"""Step 0 practice: SQLite from Python. Uses an in-memory database, so nothing is saved.

Run:  python sqlite_demo.py
"""
import sqlite3

con = sqlite3.connect(":memory:")
con.execute("CREATE TABLE deals (id INTEGER PRIMARY KEY, customer TEXT, value REAL, status TEXT)")

con.executemany(
    "INSERT INTO deals (customer, value, status) VALUES (?, ?, ?)",
    [("Shree Traders", 450000, "negotiating"), ("Kaveri Tech", 1200000, "closed"), ("Sai Stores", 80000, "lost")],
)
con.commit()

print("All deals:")
for row in con.execute("SELECT * FROM deals"):
    print(row)

print("\nTotal value by status:")
for row in con.execute("SELECT status, SUM(value) FROM deals GROUP BY status"):
    print(row)
