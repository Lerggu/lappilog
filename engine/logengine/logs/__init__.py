"""Hirsien generointi ja hirsisääntöjen parametrit (ks. docs/LOG_RULES.md).

Huom: älä tuo builderia tähän (validate → logs.params → builder → validate olisi kehäriippuvuus).
"""
from .params import DEFAULT_PARAMS, LogRuleParams

__all__ = ["DEFAULT_PARAMS", "LogRuleParams"]
