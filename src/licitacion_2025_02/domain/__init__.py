"""Núcleo de dominio independiente de la interfaz y de los formatos de archivo."""

from .period import Period, parse_period

__all__ = ["Period", "parse_period"]
