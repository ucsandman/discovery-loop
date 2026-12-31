"""Exact verification and evidence-boundary checks on the offline fixture."""
import copy
import json
import unittest

import island_evolution
import population_consolidation as pilot
from problems.matrix_multiplication import problem


class PopulationConsolidationTests(unittest.TestCase):
    def setUp(self):
        self.parent, self.sources = pilot.fixture()
        self.references = problem.records_load()

    def test_known_factors_compose_without_record_claim(self):
        result = pilot.run_fixture()
        control = result["arms"]["no_consolidation"]
        treatment = result["arms"]["consolidation"]
        self.assertEqual(control["verified_ranks"], {"2": 7, "3": 27, "4": 64})
        self.assertEqual(treatment["verified_ranks"], {"2": 7, "3": 26, "4": 49})
        self.assertFalse(control["passes_development_gate"])
        self.assertTrue(treatment["passes_development_gate"])
        self.assertTrue(treatment["development_verified"])
        self.assertEqual(treatment["candidate_failures"], 0)
        self.assertEqual(control["assessment_cells"], treatment["assessment_cells"])
        self.assertEqual(result["shared_development_cells"], 27)
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(control["record_breaks"], [])
        self.assertEqual(treatment["record_breaks"], [])
        self.assertFalse(treatment["promotion_attempted"])
        self.assertFalse(result["release_holdout_used"])

    def test_rejected_sources_are_never_parents(self):
        packet, _, _ = pilot._packet(self.parent, self.sources, self.references)
        self.assertEqual([e["target"] for e in packet["partial_evidence"]], ["3", "4"])
        for source in packet["source_outcomes"]:
            self.assertFalse(source["passes_development_gate"])
            self.assertFalse(source["development_verified"])
            self.assertEqual(source["candidate_failures"], 3)
            # Even otherwise complete parent metadata cannot admit the partial source.
            self.assertIsNone(island_evolution.parent_from_record({
                "candidate_path": "fixture-only", "candidate_hash": source["candidate_hash"],
                "fingerprint": source["candidate_hash"], "valid": True,
                "development_verified": source["development_verified"],
            }))

    def test_same_source_order_independent_and_inputs_immutable(self):
        before = copy.deepcopy([self.parent, self.sources, self.references])
        a, _, va = pilot._packet(self.parent, self.sources, self.references)
        b, _, vb = pilot._packet(self.parent, self.sources[::-1], self.references)
        self.assertEqual(a, b)
        self.assertEqual(pilot._proposal(a, self.parent, va), pilot._proposal(b, self.parent, vb))
        self.assertEqual(before, [self.parent, self.sources, self.references])
        self.assertEqual(pilot.run_fixture(), pilot.run_fixture())

    def test_invalid_short_factors_are_not_positive_evidence(self):
        # Rank alone is not enough: truncated exact decompositions look better
        # numerically but fail the tensor identity.
        bad = copy.deepcopy(self.sources[0])
        bad["3"] = bad["3"][:1]
        packet, _, _ = pilot._packet(self.parent, [bad], self.references)
        self.assertEqual(packet["partial_evidence"], [])

    def test_unverified_parent_rejected(self):
        self.parent["4"] = []
        with self.assertRaisesRegex(ValueError, "parent must be"):
            pilot._packet(self.parent, self.sources, self.references)

    def test_frozen_scope_and_budget_rejected(self):
        outside = dict(self.sources[0], RELEASE_HOLDOUT=[])
        with self.assertRaisesRegex(ValueError, "frozen development targets"):
            pilot._packet(self.parent, [outside], self.references)
        with self.assertRaisesRegex(ValueError, "source budget"):
            pilot._packet(self.parent, self.sources + self.sources[:1], self.references)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pilot._packet(self.parent, self.sources[:1] * 2, self.references)

    def test_bound_source_mutation_rejected(self):
        packet, _, sources = pilot._packet(self.parent, self.sources, self.references)
        source_hash = packet["partial_evidence"][0]["candidate_hash"]
        sources[source_hash]["3"] = []
        with self.assertRaisesRegex(ValueError, "source hash mismatch"):
            pilot._proposal(packet, self.parent, sources)

    def test_packet_is_json_data_with_no_paths_or_raw_factors(self):
        packet, _, _ = pilot._packet(self.parent, self.sources, self.references)
        raw = json.loads(json.dumps(packet))
        self.assertEqual(raw, packet)
        self.assertEqual(set(raw), {"schema", "parent", "development_matrix", "partial_evidence",
                                    "source_outcomes", "source_budget", "reference_hash", "min_effect"})
        self.assertEqual(set(raw["parent"]), {"artifact_hash", "development_verified"})
        self.assertEqual(len(raw["development_matrix"]), 9)
        for entry in raw["partial_evidence"]:
            self.assertEqual(set(entry), {"candidate_hash", "target", "factor_hash",
                                           "candidate_development_verified", "candidate_failures",
                                           "verified_cells", "median_gain"})


if __name__ == "__main__":
    unittest.main()
