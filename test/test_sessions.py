import importlib
import os
import sqlite3
import tempfile
import unittest


class SavedSessionApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "sessions.db")
        self.previous_db_path = os.environ.get("BHAJANS_DB_PATH")
        os.environ["BHAJANS_DB_PATH"] = self.db_path
        import server
        self.server = importlib.reload(server)
        self.server.init_db()
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO songs (id, title, deity, tags, lyrics) VALUES (?, ?, ?, ?, ?)",
            (7, "Jai Sai Ram", "Sai", "", "Lyrics:\nJai Sai Ram\nSai Ram")
        )
        conn.commit()
        conn.close()
        self.client = self.server.app.test_client()

    def tearDown(self):
        if self.previous_db_path is None:
            os.environ.pop("BHAJANS_DB_PATH", None)
        else:
            os.environ["BHAJANS_DB_PATH"] = self.previous_db_path
        importlib.reload(self.server)
        self.tmp_dir.cleanup()

    def test_saving_exporting_and_importing_keeps_portable_song_references(self):
        saved = self.client.post("/session", json={
            "song_ids": [7],
            "raw_lines": "ID: 7",
            "session_date": "2026-12-31",
            "include_thought": True,
            "thought_text": "இன்றைய சிந்தனை"
        })
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["date_label"], "31-12-2026")

        exported = self.client.get(f"/session/{saved.get_json()['id']}/export")
        self.assertEqual(exported.status_code, 200)
        exported_data = exported.get_json()
        self.assertEqual(exported_data["songs"][0]["id"], 7)
        self.assertEqual(exported_data["songs"][0]["first_line"], "Jai Sai Ram")
        self.assertTrue(exported_data["include_thought"])
        self.assertEqual(exported_data["thought_text"], "இன்றைய சிந்தனை")

        exported_data["songs"][0]["id"] = 900
        imported = self.client.post("/sessions/import", json=exported_data)
        self.assertEqual(imported.status_code, 200)
        self.assertEqual(imported.get_json()["raw_lines"], "ID: 900")
        self.assertEqual(imported.get_json()["songs"][0]["first_line"], "Jai Sai Ram")
        self.assertEqual(imported.get_json()["thought_text"], "இன்றைய சிந்தனை")

    def test_session_date_must_use_iso_format(self):
        response = self.client.post("/session", json={
            "song_ids": [7],
            "raw_lines": "ID: 7",
            "session_date": "31-12-2026"
        })
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
