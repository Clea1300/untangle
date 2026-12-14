"""Owner administration CLI.

python -m app.cli create-owner --email you@example.com
python -m app.cli reset-password --email you@example.com
python -m app.cli migrate
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import func, select

from .bootstrap import bootstrap, ensure_tenant, run_migrations
from .db import SessionLocal
from .models import User
from .security import hash_password


def _password() -> str:
    pw = getpass.getpass("New password (min 12 chars): ")
    if len(pw) < 12 or pw != getpass.getpass("Repeat password: "):
        sys.exit("Passwords must match and be at least 12 characters.")
    return pw


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="clipforge")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-owner")
    c.add_argument("--email", required=True)
    c.add_argument("--name", default="Owner")
    r = sub.add_parser("reset-password")
    r.add_argument("--email", required=True)
    sub.add_parser("migrate")
    args = ap.parse_args(argv)

    if args.cmd == "migrate":
        run_migrations()
        print("Database is at the latest migration.")
        return
    bootstrap(seed=True)
    db = SessionLocal()
    try:
        if args.cmd == "create-owner":
            if db.scalar(select(func.count(User.id)).where(User.role == "owner")):
                sys.exit("An owner already exists. Use reset-password instead.")
            t = ensure_tenant(db)
            db.add(
                User(
                    tenant_id=t.id,
                    email=args.email.strip().lower(),
                    name=args.name,
                    password_hash=hash_password(_password()),
                    role="owner",
                )
            )
            db.commit()
            print("Owner created.")
        elif args.cmd == "reset-password":
            u = db.scalar(select(User).where(func.lower(User.email) == args.email.strip().lower()))
            if not u:
                sys.exit("No such user.")
            u.password_hash = hash_password(_password())
            db.commit()
            print("Password updated.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
