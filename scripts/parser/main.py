import json
import logging
import re
import sqlite3
import urllib.parse

import ijson
from helpers import get_json_files_paths

BASE_PATH = "parsed"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(message)s",
    handlers=[logging.FileHandler("logs/parser.log"), logging.StreamHandler()],
)


def create_sql_db():
    conn = sqlite3.connect(f"{BASE_PATH}/ration_cards.sqlite")
    cursor = conn.cursor()
    cursor.execute(
        "Create Table if not exists ration_card_details (ration_card_number TEXT "
        "NOT NULL PRIMARY KEY, card_type Text, img_url Text, know Text, "
        "mobile_number Text, fair_price_shopkeeper_name Text, fps_id Text, "
        "village_id Text, plc_id Text, unique_rc_id Text, url Text, "
        "family_members_table_id Text)"
    )

    cursor.execute(
        "Create Table if not exists district (id INTEGER NOT NULL PRIMARY KEY, "
        "name Text)"
    )
    cursor.execute(
        "Create Table if not exists town (id INTEGER NOT NULL PRIMARY KEY, name Text)"
    )
    cursor.execute(
        "Create Table if not exists village (id TEXT NOT NULL PRIMARY KEY, name Text)"
    )
    cursor.execute(
        "Create Table if not exists fps (id INTEGER NOT NULL PRIMARY KEY, name text)"
    )
    cursor.execute(
        "Create Table if not exists tahsil (id INTEGER NOT NULL PRIMARY KEY, name Text)"
    )
    cursor.execute(
        "Create Table if not exists panchayat (id INTEGER NOT NULL PRIMARY KEY, "
        "name Text)"
    )
    cursor.execute(
        "Create Table if not exists family_members_tables (id Text NOT NULL "
        "PRIMARY KEY, members_qty INTEGER, sub_table Text)"
    )

    return conn, cursor


def feed_tree(cursor, cat):
    tw = cat.get("town_wise")
    if tw:
        query = """INSERT OR IGNORE INTO town (id, name) VALUES (?, ?)"""
        insert = (1 if tw == "rural" else 2, tw)
        cursor.execute(query, insert)

    if cat.get("District_Code_PMO"):
        query = """INSERT OR IGNORE INTO district (id, name) VALUES (?, ?)"""
        insert = (cat.get("District_Code_PMO", ""), cat.get("District_Name_PMO", ""))
        cursor.execute(query, insert)

    if cat.get("FPS_CODE_PMO"):
        query = """INSERT OR IGNORE INTO fps (id, name) VALUES (?, ?)"""
        insert = (cat.get("FPS_CODE_PMO", ""), cat.get("FPS_Name_PMO", ""))
        cursor.execute(query, insert)

    if cat.get("Village_Code_PMO"):
        query = """INSERT OR IGNORE INTO village (id, name) VALUES (?, ?)"""
        insert = (cat.get("Village_Code_PMO"), cat.get("Village_Name_PMO", ""))
        cursor.execute(query, insert)

    elif cat.get("Village_Name_PMO"):
        query = """INSERT OR IGNORE INTO village (id, name) VALUES (?, ?)"""
        insert = (cat.get("Village_Name_PMO"), cat.get("Village_Name_PMO", ""))
        cursor.execute(query, insert)

    if cat.get("Tahsil_Code_PMO"):
        query = """INSERT OR IGNORE INTO tahsil (id, name) VALUES (?, ?)"""
        insert = (cat.get("Tahsil_Code_PMO", ""), cat.get("Tahsil_Name_PMO", ""))
        cursor.execute(query, insert)

    if cat.get("Panchayat_Code_PMO"):
        query = """INSERT OR IGNORE INTO panchayat (id, name) VALUES (?, ?)"""
        insert = (cat.get("Panchayat_Code_PMO", ""), cat.get("Panchayat_Name_PMO", ""))
        cursor.execute(query, insert)


def read_members(item):
    raw = item.get("sub_table")
    if not isinstance(raw, str):
        raise ValueError("Missing or invalid member table")
    rows = json.loads(raw)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Expected a list of member objects")
    # The spider emits {} for headers and for blank body rows.
    return [row for row in rows if row]


def json_to_sqlite(conn, cursor, paths):
    for path in paths:
        logging.info(f"Processing {path}...")
        with open(path, "rb") as f:
            for item in ijson.items(f, "item"):
                if "ration_card_details" not in item and "table" in item:
                    continue  # Intermediate navigation grid from the spider.
                rcd = item.get("ration_card_details")
                rcn = rcd.get("राशनकार्ड संख्या") if isinstance(rcd, dict) else None
                if not isinstance(rcn, str) or not rcn.strip():
                    raise ValueError("Missing card number")
                categories = item.get("categories", {})
                if not isinstance(categories, dict):
                    raise ValueError("Invalid categories")
                members = read_members(item)

                with conn:
                    query = """INSERT INTO ration_card_details
                          (ration_card_number, card_type, img_url, know, mobile_number,
                            fair_price_shopkeeper_name, fps_id, village_id, plc_id,
                            unique_rc_id, url, family_members_table_id)
                           VALUES
                          (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                          ON CONFLICT(ration_card_number) DO NOTHING"""

                    insert = (
                        rcn,
                        rcd.get("कार्ड का प्रकार", ""),
                        rcd.get("img", ""),
                        rcd.get("पता", ""),
                        rcd.get("मोबाईल संख्या", ""),
                        rcd.get("उचित मूल्य दुकानदार का नाम", ""),
                        categories.get("FPS_CODE_PMO", ""),
                        categories.get("Village_Code_PMO", ""),
                        categories.get("PLC_code", ""),
                        categories.get("Unique_RC_ID", ""),
                        categories.get("url", ""),
                        rcn,
                    )

                    cursor.execute(query, insert)
                    if cursor.rowcount == 0:
                        existing = cursor.execute(
                            "SELECT * FROM ration_card_details "
                            "WHERE ration_card_number = ?",
                            (rcn,),
                        ).fetchone()
                        roster = cursor.execute(
                            "SELECT members_qty, sub_table FROM family_members_tables "
                            "WHERE id = ?",
                            (rcn,),
                        ).fetchone()
                        if (
                            existing != insert
                            or roster is None
                            or roster[0] != len(members)
                            or json.loads(roster[1]) != members
                        ):
                            raise ValueError("Conflicting records for one card number")
                        continue

                    cursor.execute(
                        "INSERT INTO family_members_tables "
                        "(id, members_qty, sub_table) "
                        "VALUES (?, ?, ?)",
                        (rcn, len(members), json.dumps(members)),
                    )
                    feed_tree(cursor, categories)

    return conn


def clean_field(f):
    try:
        f = f.replace("+", " ")
        f = f.replace("%20", " ")
        f = re.sub(r"\s+", " ", f)
        f = f.strip()
    except Exception as e:
        print(e)

    return f


def clean_decode(obj):
    return {k: urllib.parse.unquote(clean_field(v)) for k, v in obj.items()}


def main():
    path = f"{BASE_PATH}/extracted/"
    paths = get_json_files_paths(path)

    logging.info(f"Dumping results into {path}...")
    conn, cursor = create_sql_db()
    conn = json_to_sqlite(conn, cursor, paths)
    conn.close()
    logging.info("Done...")


if __name__ == "__main__":
    main()
