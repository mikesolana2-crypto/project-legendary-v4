"""Usage: python -m app.import_fixtures fixtures.csv"""
import sys
from database.storage import initialize
from data.fixtures import import_fixtures

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m app.import_fixtures fixtures.csv")
    initialize()
    print(import_fixtures(sys.argv[1]))
