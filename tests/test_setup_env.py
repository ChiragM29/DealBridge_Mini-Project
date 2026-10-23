from setup_env import set_env_value


def test_replaces_an_existing_line_and_keeps_the_rest(tmp_path):
    f = tmp_path / ".env"
    f.write_text("# comment\nLLM_PROVIDER=groq\nGROQ_API_KEY=\nGROQ_MODEL=llama\n", encoding="utf8")
    set_env_value(f, "GROQ_API_KEY", "abc123")
    assert f.read_text(encoding="utf8").splitlines() == ["# comment", "LLM_PROVIDER=groq", "GROQ_API_KEY=abc123", "GROQ_MODEL=llama"]


def test_adds_a_missing_line(tmp_path):
    f = tmp_path / ".env"
    f.write_text("LLM_PROVIDER=groq\n", encoding="utf8")
    set_env_value(f, "GEMINI_API_KEY", "xyz")
    assert "GEMINI_API_KEY=xyz" in f.read_text(encoding="utf8").splitlines()


def test_creates_the_file_if_it_does_not_exist(tmp_path):
    f = tmp_path / ".env"
    set_env_value(f, "GROQ_API_KEY", "k")
    assert f.read_text(encoding="utf8") == "GROQ_API_KEY=k\n"


def test_does_not_touch_similar_names(tmp_path):
    f = tmp_path / ".env"
    f.write_text("MY_GROQ_API_KEY=keep\nGROQ_API_KEY=\n", encoding="utf8")
    set_env_value(f, "GROQ_API_KEY", "new")
    assert f.read_text(encoding="utf8").splitlines() == ["MY_GROQ_API_KEY=keep", "GROQ_API_KEY=new"]
