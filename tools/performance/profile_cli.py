"""Punto de entrada estable para perfilar la CLI con cProfile."""

from __future__ import annotations

from licitacion_2025_02.cli import app


def main() -> None:
    app()


if __name__ == "__main__":
    main()
