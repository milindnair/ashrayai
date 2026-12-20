import json
import unittest

import main


class AutoOverflowSOSDedupTests(unittest.TestCase):
    def setUp(self):
        self.aws_enabled = main.AWS_DDB_ENABLED
        self.preview_enabled = main.LOCAL_PREVIEW_MODE
        self.incidents = dict(main._local_incidents)
        self.audit_writer = main._write_audit_event
        self.contact_resolver = main._shelter_contact
        main.AWS_DDB_ENABLED = False
        main.LOCAL_PREVIEW_MODE = True
        main._local_incidents.clear()
        self.audit_events = []
        main._write_audit_event = lambda event_type, entity_type, entity_id, principal, details=None: self.audit_events.append({
            "event_type": event_type, "entity_id": entity_id, "principal": principal, "details": details or {}
        })
        main._shelter_contact = lambda shelter: {"contact_phone": None, "volunteer_phone": None}

    def tearDown(self):
        main.AWS_DDB_ENABLED = self.aws_enabled
        main.LOCAL_PREVIEW_MODE = self.preview_enabled
        main._local_incidents.clear()
        main._local_incidents.update(self.incidents)
        main._write_audit_event = self.audit_writer
        main._shelter_contact = self.contact_resolver

    def test_auto_sos_is_deduplicated_for_same_shelter_cooldown(self):
        shelter = {"shelter_id": "shelter-full", "name": "Full Shelter", "available_beds": 0}
        principal = {"user_id": "volunteer-1", "role": "volunteer"}
        first = main._dispatch_auto_overflow_sos(shelter=shelter, guest_count=2, principal=principal)
        second = main._dispatch_auto_overflow_sos(shelter=shelter, guest_count=1, principal=principal)

        self.assertTrue(first["dispatched"])
        self.assertEqual(first["source"], "AUTO_FULL_CAPACITY")
        self.assertFalse(second["dispatched"])
        self.assertTrue(second["deduplicated"])
        self.assertEqual(first["incident_id"], second["incident_id"])
        record = main._local_incidents[first["incident_id"]]
        self.assertEqual(record["raised_by_sub"], "volunteer-1")
        self.assertEqual(record["source"], "AUTO_FULL_CAPACITY")
        self.assertEqual(len(self.audit_events), 1)
        self.assertEqual(self.audit_events[0]["event_type"], "OVERFLOW_SOS_AUTO_DISPATCHED")


class ShelterTimelinePrivacyTests(unittest.TestCase):
    def setUp(self):
        self.get_shelter = main._get_shelter
        self.timeline_sources = main._timeline_sources
        self.profiles = main._all_user_profiles
        self.preview_enabled = main.LOCAL_PREVIEW_MODE
        main.LOCAL_PREVIEW_MODE = True
        main._get_shelter = lambda shelter_id: {"shelter_id": shelter_id, "name": "Safe Shelter"}
        main._all_user_profiles = lambda: {
            "operator-sub-secret": {"display_name": "Ananya Nair", "role": "volunteer", "email": "private@example.com"},
            "acceptor-sub-secret": {"display_name": "Ravi Kumar", "role": "volunteer", "email": "ravi@example.com"},
        }
        self.sources = (
            [
                {"event_type": "WALKIN_CHECKED_IN", "entity_type": "STAY", "entity_id": "STY-PRIVATE",
                 "actor_sub": "operator-sub-secret", "actor_role": "volunteer", "created_at": "2026-12-20T10:00:00+00:00",
                 "details": {"shelter_id": "shelter-1", "beds": 1, "display_name": "Guest Private", "phone": "+911234567890"}},
                {"event_type": "RESERVATION_CHECKED_IN", "entity_type": "RESERVATION", "entity_id": "RES-PRIVATE",
                 "actor_sub": "operator-sub-secret", "actor_role": "volunteer", "created_at": "2026-12-20T10:02:01+00:00",
                 "details": {"shelter_id": "shelter-1", "beds": 1, "bed_delta": {"available_beds": 0, "occupied_beds": 1, "reserved_beds": -1}}},
                {"event_type": "OVERFLOW_TRANSFER_ACCEPTED", "entity_type": "INCIDENT", "entity_id": "OVRA-SECRET",
                 "actor_sub": "acceptor-sub-secret", "actor_role": "volunteer", "created_at": "2026-12-20T10:05:01+00:00",
                 "details": {"shelter_id": "shelter-2", "source_shelter_id": "shelter-1", "destination_shelter_id": "shelter-2",
                             "bed_delta": {"available_beds": -1, "occupied_beds": 0, "reserved_beds": 1}}},
            ],
            [
                {"stay_id": "STY-PRIVATE", "shelter_id": "shelter-1", "beds": 1,
                 "display_name": "Guest Private", "phone": "+911234567890", "reason": "private guest note",
                 "recorded_by_sub": "operator-sub-secret", "recorded_by_role": "volunteer",
                 "checked_in_at": "2026-12-20T10:00:00+00:00", "status": "CHECKED_IN"},
            ],
            [
                {"incident_id": "OVRA-SECRET", "incident_type": "OVERFLOW_SOS", "status": "TRANSFER_ACCEPTED",
                 "shelter_id": "shelter-1", "destination_shelter_id": "shelter-2", "source": "AUTO_FULL_CAPACITY",
                 "guest_count": 1, "raised_by_sub": "operator-sub-secret", "accepted_by_sub": "acceptor-sub-secret",
                 "created_by_role": "volunteer", "created_at": "2026-12-20T10:01:00+00:00",
                 "accepted_at": "2026-12-20T10:05:00+00:00"},
                {"incident_id": "INC-1", "incident_type": "CITIZEN_REQUEST", "matched_shelter_id": "shelter-1",
                 "created_at": "2026-12-20T09:59:00+00:00", "agent_workflow": [
                     {"step": "shelter_search", "status": "completed", "timestamp": "2026-12-20T09:59:10+00:00",
                      "details": {"shortlist": [{"shelter_id": "shelter-1", "name": "Safe Shelter", "distance_km": 1.2,
                          "available_beds": 3, "occupancy_pct": 80, "crowding_level": "MODERATE",
                          "health_hygiene_status": "CLEAN_BEDDING", "food_status": "HOT_MEAL_TODAY"}]}},
                     {"step": "reservation", "status": "completed", "timestamp": "2026-12-20T09:59:30+00:00",
                      "details": {"shelter_id": "shelter-1", "selection_basis": ["3 free beds before reservation", "Occupancy is 80%", "Safety flags considered: private medical detail"]}}
                 ]},
            ],
            [{"reservation_id": "RES-PRIVATE", "shelter_id": "shelter-1", "beds_requested": 1,
              "status": "CHECKED_IN", "checked_in_at": "2026-12-20T10:02:00+00:00",
              "checked_in_by_sub": "operator-sub-secret", "checked_in_by_role": "volunteer",
              "created_at": "2026-12-20T09:58:00+00:00"}],
        )
        main._timeline_sources = lambda: self.sources

    def tearDown(self):
        main._get_shelter = self.get_shelter
        main._timeline_sources = self.timeline_sources
        main._all_user_profiles = self.profiles
        main.LOCAL_PREVIEW_MODE = self.preview_enabled

    def test_timeline_has_operational_data_and_excludes_guest_pii(self):
        result = main.get_shelter_timeline("shelter-1", 80, {"user_id": "admin-sub", "role": "admin"})
        payload = json.dumps(result)
        self.assertEqual(result["privacy"], "OPERATIONAL_FIELDS_ONLY")
        self.assertTrue(any(item["actor_name"] == "Ananya Nair" for item in result["items"]))
        self.assertTrue(any(item.get("source") == "AUTO_FULL_CAPACITY" for item in result["items"]))
        self.assertTrue(any(item.get("selection_basis") == ["3 free beds before reservation", "Occupancy is 80%"] for item in result["items"]))
        candidate_event = next(item for item in result["items"] if item["event_type"] == "AGENT_CANDIDATE_EVALUATED")
        self.assertIn("Free beds at evaluation: 3", candidate_event["selection_basis"])
        self.assertIn("Distance from resolved incident area: 1.2 km", candidate_event["selection_basis"])
        self.assertEqual(sum(item["event_type"] == "RESERVATION_CHECKED_IN" for item in result["items"]), 1)
        self.assertEqual(sum(item["event_type"] == "OVERFLOW_TRANSFER_ACCEPTED" for item in result["items"]), 1)
        self.assertNotIn("Guest Private", payload)
        self.assertNotIn("+911234567890", payload)
        self.assertNotIn("private@example.com", payload)
        self.assertNotIn("operator-sub-secret", payload)
        self.assertNotIn("private medical detail", payload)
        self.assertEqual(main._timeline_actor("bad-profile", "admin", {"bad-profile": {"display_name": "+919999999999", "role": "admin"}})[0], "Administrator")
        self.assertNotIn("STY-PRIVATE", payload)


class IncidentTimelinePrivacyTests(unittest.TestCase):
    def setUp(self):
        self.incident_reader = main._get_incident_record
        self.shelter_reader = main._get_shelter
        self.incident = {
            "incident_id": "INC-PRIVATE", "incident_type": "CITIZEN_REQUEST", "status": "UNDER_REVIEW",
            "created_at": "2026-12-20T11:00:00+00:00", "updated_at": "2026-12-20T11:02:00+00:00",
            "transcript": "Guest private phone +919999999999 and home address",
            "agent_workflow": [
                {"step": "shelter_search", "status": "completed", "timestamp": "2026-12-20T11:01:00+00:00",
                 "message": "Raw citizen text must not be returned", "details": {"shortlist": [
                     {"shelter_id": "candidate-1", "name": "Candidate Shelter", "distance_km": 2.5,
                      "available_beds": 4, "occupancy_pct": 60, "crowding_level": "MODERATE"}
                 ]}}
            ],
        }
        main._get_incident_record = lambda incident_id: self.incident if incident_id == "INC-PRIVATE" else None
        main._get_shelter = lambda shelter_id: None

    def tearDown(self):
        main._get_incident_record = self.incident_reader
        main._get_shelter = self.shelter_reader

    def test_unmatched_incident_timeline_is_sanitized_and_explains_candidates(self):
        result = main.get_incident_timeline("INC-PRIVATE", 80, {"user_id": "admin-sub", "role": "admin"})
        payload = json.dumps(result)
        self.assertEqual(result["privacy"], "OPERATIONAL_FIELDS_ONLY")
        self.assertTrue(any(row["event_type"] == "AGENT_CANDIDATE_EVALUATED" for row in result["items"]))
        self.assertNotIn("+919999999999", payload)
        self.assertNotIn("home address", payload)
        self.assertNotIn("Raw citizen text", payload)
        self.assertNotIn("INC-PRIVATE", payload)



class WalkInAutoDispatchTriggerTests(unittest.TestCase):
    def setUp(self):
        self.aws_enabled = main.AWS_DDB_ENABLED
        self.preview_enabled = main.LOCAL_PREVIEW_MODE
        self.ddb_client = main._ddb_client
        self.get_shelter = main._get_shelter
        self.serialize = main._serialize_item
        self.audit = main._write_audit_event
        self.dispatch = main._dispatch_auto_overflow_sos
        self.calls = []
        main.AWS_DDB_ENABLED = True
        main.LOCAL_PREVIEW_MODE = False
        main._ddb_client = type("FakeDDB", (), {"transact_write_items": lambda _self, **kwargs: self.calls.append(kwargs)})()
        main._serialize_item = lambda item: item
        main._write_audit_event = lambda *args, **kwargs: None
        main._dispatch_auto_overflow_sos = lambda **kwargs: {"dispatched": True, "source": "AUTO_FULL_CAPACITY"}

    def tearDown(self):
        main.AWS_DDB_ENABLED = self.aws_enabled
        main.LOCAL_PREVIEW_MODE = self.preview_enabled
        main._ddb_client = self.ddb_client
        main._get_shelter = self.get_shelter
        main._serialize_item = self.serialize
        main._write_audit_event = self.audit
        main._dispatch_auto_overflow_sos = self.dispatch

    def _checkin(self, available_beds, is_full=False):
        shelter = {"shelter_id": "shelter-test", "name": "Test Shelter", "available_beds": available_beds, "is_full": is_full}
        main._get_shelter = lambda _shelter_id: shelter
        return main.register_walkin_entry(
            "shelter-test", main.WalkInEntryRequest(beds=1),
            {"user_id": "volunteer-test", "role": "volunteer", "name": "Test Volunteer"},
        )

    def test_last_bed_checkin_dispatches_auto_sos(self):
        result = self._checkin(available_beds=1)
        self.assertEqual(result["overflow_sos"]["source"], "AUTO_FULL_CAPACITY")
        self.assertEqual(len(self.calls), 1)

    def test_urgent_full_capacity_override_dispatches_auto_sos(self):
        result = self._checkin(available_beds=0)
        self.assertEqual(result["checkin_warning"], "OVERCROWDED")
        self.assertEqual(result["overflow_sos"]["source"], "AUTO_FULL_CAPACITY")

    def test_non_full_checkin_does_not_dispatch(self):
        result = self._checkin(available_beds=3)
        self.assertIsNone(result["overflow_sos"])



class AutoOverflowDynamoTransactionTests(unittest.TestCase):
    def setUp(self):
        self.aws_enabled = main.AWS_DDB_ENABLED
        self.preview_enabled = main.LOCAL_PREVIEW_MODE
        self.ddb_client = main._ddb_client
        self.scan = main._scan_all
        self.serializer = main._serialize_item
        self.contact = main._shelter_contact
        self.audit = main._write_audit_event
        self.requests = []
        main.AWS_DDB_ENABLED = True
        main.LOCAL_PREVIEW_MODE = False
        main._scan_all = lambda *args, **kwargs: []
        main._serialize_item = lambda item: item
        main._shelter_contact = lambda shelter: {"contact_phone": None, "volunteer_phone": None}
        main._write_audit_event = lambda *args, **kwargs: None
        main._ddb_client = type("FakeDDB", (), {"transact_write_items": lambda _self, **kwargs: self.requests.append(kwargs)})()

    def tearDown(self):
        main.AWS_DDB_ENABLED = self.aws_enabled
        main.LOCAL_PREVIEW_MODE = self.preview_enabled
        main._ddb_client = self.ddb_client
        main._scan_all = self.scan
        main._serialize_item = self.serializer
        main._shelter_contact = self.contact
        main._write_audit_event = self.audit

    def test_dynamodb_auto_sos_uses_atomic_shelter_cooldown_and_incident_put(self):
        result = main._dispatch_auto_overflow_sos(
            shelter={"shelter_id": "ddb-shelter", "name": "DDB Shelter", "available_beds": 0},
            guest_count=1, principal={"user_id": "volunteer-sub", "role": "volunteer"},
        )
        self.assertTrue(result["dispatched"])
        self.assertEqual(len(self.requests), 1)
        writes = self.requests[0]["TransactItems"]
        self.assertEqual(len(writes), 2)
        update = writes[0]["Update"]
        put = writes[1]["Put"]
        self.assertEqual(update["TableName"], main.SHELTERS_TABLE_NAME)
        self.assertIn("last_auto_overflow_sos_at", update["UpdateExpression"])
        self.assertIn("last_auto_overflow_sos_at", update["ConditionExpression"])
        self.assertEqual(put["TableName"], main.INCIDENTS_TABLE_NAME)
        self.assertEqual(put["Item"]["source"], "AUTO_FULL_CAPACITY")
        self.assertEqual(put["Item"]["raised_by_sub"], "volunteer-sub")


if __name__ == "__main__":
    unittest.main()
