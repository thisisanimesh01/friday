"""Supervised local Tavily setup and credential-free status."""

import os
import re
import subprocess
import warnings
from argparse import ArgumentParser
from getpass import GetPassWarning, getpass
from pathlib import Path
from stat import S_IMODE

from dotenv import set_key
from dotenv.parser import parse_stream


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    path = root / ".env"
    if (subprocess.run(["git", "check-ignore", "-q", "--", ".env"], cwd=root).returncode
            or subprocess.check_output(["git", "ls-files", "--", ".env"], cwd=root)):
        raise SystemExit("Setup requires an ignored and untracked .env file.")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise SystemExit("The .env path must be a regular file.")
    from friday.network.tavily_quota import initialize, ledger_path

    ledger = ledger_path()
    if args.status:
        configured = False
        if path.exists():
            with path.open() as stream:
                configured = any(item.key == "TAVILY_API_KEY" and item.value for item in parse_stream(stream))
        private = path.exists() and S_IMODE(path.stat().st_mode) == 0o600
        print(f"Tavily key configured: {'yes' if configured else 'no'}")
        print(f"Private .env: {'yes' if private else 'no'}")
        print(f"Local credit ledger exists: {'yes' if ledger.is_file() and not ledger.is_symlink() else 'no'}")
        print("Billing status requires dashboard confirmation.")
        return
    if input("Confirm Researcher is free, pay-as-you-go is disabled, and there is no paid plan or required payment method. Type yes: ").strip() != "yes":
        raise SystemExit("Setup cancelled.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            key = getpass("Tavily API key (hidden): ").strip()
        except (GetPassWarning, EOFError, KeyboardInterrupt):
            raise SystemExit("Hidden terminal input is required.") from None
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,256}", key):
        raise SystemExit("Invalid key format.")
    os.umask(0o077)
    if path.exists():
        path.chmod(0o600)
    initialize(ledger)
    set_key(str(path), "TAVILY_API_KEY", key)
    path.chmod(0o600)
    print("Tavily configured locally. Set a 900-credit limit for this key in the dashboard.")


if __name__ == "__main__":
    main()
