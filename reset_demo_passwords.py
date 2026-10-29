"""Give the four demo users passwords that are easy to type on a phone: three plain lowercase words joined by hyphens, for example "olive-cloud-tiger".

The random passwords made when the database was first created (12 characters, mixed case, with - and _) are hard to type on a phone. This writes new ones to
demo_users.txt (git-ignored) and nothing else; it never prints them. They are for a demonstration on a private Wi-Fi, not for real accounts: three words from a
short list are easy to guess, and the lock after five wrong tries is the only protection against that.

    python reset_demo_passwords.py            # uses dealbridge.db (or DEALBRIDGE_DB)
"""
import os
import secrets

import auth
import db

WORDS = ("amber apple arrow badge basil beach berry birch blue bread brick cabin camel candy cedar chair cherry cloud clover coral cotton daisy dawn delta eagle ember "
         "falcon fern field flame forest frost garden ginger glass grape green harbor hazel honey iris island ivory jade jungle kiwi lake lemon lilac lime lotus maple "
         "marble meadow melon mint moon mango navy ocean olive orange otter panda pearl pepper pine plum pond poppy quartz rabbit raven river robin rose ruby saffron "
         "sage sand silver sky spring star stone sugar sunny tiger tulip velvet violet walnut willow winter yellow zebra").split()


def easy_password() -> str:
    return "-".join(secrets.choice(WORDS) for _ in range(3))


def reset(con, out_path: str = "demo_users.txt") -> list[str]:
    """Set a new easy password for each demo user that exists, and write the file. Returns the usernames changed."""
    lines = ["DealBridge demo logins (this file is git-ignored; delete it when you no longer need it)", ""]
    changed = []
    for username, _, role in auth.DEMO_USERS:
        if auth.get_user(con, username) is None:
            continue
        password = easy_password()
        con.execute("UPDATE users SET password_hash = ? WHERE lower(username) = lower(?)", (auth.hash_password(password), username))
        lines.append(f"{username:10} {password:22} {auth.ROLE_LABEL[role]}")
        changed.append(username)
    con.commit()
    with open(out_path, "w", encoding="utf8") as f:
        f.write("\n".join(lines) + "\n")
    return changed


def main() -> None:
    path = os.getenv("DEALBRIDGE_DB", "dealbridge.db")
    con = db.connect(path)
    try:
        changed = reset(con)
    finally:
        con.close()
    print("New easy passwords written to demo_users.txt for:", ", ".join(changed) or "nobody (no demo users in this database)")
    print("Open that file to read them. Restart the web app so any lock-out is cleared.")


if __name__ == "__main__":
    main()
