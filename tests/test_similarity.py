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


class NameSimilarityTests(unittest.TestCase):
    def test_identical_names(self) -> None:
        self.assertEqual(name_similarity("email", "email"), 1.0)
        self.assertEqual(name_similarity("Email", "email"), 1.0)

    def test_related_names_score_higher_than_unrelated(self) -> None:
        related = name_similarity("cust_id", "customer_id")
        unrelated = name_similarity("fax", "loyalty_tier")
        self.assertGreater(related, unrelated)
        self.assertGreater(related, 0.4)
        self.assertLess(unrelated, 0.2)

    def test_case_and_separator_insensitive(self) -> None:
        self.assertGreater(name_similarity("customer_id", "customerId"), 0.6)
        self.assertGreater(name_similarity("customer-id", "customer_id"), 0.6)

    def test_bounded_and_symmetric(self) -> None:
        pairs = [("a", "b"), ("user", "user_id"), ("total", "amount"), ("x_1", "x_2")]
        for left, right in pairs:
            with self.subTest(pair=(left, right)):
                score = name_similarity(left, right)
                self.assertGreaterEqual(score, 0.0)
                self.assertLessEqual(score, 1.0)
                self.assertAlmostEqual(score, name_similarity(right, left))

    def test_empty_names(self) -> None:
        self.assertEqual(name_similarity("", "id"), 0.0)
        self.assertEqual(name_similarity("id", ""), 0.0)

    def test_best_match_and_ranking(self) -> None:
        candidates = ["id", "user_id", "email", "user"]
        best = best_match("user", candidates)
        self.assertEqual(best[0], "user")
        ranked = ranked_matches("user", candidates)
        self.assertEqual(ranked[0][0], "user")
        self.assertEqual([score for _, score in ranked], sorted((score for _, score in ranked), reverse=True))
        self.assertIsNone(best_match("x", []))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
