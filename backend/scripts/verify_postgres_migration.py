"""Read-only, canonical per-field comparison of a snapshot and PostgreSQL."""
from scripts.migrate_sqlite_to_postgres import run_cli


def main():
    return run_cli(verifier=True)


if __name__ == "__main__":
    raise SystemExit(main())
