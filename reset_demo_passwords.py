"""Give the twelve starting accounts very simple passwords: the username followed by 123 (sales -> sales123), so nothing has to be looked up.

A new database starts with random passwords, which are hard to type. This sets the simple ones on the starting accounts this database has (people added on the
Admin page keep their own passwords), lets those accounts straight in (no "choose your own password first"), writes the list to demo_users.txt (git-ignored)
and never prints the passwords. They are for your own computer or a private Wi-Fi, not for a copy on the internet: anyone who knows the pattern can log in, and
the lock after five wrong tries does not help against that. That is why a new database, such as the one a copy put online makes for itself, still starts
with random passwords.

    python reset_demo_passwords.py                    # every starting account, in dealbridge.db (or DEALBRIDGE_DB)
    python reset_demo_passwords.py hoysala konkan     # only these starting accounts; the others keep their passwords
"""
import os
import sys

import auth
import db


def simple_password(username: str) -> str:
    """The username followed by 123. Every starting account's is at least 8 characters long, so it passes the site's own password rule."""
    return f"{username}123"


def reset(con, out_path: str = "demo_users.txt", only=()) -> list[str]:
    """Set the simple password on each starting account that exists (or only on the ones named) and write the file, keeping the lines of
    the accounts that were not touched. Returns the usernames changed."""
    unknown = set(only) - {u for u, _, _ in auth.DEMO_USERS + auth.COMPANY_LOGINS}
    if unknown:
        raise ValueError("Not a starting account: " + ", ".join(sorted(unknown)))
    lines = ["DealBridge starting accounts (this file is git-ignored; delete it when you no longer need it)", ""]
    changed = []
    for username, _, role in auth.DEMO_USERS + auth.COMPANY_LOGINS:
        if auth.get_user(con, username) is None or (only and username not in only):
            continue
        password = simple_password(username)
        con.execute("UPDATE users SET password_hash = ?, must_change = 0 WHERE lower(username) = lower(?)", (auth.hash_password(password), username))
        kind = auth.login_note(username) if username in {u for u, _, _ in auth.COMPANY_LOGINS} else auth.ROLE_LABEL[role]
        lines.append(f"{username:12} {password:16} {kind}")
        changed.append(username)
    con.commit()
    if only and os.path.exists(out_path):
        with open(out_path, encoding="utf8") as f:
            kept = [line for line in f.read().splitlines() if not line.split() or line.split()[0] not in changed]
        lines = kept + lines[2:]
    with open(out_path, "w", encoding="utf8") as f:
        f.write("\n".join(lines) + "\n")
    return changed


def main() -> None:
    path = os.getenv("DEALBRIDGE_DB", "dealbridge.db")
    con = db.init_db(path)  # an older database gets its new columns first
    try:
        auth.add_company_logins(con)  # a company login this database does not have yet is made first
        changed = reset(con, only=sys.argv[1:])
    finally:
        con.close()
    print("Simple passwords set and written to demo_users.txt for:", ", ".join(changed) or "nobody (no starting accounts in this database)")
    print("Restart the web app if someone was locked out after wrong tries.")


if __name__ == "__main__":
    main()
