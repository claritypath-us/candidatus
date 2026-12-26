"""Command line: set up the database, create the first administrator, run the server."""

import argparse
import json
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from candidatus.config import get_settings
from candidatus.db import get_engine
from candidatus.enums import Role
from candidatus.models import User
from candidatus.schemas import UserCreate
from candidatus.services import auth, terms


def migrate(revision: str = "head") -> None:
    """Bring the database up to date and load the starting lists.

    Args:
        revision: The migration to stop at.
    """
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    command.upgrade(config, revision)
    with Session(get_engine()) as db, db.begin():
        added = terms.seed(db)
    print(f"Database is up to date. List entries added: {added}.")


def password_link(email: str, name: str | None, url: str) -> None:
    """Print a one-time password link, creating an administrator if a name is given.

    Args:
        email: Whose link.
        name: The new administrator's name, or None for an existing person.
        url: Where the app is reached.
    """
    with Session(get_engine()) as db, db.begin():
        if name:
            data = UserCreate(email=email, name=name, role=Role.ADMIN)
            user = auth.create_user(db, None, data)
        else:
            found = db.scalar(select(User).where(User.email == email.strip().lower()))
            if found is None:
                sys.exit(f"Nobody has the email {email}.")
            user = found
        token, expires = auth.create_link(db, None, user)
    print(f"Open this link before {expires:%Y-%m-%d %H:%M} UTC to choose a password:")
    print(f"{url.rstrip('/')}/#/password/{token}")


def serve() -> None:
    """Run the web server."""
    server = get_settings().server
    uvicorn.run(
        "candidatus.main:create_app",
        factory=True,
        host=server.host,
        port=server.port,
        access_log=False,
    )


def main() -> None:
    """Read the command line and run one command."""
    server = get_settings().server
    parser = argparse.ArgumentParser(prog="candidatus", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database")
    commands.add_parser("serve", help="run the web server")
    commands.add_parser("openapi", help="print the API description as JSON")
    admin = commands.add_parser("create-admin", help="add an administrator, print their link")
    admin.add_argument("email")
    admin.add_argument("name")
    reset = commands.add_parser("reset-link", help="print a new password link for someone")
    reset.add_argument("email")
    for each in (admin, reset):
        each.add_argument(
            "--url",
            default=f"http://{server.host}:{server.port}{server.base_path}",
            help="address the app is reached at (default: %(default)s)",
        )
    options = parser.parse_args()
    if options.command == "migrate":
        migrate()
    elif options.command == "serve":
        serve()
    elif options.command == "openapi":
        from candidatus.main import create_app  # noqa: PLC0415 - slow, and only needed here

        print(json.dumps(create_app().openapi(), indent=2))
    else:
        password_link(options.email, getattr(options, "name", None), options.url)
