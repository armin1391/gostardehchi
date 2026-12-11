import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from database import database


class RepublicationViewRegistrationTests(unittest.TestCase):

    def setUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(handle)

        connection = self.connect()
        connection.executescript(
            """
            CREATE TABLE order_channels (
                id INTEGER PRIMARY KEY,
                views_count INTEGER
            );

            CREATE TABLE order_channel_publications (
                id INTEGER PRIMARY KEY,
                order_channel_id INTEGER NOT NULL,
                status TEXT DEFAULT 'published',
                published_at TEXT,
                views_count INTEGER,
                views_incremental INTEGER DEFAULT 0,
                views_recorded_at TEXT,
                views_recorded_by INTEGER
            );

            CREATE TABLE view_registration_states (
                admin_id INTEGER PRIMARY KEY,
                order_channel_id INTEGER NOT NULL,
                created_at TEXT
            );

            CREATE TABLE publication_view_registration_states (
                admin_id INTEGER PRIMARY KEY,
                publication_id INTEGER NOT NULL,
                created_at TEXT
            );

            INSERT INTO order_channels (id, views_count)
            VALUES (1, 200);

            INSERT INTO order_channel_publications
                (id, order_channel_id, status, published_at)
            VALUES
                (1, 1, 'published', '2026-12-10T10:00:00'),
                (2, 1, 'published', '2026-12-10T11:00:00'),
                (3, 1, 'published', '2026-12-10T12:00:00');
            """
        )
        connection.commit()
        connection.close()

        self.connect_patch = patch(
            "database.database.connect",
            side_effect=self.connect
        )
        self.connect_patch.start()

    def tearDown(self):
        self.connect_patch.stop()
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def connect(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def test_incremental_views_use_previous_maximum(self):
        first = database.register_publication_views(1, 220, 1001)
        second = database.register_publication_views(2, 250, 1001)
        third = database.register_publication_views(3, 240, 1001)

        self.assertEqual(first["views_incremental"], 20)
        self.assertEqual(second["views_incremental"], 30)
        self.assertEqual(third["views_incremental"], 0)

    def test_later_round_cannot_skip_an_earlier_round(self):
        self.assertFalse(
            database.register_publication_views(2, 250, 1001)
        )

        first = database.register_publication_views(1, 220, 1001)
        second = database.register_publication_views(2, 250, 1001)

        self.assertEqual(first["views_incremental"], 20)
        self.assertEqual(second["views_incremental"], 30)

    def test_duplicate_registration_is_rejected(self):
        database.register_publication_views(1, 220, 1001)

        self.assertFalse(
            database.register_publication_views(1, 230, 1001)
        )

    def test_negative_views_are_rejected(self):
        self.assertFalse(
            database.register_publication_views(1, -1, 1001)
        )

    def test_original_views_are_required(self):
        connection = self.connect()
        connection.execute(
            "UPDATE order_channels SET views_count = NULL WHERE id = 1"
        )
        connection.commit()
        connection.close()

        self.assertFalse(
            database.register_publication_views(1, 220, 1001)
        )

    def test_active_registration_state_is_not_overwritten(self):
        self.assertTrue(
            database.save_publication_view_registration_state(1001, 1)
        )
        self.assertFalse(
            database.save_publication_view_registration_state(1001, 2)
        )

        connection = self.connect()
        row = connection.execute(
            """
            SELECT publication_id
            FROM publication_view_registration_states
            WHERE admin_id = 1001
            """
        ).fetchone()
        connection.close()

        self.assertEqual(row["publication_id"], 1)

    def test_original_registration_blocks_republication_state(self):
        connection = self.connect()
        connection.execute(
            """
            INSERT INTO view_registration_states
                (admin_id, order_channel_id)
            VALUES (1001, 1)
            """
        )
        connection.commit()
        connection.close()

        self.assertFalse(
            database.save_publication_view_registration_state(1001, 1)
        )


if __name__ == "__main__":
    unittest.main()
