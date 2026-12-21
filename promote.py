import sys
from store import db

if __name__ == "__main__":
    with db() as conn:
        if conn.execute("UPDATE users SET role='admin' WHERE email=?", (sys.argv[1].lower(),)).rowcount != 1:
            raise SystemExit("Register the account first")
        print("Promoted. Existing tokens now have admin access.")
