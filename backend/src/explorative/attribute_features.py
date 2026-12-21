"""Feature matrix of the attributes of instances, for their 2D projection.

Every attribute is given as its values per instance (assistant/progressive/attributes.py).
An attribute becomes
- one column if its values are ordered (numbers, dates): the mean value of an instance,
  rank-transformed to [-sqrt(3), sqrt(3)] (unit variance like a uniform z-score), so
  heavy-tailed values (populations, areas) and outliers do not dominate the distances;
  missing values are imputed with the median rank 0;
- else one column per frequent value (the MAX_CATEGORIES values most instances have, of
  at least 2 instances): 1 if an instance has it (multi-valued instances may have
  several), centered and scaled by 1/sqrt(columns), so a categorical attribute weighs
  about as much as an ordered one; an attribute without frequent values is left out.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Sequence

import numpy as np
from scipy.stats import rankdata

from assistant.progressive.runners import Term
from assistant.progressive.values import literal_value_kind

MAX_CATEGORIES = 12
# share of an attribute's values that must parse for it to be ordered
ORDERED_SHARE = 0.9


def ordered_key(term: Term) -> float | None:
    """Number or timestamp of a literal, None if it is neither (IRIs are never ordered)."""
    if term.iri:
        return None
    kind = literal_value_kind(term.datatype) if term.datatype else None
    if kind not in (None, "number", "date"):
        return None
    text = term.value.strip()
    if kind != "date":
        try:
            value = float(text)
            return value if math.isfinite(value) else None
        except ValueError:
            if kind == "number":
                return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=None).timestamp() if parsed.tzinfo else parsed.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


@dataclass
class FeatureColumns:
    """The columns of one attribute in the feature matrix."""

    key: str
    ordered: bool
    # categorical: the values of the columns
    categories: list[str] = field(default_factory=list)


def attribute_features(
    instances: Sequence[str], attributes: dict[str, dict[str, list[Term]]]
) -> tuple[np.ndarray, list[FeatureColumns]]:
    """Feature matrix (rows in the order of ``instances``) of the attributes
    (key -> instance -> values) and the columns each attribute became."""
    index = {instance: i for i, instance in enumerate(instances)}
    n = len(instances)
    blocks: list[np.ndarray] = []
    columns: list[FeatureColumns] = []
    for key, values in attributes.items():
        present = {i: terms for instance, terms in values.items() if (i := index.get(instance)) is not None and terms}
        if not present:
            continue
        all_terms = [t for terms in present.values() for t in terms]
        keys = [ordered_key(t) for t in all_terms]
        if sum(k is not None for k in keys) >= ORDERED_SHARE * len(keys):
            column = np.full(n, np.nan)
            for i, terms in present.items():
                parsed = [k for t in terms if (k := ordered_key(t)) is not None]
                if parsed:
                    column[i] = float(np.mean(parsed))
            known = ~np.isnan(column)
            if known.sum() < 2 or np.nanmin(column) == np.nanmax(column):
                continue
            ranks = np.zeros(n)
            # ties share the mean of their ranks (1-based)
            order = rankdata(column[known], method="average") - 1
            ranks[known] = (order / (known.sum() - 1) - 0.5) * 2 * math.sqrt(3)
            blocks.append(ranks[:, None])
            columns.append(FeatureColumns(key, True))
            continue
        frequency = Counter(v for terms in present.values() for v in {t.value for t in terms})
        categories = [v for v, count in frequency.most_common(MAX_CATEGORIES) if count >= 2]
        if not categories or (len(categories) == 1 and frequency[categories[0]] == n):
            continue
        block = np.zeros((n, len(categories)))
        position = {v: j for j, v in enumerate(categories)}
        for i, terms in present.items():
            for t in terms:
                if (j := position.get(t.value)) is not None:
                    block[i, j] = 1.0
        block = (block - block.mean(axis=0)) / math.sqrt(len(categories))
        blocks.append(block)
        columns.append(FeatureColumns(key, False, categories))
    if not blocks:
        return np.zeros((n, 0)), columns
    return np.hstack(blocks), columns


def first_value(terms: list[Term] | None) -> str | float | None:
    """A readable value of an instance's attribute (for hover texts and colours)."""
    if not terms:
        return None
    term = terms[0]
    key = ordered_key(term)
    if key is not None and literal_value_kind(term.datatype or "") != "date":
        try:
            return float(term.value)
        except ValueError:
            pass
    return term.value
