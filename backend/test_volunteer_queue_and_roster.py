import unittest
import main


class VolunteerQueueVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.assemble = main._assemble_request_items
        self.sweep = main._sweep_expired_holds
        main._sweep_expired_holds = lambda: None
        main._assemble_request_items = lambda _user_id: [
            {"type": "incident", "incident_id": "INC-SUBMITTED", "status": "SUBMITTED",
             "workflow_status": "IN_PROGRESS", "latitude": 28.6, "longitude": 77.2,
             "created_at": "2026-12-20T10:00:00Z"},
            {"type": "incident", "incident_id": "INC-RESERVED", "status": "RESERVED",
             "workflow_status": "COMPLETED", "reservation_id": "RES-1", "latitude": 28.7,
             "longitude": 77.3, "created_at": "2026-12-20T10:01:00Z"},
            {"type": "incident", "incident_id": "INC-OTHER-VOL", "status": "RESCUE_ASSIGNED",
             "volunteer_id": "volunteer-2", "created_at": "2026-12-20T10:02:00Z"},
        ]

    def tearDown(self):
        main._assemble_request_items = self.assemble
        main._sweep_expired_holds = self.sweep

    def test_no_gps_returns_submitted_and_reserved_requests(self):
        result = main.list_volunteer_requests(None, None, {"user_id": "volunteer-1", "role": "volunteer"})
        ids = {item["incident_id"] for item in result["items"]}
        self.assertEqual(ids, {"INC-SUBMITTED", "INC-RESERVED"})
        submitted = next(item for item in result["items"] if item["incident_id"] == "INC-SUBMITTED")
        self.assertIsNone(submitted["distance_from_volunteer_km"])
        self.assertFalse(submitted["can_claim"])

    def test_gps_does_not_radius_hide_eligible_request(self):
        result = main.list_volunteer_requests(19.0, 72.8, {"user_id": "volunteer-1", "role": "volunteer"})
        ids = {item["incident_id"] for item in result["items"]}
        self.assertEqual(ids, {"INC-SUBMITTED", "INC-RESERVED"})
        reserved = next(item for item in result["items"] if item["incident_id"] == "INC-RESERVED")
        self.assertIsNotNone(reserved["distance_from_volunteer_km"])

    def test_half_location_is_rejected(self):
        with self.assertRaises(main.HTTPException) as caught:
            main.list_volunteer_requests(28.6, None, {"user_id": "volunteer-1", "role": "volunteer"})
        self.assertEqual(caught.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
