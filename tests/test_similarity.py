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


class OverlapTests(unittest.TestCase):
    def test_jaccard(self) -> None:
        self.assertEqual(jaccard(["a", "b"], ["a", "b"]), 1.0)
        self.assertEqual(jaccard(["a", "b"], ["b", "c"]), 1 / 3)
        self.assertEqual(jaccard([], []), 1.0)
        self.assertEqual(jaccard(["a"], []), 0.0)

    def test_common_prefix(self) -> None:
        self.assertEqual(common_prefix_ratio("customer", "customer_id"), 8 / 11)
        self.assertEqual(common_prefix_ratio("abc", "xyz"), 0.0)

    def test_contains_tokens(self) -> None:
        self.assertTrue(contains_tokens(["user"], ["user", "id"]))
        self.assertFalse(contains_tokens(["customer", "id"], ["account", "id"]))
        self.assertFalse(contains_tokens([], ["x"]))


