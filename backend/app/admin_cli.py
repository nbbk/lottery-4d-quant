"""Set the initial web account from a terminal on the deployment host."""

from getpass import getpass
import argparse
import sys

from app.db.session import get_session_factory
from app.services.admin_auth import hash_password
from app.services.preferences import write_preference


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user")
    parser.add_argument("--stdin", action="store_true")
    args = parser.parse_args()
    if args.stdin and not args.user:
        parser.error("--stdin requires --user")
    username = (args.user or input("Administrator username: ")).strip()
    password = sys.stdin.readline().rstrip("\r\n") if args.stdin else getpass("New password (12–128 characters): ")
    if not 1 <= len(username) <= 64 or not 12 <= len(password) <= 128:
        raise SystemExit("Invalid username or password length.")
    if not args.stdin and password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    with get_session_factory()() as session:
        write_preference(session, "account", {
            "username": username, "password_hash": hash_password(password)
        })
    print("Administrator account saved. Old browser sessions are invalidated.")


if __name__ == "__main__":
    main()
