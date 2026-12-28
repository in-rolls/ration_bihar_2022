import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_dups

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/parser"))
import main as parser  # noqa: E402


def card(key, rows):
    return {
        "ration_card_details": {"राशनकार्ड संख्या": key},
        "sub_table": json.dumps(rows),
    }


class RosterTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "cards.json"
        with patch.object(parser, "BASE_PATH", directory.name):
            self.conn, self.cursor = parser.create_sql_db()
        self.addCleanup(self.conn.close)

    def load(self, *items):
        self.path.write_text(json.dumps(items))
        parser.json_to_sqlite(self.conn, self.cursor, [self.path])

    def test_counts_and_empty_roster(self):
        self.load(card("A", [{}, {"n": "1"}, {}, {"n": "2"}]), card("C", []))
        rows = self.conn.execute(
            "SELECT id, members_qty, sub_table FROM family_members_tables ORDER BY id"
        )
        self.assertEqual(
            [(key, qty, json.loads(data)) for key, qty, data in rows],
            [("A", 2, [{"n": "1"}, {"n": "2"}]), ("C", 0, [])],
        )

    def test_repeats_across_loads(self):
        self.load(card("A", [{}, {"n": "1"}]))
        self.load(card("A", [{"n": "1"}]))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.load(card("A", [{"n": "2"}]))
        self.assertEqual(
            self.conn.execute("SELECT sub_table FROM family_members_tables").fetchall(),
            [(json.dumps([{"n": "1"}]),)],
        )

    def test_conflicting_details(self):
        self.load(card("A", []))
        other = card("A", [])
        other["categories"] = {"Village_Code_PMO": "1"}
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.load(other)

    def test_blank_key(self):
        with self.assertRaises(ValueError):
            self.load(card(" ", []))

    def test_checker_counts_keys_only(self):
        items = [{"table": "[]"}, card("A", []), card("A", [{"n": "1"}])]
        self.path.write_text(json.dumps(items))
        with redirect_stdout(io.StringIO()) as output:
            check_dups.main(self.path)
        self.assertIn("Unique cards: 1", output.getvalue())
        self.assertIn("Repeated cards: 1", output.getvalue())

    def test_invalid_card_pages(self):
        for item in (
            {"ration_card_details": {}},
            {"ration_card_details": {"other": "x"}, "sub_table": '[{"n":"x"},null]'},
            {"ration_card_details": {"राशनकार्ड संख्या": "A"}},
            card("A", [None]),
            {**card("A", []), "categories": None},
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.load(item)
        self.assertFalse(
            self.conn.execute("SELECT * FROM ration_card_details").fetchall()
        )

    def test_empty_then_populated(self):
        self.load({"table": "[]"}, card("A", []))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.load(card("A", [{"n": "1"}]))
        self.assertEqual(
            self.conn.execute("SELECT sub_table FROM family_members_tables").fetchall(),
            [("[]",)],
        )
