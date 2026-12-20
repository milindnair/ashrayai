import unittest
import main


class ShelterCrowdingTests(unittest.TestCase):
    def test_low_occupancy_is_not_overcrowded_even_with_99_free_beds(self):
        shelter = main._normalise_shelter({
            "shelter_id": "fixture-low", "total_capacity": 100,
            "occupied_beds": 1, "available_beds": 99, "reserved_beds": 0,
        })
        self.assertEqual(shelter["occupancy_pct"], 1.0)
        self.assertEqual(shelter["crowding_level"], "COMFORTABLE")
        self.assertFalse(shelter["is_overcrowded"])

    def test_85_percent_is_overcrowded(self):
        shelter = main._normalise_shelter({
            "shelter_id": "fixture-high", "total_capacity": 100,
            "occupied_beds": 85, "available_beds": 15,
        })
        self.assertTrue(shelter["is_overcrowded"])
        self.assertEqual(shelter["crowding_level"], "CROWDED")

    def test_zero_available_is_at_risk_even_when_occupancy_is_low(self):
        shelter = main._normalise_shelter({
            "shelter_id": "fixture-reserved", "total_capacity": 100,
            "occupied_beds": 1, "reserved_beds": 99, "available_beds": 0,
        })
        self.assertEqual(shelter["occupancy_pct"], 100.0)
        self.assertEqual(shelter["crowding_level"], "FULL")
        self.assertTrue(shelter["is_full"])
        self.assertTrue(shelter["is_overcrowded"])

    def test_safdarjung_zero_beds_is_100_percent_full(self):
        shelter = main._normalise_shelter({
            "shelter_id": "safdarjung-night-shelter",
            "name": "Safdarjung Night Shelter",
            "occupied_beds": 18,
            "reserved_beds": 8,
            "total_capacity": 40,
            "available_beds": 0,
        })
        self.assertEqual(shelter["occupancy_pct"], 100.0)
        self.assertEqual(shelter["crowding_percent"], 100.0)
        self.assertEqual(shelter["crowding_level"], "FULL")
        self.assertTrue(shelter["is_overcrowded"])

    def test_zero_available_beds_ignores_legacy_occupied_count(self):
        shelter = main._normalise_shelter({
            "shelter_id": "fixture-legacy-full", "total_capacity": 100,
            "occupied_beds": 0, "reserved_beds": 12, "available_beds": 0,
        })
        self.assertEqual(shelter["occupancy_pct"], 100.0)
        self.assertEqual(shelter["crowding_level"], "FULL")
        self.assertTrue(shelter["is_overcrowded"])


if __name__ == "__main__":
    unittest.main()
