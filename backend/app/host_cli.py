"""Host service mailbox. Only the host service performs privileged operations."""

import sys
import time

from app.db.session import get_session_factory
from app.services.preferences import read_preference, write_preference


def main() -> None:
    with get_session_factory()() as session:
        operation = read_preference(session, "host_operation")
        match sys.argv[1:]:
            case ["take"] if operation.get("status") == "queued":
                write_preference(session, "host_operation", operation | {
                    "status": "running", "timestamp": time.time(),
                })
                print(operation["action"], operation.get("domain", ""), sep="\t")
            case ["finish", ("success" | "failed") as status, message]:
                write_preference(session, "host_operation", operation | {
                    "status": status, "message": message, "timestamp": time.time(),
                })


if __name__ == "__main__":
    main()
