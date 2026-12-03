import uuid

from fastapi import APIRouter, Depends
from psycopg2.extras import Json, RealDictCursor
from scripts.db import get_db_connection

from security.deps import MEMBER, VIEWER

router = APIRouter()


@router.get("/balance-sheet", dependencies=[VIEWER])
def get_balance_sheet(conn=Depends(get_db_connection)):
    """Get all active balance sheet items"""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT item_id, type, category, name, annual_data, status
            FROM annual_balance_sheet
            WHERE status = 'active'
            ORDER BY type, category, name
        """)

        items = cur.fetchall()

        # Transform annual_data from list of dicts to year-keyed format
        result = {
            "assets": {"cash": [], "investments": [], "housing": [], "vehicles": [], "other": []},
            "liabilities": {"carLoans": [], "mortgage": [], "otherLoans": []},
        }

        for item in items:
            item_type = item["type"]
            category = item["category"]

            # Convert annual_data list to year-keyed dict
            annual_dict = {}
            if item["annual_data"]:
                for entry in item["annual_data"]:
                    for year, value in entry.items():
                        annual_dict[int(year)] = value

            formatted_item = {"item_id": item["item_id"], "name": item["name"], **annual_dict}

            if item_type in result and category in result[item_type]:
                result[item_type][category].append(formatted_item)

        return result


@router.post("/balance-sheet", dependencies=[MEMBER])
def create_balance_sheet_item(data: dict, conn=Depends(get_db_connection)):
    """Create a new balance sheet item"""
    item_id = str(uuid.uuid4())
    item_type = data.get("type")
    category = data.get("category")
    name = data.get("name")
    annual_data = data.get("annual_data", [])

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            INSERT INTO annual_balance_sheet (item_id, type, category, name, annual_data, status)
            VALUES (%s, %s, %s, %s, %s, 'active')
            RETURNING item_id
        """,
            (item_id, item_type, category, name, Json(annual_data)),
        )

        conn.commit()

        return {"item_id": item_id, "message": "Item created successfully"}


@router.put("/balance-sheet/{item_id}", dependencies=[MEMBER])
def update_balance_sheet_item(item_id: str, data: dict, conn=Depends(get_db_connection)):
    """Update an existing balance sheet item"""
    item_type = data.get("type")
    category = data.get("category")
    name = data.get("name")
    annual_data = data.get("annual_data", [])

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            UPDATE annual_balance_sheet
            SET type = %s, category = %s, name = %s, annual_data = %s
            WHERE item_id = %s AND status = 'active'
            RETURNING item_id
        """,
            (item_type, category, name, Json(annual_data), item_id),
        )

        result = cur.fetchone()
        conn.commit()

        if result:
            return {"item_id": item_id, "message": "Item updated successfully"}
        else:
            return {"error": "Item not found or already archived"}


@router.patch("/balance-sheet/{item_id}/archive", dependencies=[MEMBER])
def archive_balance_sheet_item(item_id: str, conn=Depends(get_db_connection)):
    """Archive a balance sheet item (soft delete)"""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            UPDATE annual_balance_sheet
            SET status = 'archived'
            WHERE item_id = %s AND status = 'active'
            RETURNING item_id
        """,
            (item_id,),
        )

        result = cur.fetchone()
        conn.commit()

        if result:
            return {"item_id": item_id, "message": "Item archived successfully"}
        else:
            return {"error": "Item not found or already archived"}
