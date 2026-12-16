"""One-shot database initialization or upgrade. Run before the application pods."""
import os

from .settings import installation, verify_database
from .store import SCHEMA, Store


def main():
    tenant, production = installation("admin")
    if not production:
        raise SystemExit("The migration command requires RB_ENV=production")
    database = os.environ["RB_DATABASE"]
    verify_database(database)
    store = Store(database, tenant, production=True, initialize=True)
    try:
        store.check_schema()
        print(f"Schema {SCHEMA} ready, catalog revision {store.read()['revision']}")
    finally:
        store.close()


if __name__ == "__main__":
    main()
