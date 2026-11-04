# -*- coding: utf-8 -*-
"""Plain-language parsing of the free-text number lists a planner types.

Radii, breaks and thresholds arrive as strings ("400, 800, n"). A bare
``float(token)`` turns a typo into ``could not convert string to float: 'abc'``
in the Processing log - a Python message about Python, not about the tool.
Everything here raises :class:`QgsProcessingException` naming the parameter,
the token that failed and an example of what is accepted.
"""
from __future__ import annotations

import math

from qgis.core import QgsProcessingException

#: Tokens that mean "global radius" in space syntax.
GLOBAL_TOKENS = ("n", "rn", "global", "inf")


def parse_number_list(text, label, example, allow_global=False, positive=True,
                      unit_suffixes=()):
    """Parse ``"250, 500; 1000"`` into floats, in the order typed.

    ``allow_global`` accepts ``n`` (and its synonyms) as ``None``.
    ``unit_suffixes`` lists unit words that may trail a number and are
    dropped (``("m",)`` lets "400m" and "400 m" mean 400) - only units the
    parameter is already documented to be in, so nothing is reinterpreted.
    """
    values = []
    raw = str(text if text is not None else "")
    for token in raw.replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        low = token.lower()
        if allow_global and low in GLOBAL_TOKENS:
            values.append(None)
            continue
        number_text = low
        for suffix in unit_suffixes:
            if number_text.endswith(suffix):
                number_text = number_text[: -len(suffix)].strip()
                break
        try:
            value = float(number_text)
        except ValueError:
            raise QgsProcessingException(
                f"{label}: '{token}' is not a number. Type plain numbers "
                f"separated by commas, e.g. {example}.") from None
        if not math.isfinite(value):
            raise QgsProcessingException(
                f"{label}: '{token}' is not a finite number. Type plain numbers "
                f"separated by commas, e.g. {example}.")
        if positive and value <= 0:
            raise QgsProcessingException(
                f"{label}: '{token}' must be greater than zero, e.g. {example}.")
        values.append(value)
    if not values:
        raise QgsProcessingException(
            f"{label}: no value given. Type numbers separated by commas, e.g. {example}.")
    return values
