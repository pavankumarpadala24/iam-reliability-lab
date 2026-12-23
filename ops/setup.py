"""Create private lab configuration without overwriting an existing file."""
import os
import secrets
from pathlib import Path


def main():
    target = Path(".env")
    if target.exists():
        print("Keeping the existing .env file.")
        return
    with os.fdopen(os.open(target,os.O_CREAT | os.O_EXCL | os.O_WRONLY,0o600),"w") as output:
        for key in ["DB_PASSWORD","OBSERVER_SECRET","OPERATOR_SECRET","REVIEWER_SECRET","GRAFANA_PASSWORD"]:
            print(f"{key}={secrets.token_hex(24)}",file=output)
    print("Created .env for this lab. Keep it private.")


if __name__ == "__main__":
    main()
