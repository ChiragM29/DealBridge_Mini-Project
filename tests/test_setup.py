"""Smoke test: the libraries Step 0 needs can be imported. Run with: pytest"""


def test_imports():
    import dotenv, openai, pandas, sklearn, streamlit  # noqa: F401


def test_llm_module_loads():
    import llm

    assert callable(llm.ask) and callable(llm.ask_json)
