"""Put your API key into .env without showing it on screen.

Run:  python setup_env.py
The key you type is hidden, is written only to .env (which git ignores), and is then tested with one small call.
"""
import getpass
import re
import shutil
from pathlib import Path

KEY_NAMES = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}


def set_env_value(path, name: str, value: str) -> None:
    """Set NAME=value in an env file: replace the line if it exists, otherwise add it. Other lines stay as they are."""
    p = Path(path)
    lines = p.read_text(encoding="utf8").splitlines() if p.exists() else []
    out, done = [], False
    for line in lines:
        if re.match(rf"^\s*{re.escape(name)}\s*=", line):
            out.append(f"{name}={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{name}={value}")
    p.write_text("\n".join(out) + "\n", encoding="utf8")


def main() -> None:
    path = Path(".env")
    if not path.exists():
        shutil.copy(".env.example", path)
    provider = input("Which provider are you using, groq or gemini? [groq]: ").strip().lower() or "groq"
    if provider not in KEY_NAMES:
        raise SystemExit("Please type groq or gemini. Nothing was changed.")
    key = getpass.getpass(f"Paste your {provider} API key (nothing shows as you type), then press Enter: ").strip()
    if not key:
        raise SystemExit("No key entered. Nothing was changed.")
    set_env_value(path, "LLM_PROVIDER", provider)
    set_env_value(path, KEY_NAMES[provider], key)
    print(f"Saved to {path.resolve()}")
    print("Testing the key with one small request...")
    from dotenv import load_dotenv

    load_dotenv(override=True)
    import llm

    try:
        print("The model answered:", llm.ask("Reply with the single word OK.", temperature=0))
    except Exception as err:
        print(f"The key was saved, but the test request failed: {type(err).__name__}: {str(err)[:200]}")


if __name__ == "__main__":
    main()
