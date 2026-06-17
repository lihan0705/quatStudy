from __future__ import annotations

import sys

from src import fetch_market_data


def build_fetch_args(argv: list[str]) -> list[str]:
    return list(argv)


def main() -> None:
    fetch_market_data.main(build_fetch_args(sys.argv[1:]))


if __name__ == "__main__":
    main()
