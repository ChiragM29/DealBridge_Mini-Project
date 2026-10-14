"""Step 0 Streamlit app: type a question, get an LLM reply, keep a small history in SQLite.

Run:  streamlit run app.py
"""
import sqlite3

import streamlit as st

from llm import ask

DB = "dealbridge.db"

st.set_page_config(page_title="DealBridge", page_icon=None)
st.title("DealBridge")
st.caption("Step 0: Streamlit + LLM + SQLite working together")


def db():
    con = sqlite3.connect(DB)
    con.execute(
        "CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY, question TEXT, answer TEXT, "
        "created TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    return con


question = st.text_area("Ask something about a deal", "Explain what a 15% discount with 90-day payment does to profit.")

if st.button("Ask"):
    if not question.strip():
        st.error("Enter a question first")
    else:
        try:
            with st.spinner("Thinking..."):
                answer = ask(question)
            st.write(answer)
            with db() as con:
                con.execute("INSERT INTO chats (question, answer) VALUES (?, ?)", (question, answer))
        except Exception as e:  # show setup problems (e.g. missing key) clearly
            st.error(str(e))

st.subheader("History")
with db() as con:
    rows = con.execute("SELECT created, question FROM chats ORDER BY id DESC LIMIT 5").fetchall()
for created, q in rows:
    st.write(f"{created} - {q}")
if not rows:
    st.write("Nothing yet.")
