import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.update_leaders import extract_stat, parse_team_page  # noqa: E402


class UpdateLeadersTest(unittest.TestCase):
    def test_filters_team_and_sorts(self):
        data = {"TopLists": [{"StatName": "goals", "StatList": [
            {"ParticipantName": "Other", "TeamId": 1, "StatValue": 9},
            {"ParticipantName": "B", "TeamId": 8634, "StatValue": 2},
            {"ParticipantName": "A", "TeamId": 8634, "StatValue": 3},
        ]}]}
        self.assertEqual(extract_stat(data, "goals"),
                         [{"Player": "A", "value": 3}, {"Player": "B", "value": 2}])

    def test_missing_table_fails(self):
        with self.assertRaisesRegex(ValueError, "표가 없습니다"):
            extract_stat({"TopLists": []}, "goal_assist")

    def test_parse_team_page_reads_next_data(self):
        import json
        payload = {"props": {"pageProps": {"fallback": {
            "team-8634": {"stats": {"players": [
                {"name": "goals", "fetchAllUrl": "https://data.fotmob.com/x/goals.json"}]}}}}}}
        html = ('<html><body><script id="__NEXT_DATA__" type="application/json">'
                + json.dumps(payload) + "</script></body></html>")
        team = parse_team_page(html)
        self.assertEqual(team["stats"]["players"][0]["name"], "goals")

    def test_parse_team_page_rejects_other_page(self):
        with self.assertRaises(ValueError):
            parse_team_page("<html><body>차단 페이지</body></html>")


if __name__ == "__main__":
    unittest.main()
