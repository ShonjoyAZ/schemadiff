"""Tests for ``schemadiff.similarity``: tokens, distance and name scoring."""

from __future__ import annotations

import unittest

from schemadiff.similarity import (
    best_match,
    common_prefix_ratio,
    contains_tokens,
    jaccard,
    levenshtein,
    name_similarity,
    ranked_matches,
    tokens,
)


