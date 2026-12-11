import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from channels import identity


class FakeBot:

    def __init__(self, chats=None, is_admin=True):
        self.chats = chats or {}
        self.is_admin = is_admin
        self.lookups = []

    def get_chat_with_error(self, chat_id):
        self.lookups.append(str(chat_id))
        result = self.chats.get(str(chat_id))
        if result:
            return result, None
        return None, {"description": "chat not found"}

    def get_me(self):
        return {"id": 9001}

    def get_chat_member_with_error(self, chat_id, user_id):
        if not self.is_admin:
            return {"status": "member"}, None
        return {
            "status": "administrator",
            "can_post_messages": True,
            "can_delete_messages": True
        }, None


class ChannelIdentityTests(unittest.TestCase):

    def setUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(handle)

        connection = self.connect()
        connection.execute(
            """
            CREATE TABLE channels (
                id INTEGER PRIMARY KEY,
                owner_id INTEGER,
                channel_id TEXT,
                channel_link TEXT,
                title TEXT,
                username TEXT,
                telegram_chat_id TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO channels (
                id, owner_id, channel_id, channel_link,
                title, username, telegram_chat_id
            )
            VALUES (1, 100, '@news', '@news', 'Old title', 'news', '-1001')
            """
        )
        connection.commit()
        connection.close()

        self.connect_patch = patch(
            "channels.identity.connect",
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

    def get_channel(self):
        connection = self.connect()
        row = connection.execute(
            "SELECT * FROM channels WHERE id = 1"
        ).fetchone()
        connection.close()
        return dict(row)

    def test_current_username_wins_over_stale_numeric_id(self):
        bot = FakeBot({
            "@news": {
                "id": -1002,
                "type": "channel",
                "username": "news",
                "title": "Updated title"
            }
        })

        result = identity.resolve_channel_identity(
            bot,
            self.get_channel(),
            use_snapshot=False
        )

        self.assertEqual(result["chat_id"], "-1002")
        self.assertEqual(result["send_target"], "@news")
        self.assertEqual(bot.lookups[0], "@news")

        channel = self.get_channel()
        self.assertEqual(channel["telegram_chat_id"], "-1002")
        self.assertEqual(channel["title"], "Updated title")

    def test_changed_username_is_refreshed_from_stable_chat_id(self):
        bot = FakeBot({
            "-1001": {
                "id": -1001,
                "type": "channel",
                "username": "newnews",
                "title": "Renamed channel"
            }
        })

        result = identity.resolve_channel_identity(
            bot,
            self.get_channel(),
            use_snapshot=False
        )

        self.assertEqual(result["chat_id"], "-1001")
        self.assertEqual(result["send_target"], "@newnews")
        channel = self.get_channel()
        self.assertEqual(channel["username"], "newnews")
        self.assertEqual(channel["channel_link"], "@newnews")

    def test_channel_post_updates_username_by_stable_chat_id(self):
        bot = FakeBot()
        updated = identity.sync_channel_metadata(
            bot,
            {
                "id": -1001,
                "type": "channel",
                "username": "newnews",
                "title": "Renamed channel"
            }
        )

        self.assertTrue(updated)
        channel = self.get_channel()
        self.assertEqual(channel["username"], "newnews")
        self.assertEqual(channel["channel_link"], "@newnews")

    def test_snapshot_is_preserved_for_historical_publication(self):
        bot = FakeBot()
        result = identity.resolve_channel_identity(
            bot,
            {
                "id": 1,
                "target_chat_id": "-1001",
                "username": "news"
            }
        )

        self.assertEqual(result["chat_id"], "-1001")
        self.assertEqual(result["send_target"], "-1001")
        self.assertEqual(bot.lookups, [])

    def test_channel_post_updates_id_by_matching_username(self):
        bot = FakeBot()
        updated = identity.sync_channel_metadata(
            bot,
            {
                "id": -1003,
                "type": "channel",
                "username": "news",
                "title": "Recreated channel"
            }
        )

        self.assertTrue(updated)
        channel = self.get_channel()
        self.assertEqual(channel["telegram_chat_id"], "-1003")
        self.assertEqual(channel["title"], "Recreated channel")

    def test_display_name_never_uses_numeric_chat_id(self):
        self.assertEqual(
            identity.channel_display_name({
                "telegram_chat_id": "-1001",
                "channel_id": "-1001",
                "title": "News channel"
            }),
            "News channel"
        )

    def test_identity_is_not_changed_when_bot_is_not_admin(self):
        bot = FakeBot({
            "@news": {
                "id": -1002,
                "type": "channel",
                "username": "news",
                "title": "Wrong destination"
            }
        }, is_admin=False)

        result = identity.resolve_channel_identity(
            bot,
            self.get_channel(),
            use_snapshot=False
        )

        self.assertIsNone(result)
        self.assertEqual(
            self.get_channel()["telegram_chat_id"],
            "-1001"
        )


if __name__ == "__main__":
    unittest.main()
