"""Admin command: create a staff account.

    python -m app.cli seed --email r@example.com --password ... [--role recruiter]

Staff accounts have no sign-up endpoint by design (candidates come in through
invites, staff are provisioned by an operator), so this is the only way in.
"""

from __future__ import annotations

import argparse
import asyncio

from app.config import get_settings
from app.db.models import User
from app.db.session import make_engine, make_sessionmaker
from app.domain.enums import UserRole
from app.security.password import hash_password


async def seed(email: str, password: str, role: str, name: str) -> None:
    settings = get_settings()
    engine = make_engine(settings)
    async with make_sessionmaker(engine)() as db:
        db.add(
            User(
                email=email,
                password_hash=hash_password(password),
                role=UserRole(role),
                full_name=name,
            )
        )
        await db.commit()
    await engine.dispose()
    print(f"created {role} {email}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--email", required=True)
    s.add_argument("--password", required=True)
    s.add_argument("--role", default="recruiter", choices=["recruiter", "hiring_manager"])
    s.add_argument("--name", default="Demo Recruiter")
    args = parser.parse_args()
    if args.command == "seed":
        asyncio.run(seed(args.email, args.password, args.role, args.name))


if __name__ == "__main__":
    main()
