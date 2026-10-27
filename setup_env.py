"""Put your API key into .env without showing it on screen.

Run:  python setup_env.py
The key you type is hidden, is written only to .env (which git ignores), and is then tested with one small call.
"""
import getpass
import re
import shutil
import sys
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


TOKEN_SHAPE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")


def telegram_main(path: Path) -> None:
    """Save the bot token from @BotFather: typed hidden, written only to .env, never printed."""
    token = getpass.getpass("Paste the token @BotFather gave you (nothing shows as you type), then press Enter: ").strip()
    if not TOKEN_SHAPE.match(token):
        raise SystemExit("That does not look like a bot token (it is digits, a colon, then letters and digits). Nothing was changed.")
    set_env_value(path, "TELEGRAM_BOT_TOKEN", token)
    print(f"Saved to {path.resolve()}")
    try:
        import httpx

        reply = httpx.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15).json()
        print("Telegram says the bot is:", "@" + reply["result"]["username"] if reply.get("ok") else "not accepted (check the token)")
    except Exception as err:  # no internet, for example
        print(f"The token was saved, but the check with Telegram failed: {type(err).__name__}")


def main() -> None:
    path = Path(".env")
    if not path.exists():
        shutil.copy(".env.example", path)
    if sys.argv[1:] == ["--telegram"]:
        return telegram_main(path)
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
