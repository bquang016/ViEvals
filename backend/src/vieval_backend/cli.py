"""CLI for bootstrapping local admin accounts without hardcoded passwords (L06, P1-AC06)."""

from __future__ import annotations

import argparse
import os
import sys

from sqlalchemy import select

from vieval_backend.config import get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.models import User
from vieval_backend.security import hash_password


def bootstrap_user(
    *,
    username: str,
    email: str,
    password: str,
    can_read_raw_artifacts: bool = False,
    database_url: str | None = None,
) -> User:
    settings = get_settings()
    engine = build_engine(database_url or settings.database_url)
    session_factory = build_session_factory(engine)
    with session_factory() as db:
        existing = db.scalar(select(User).where(User.username == username))
        if existing is not None:
            raise ValueError(f"User {username!r} already exists.")
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(password),
            is_active=True,
            preferred_locale="vi",
            can_read_raw_artifacts=can_read_raw_artifacts,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vieval-admin", description="ViEvals Admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    boot = sub.add_parser("bootstrap-user", help="Create a local user account")
    boot.add_argument("--username", required=True)
    boot.add_argument("--email", required=True)
    boot.add_argument(
        "--password", default=None, help="Password (or set VIEVALS_BOOTSTRAP_PASSWORD)"
    )
    boot.add_argument("--can-read-raw-artifacts", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "bootstrap-user":
        pw = args.password or os.environ.get("VIEVALS_BOOTSTRAP_PASSWORD", "")
        if not pw:
            print(
                "Error: Provide --password or set VIEVALS_BOOTSTRAP_PASSWORD.",
                file=sys.stderr,
            )
            return 2
        user = bootstrap_user(
            username=args.username,
            email=args.email,
            password=pw,
            can_read_raw_artifacts=args.can_read_raw_artifacts,
        )
        print(f"Bootstrapped user id={user.id} username={user.username}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
