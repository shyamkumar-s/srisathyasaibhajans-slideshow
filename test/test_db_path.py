import importlib
import os
import tempfile
import unittest
import sqlite3


class DbPathOverrideTests(unittest.TestCase):
    def test_db_path_uses_env_override(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            custom_path = os.path.join(tmp_dir, "custom.db")
            os.environ["BHAJANS_DB_PATH"] = custom_path
            try:
                import server
                importlib.reload(server)
                self.assertEqual(server.DB_PATH, custom_path)
            finally:
                os.environ.pop("BHAJANS_DB_PATH", None)
                import server
                importlib.reload(server)


class SessionApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test.db")
        os.environ["BHAJANS_DB_PATH"] = self.db_path
        import server
        importlib.reload(server)
        server.init_db()
        conn = sqlite3.connect(self.db_path)
        conn.execute("CREATE TABLE IF NOT EXISTS songs (id INTEGER PRIMARY KEY, title TEXT, deity TEXT, tags TEXT, lyrics TEXT)")
        conn.execute("INSERT INTO songs (id, title, deity, tags, lyrics) VALUES (?, ?, ?, ?, ?)",
                     (2878, "Jai Jai Sai Ram", "Sai", "", "Sai Ram"))
        conn.commit()
        conn.close()
        self.server = server
        self.client = server.app.test_client()

    def tearDown(self):
        os.environ.pop("BHAJANS_DB_PATH", None)
        self.tmp_dir.cleanup()

    def test_save_export_import_session_for_future_date(self):
        created = self.client.post("/session", json={
            "song_ids": [2878],
            "raw_lines": "Jai Jai Sai Ram",
            "include_thought": True,
            "thought_text": "Test thought",
            "session_date": "2026-12-31"
        })
        self.assertEqual(created.status_code, 200)
        created_data = created.get_json()
        self.assertEqual(created_data["date_label"], "31-12-2026")

        exported = self.client.get(f"/session/{created_data['id']}/export")
        self.assertEqual(exported.status_code, 200)
        exported_data = exported.get_json()
        self.assertEqual(exported_data["session_date"], "2026-12-31")

        imported = self.client.post("/sessions/import", json=exported_data)
        self.assertEqual(imported.status_code, 200)
        imported_data = imported.get_json()
        self.assertEqual(imported_data["date_label"], "31-12-2026")

    def test_rejects_invalid_session_date(self):
        response = self.client.post("/session", json={
            "song_ids": [2878],
            "raw_lines": "Jai Jai Sai Ram",
            "include_thought": False,
            "thought_text": "",
            "session_date": "31-12-2026"
        })
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
