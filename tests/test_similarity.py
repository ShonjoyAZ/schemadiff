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


class TokenTests(unittest.TestCase):
    def test_snake_kebab_and_dots(self) -> None:
        self.assertEqual(tokens("customer_id"), ("customer", "id"))
        self.assertEqual(tokens("customer-id"), ("customer", "id"))
        self.assertEqual(tokens("order.item.total"), ("order", "item", "total"))

    def test_camel_and_acronyms(self) -> None:
        self.assertEqual(tokens("customerId"), ("customer", "id"))
        self.assertEqual(tokens("HTTPStatusCode"), ("http", "status", "code"))

    def test_empty(self) -> None:
        self.assertEqual(tokens("   "), ())


class LevenshteinTests(unittest.TestCase):
    def test_distances(self) -> None:
        self.assertEqual(levenshtein("kitten", "sitting"), 3)
        self.assertEqual(levenshtein("same", "same"), 0)
        self.assertEqual(levenshtein("", "abc"), 3)
        self.assertEqual(levenshtein("abc", ""), 3)
        self.assertEqual(levenshtein("a", "b"), 1)

    def test_max_cost_stops_early(self) -> None:
        self.assertGreater(levenshtein("abcdef", "uvwxyz", max_cost=2), 2)
        self.assertEqual(levenshtein("abc", "abd", max_cost=1), 1)


