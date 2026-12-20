import unittest
import main


class OverflowSOSFeedTests(unittest.TestCase):
    def setUp(self):
        self.aws_enabled = main.AWS_DDB_ENABLED
        self.preview_enabled = main.LOCAL_PREVIEW_MODE
        self.incidents = dict(main._local_incidents)
        main.AWS_DDB_ENABLED = False
        main.LOCAL_PREVIEW_MODE = True
        main._local_incidents.clear()
        main._local_incidents.update({
            "mine": {"incident_id": "mine", "incident_type": "OVERFLOW_SOS", "status": "OPEN", "raised_by_sub": "volunteer-a"},
            "theirs": {"incident_id": "theirs", "incident_type": "OVERFLOW_SOS", "status": "OPEN", "raised_by_sub": "volunteer-b"},
        })

    def tearDown(self):
        main.AWS_DDB_ENABLED = self.aws_enabled
        main.LOCAL_PREVIEW_MODE = self.preview_enabled
        main._local_incidents.clear()
        main._local_incidents.update(self.incidents)

    def test_incoming_feed_excludes_current_volunteer_sos(self):
        result = main.list_overflow_sos(None, None, {"user_id": "volunteer-a", "role": "volunteer"})
        self.assertEqual([row["incident_id"] for row in result["items"]], ["theirs"])


if __name__ == "__main__":
    unittest.main()
