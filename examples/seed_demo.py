"""Seed public demo papers into the WeLitHub vault."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from welithub.config import get_data_paths, load_config
from welithub.db import VaultDB
from welithub.demo import seed_demo_data


def main() -> None:
    db = VaultDB(get_data_paths(load_config()))
    res = seed_demo_data(db, force=True)
    print("Demo seed result:", res)


if __name__ == "__main__":
    main()
