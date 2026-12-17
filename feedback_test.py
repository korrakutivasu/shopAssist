
"""Test add_feedback() against real orders from shopease.db."""

from datetime import datetime

from db import connect, init_db, query, transaction
import tools

TEST_EMAIL = "feedback_test@example.com"
BLOCKED = ("processing", "shipped")
INVALID_IDS = ["ORD-00000", "ORD-99999", "not-an-order", ""]

TEST_MARKER = "[feedback_test]"


def check(label, actual, expected):
    assert actual == expected, (
        f"{label}: expected {expected!r}, got {actual!r}"
    )


def saved_rows(order_id=None):
    sql = "SELECT * FROM feedback WHERE feedback LIKE ?"
    params = [f"%{TEST_MARKER}"]

    if order_id is not None:
        sql += " AND order_id = ?"
        params.append(order_id)

    return query(sql, params)


def delete_test_rows():
    with transaction() as conn:
        conn.execute(
            "DELETE FROM feedback WHERE email = ? OR feedback LIKE ?",
            (TEST_EMAIL, f"%{TEST_MARKER}")
        )


def pick_one_order_per_status():
    rows = query("""
        SELECT o.status, o.order_id, c.email
        FROM orders o
        JOIN customers c ON c.customer_id = o.customer_id
        WHERE o.order_id IN (
            SELECT MIN(order_id)
            FROM orders
            GROUP BY status
        )
        ORDER BY o.status
    """)

    return {
        row["status"]: (row["order_id"], row["email"])
        for row in rows
    }


def test_each_status(orders):
    for status, (order_id, email) in orders.items():

        feedback_text = (
            f"Feedback for a {status} order {TEST_MARKER}"
        )

        result = tools.add_feedback(
            order_id,
            email,
            4,
            feedback_text
        )

        rows = saved_rows(order_id)

        if status in BLOCKED:
            assert "error" in result, (
                f"{status}: expected an error, got {result}"
            )

            check(
                f"{status} status",
                result.get("status"),
                status
            )

            assert status in result["error"]
            check(f"{status} rows saved", len(rows), 0)

            print(f"{status:<10} {order_id}: rejected correctly")

        else:
            check(
                f"{status} success",
                result.get("success"),
                True
            )

            check(f"{status} rows saved", len(rows), 1)

            row = rows[0]

            check(
                f"{status} saved fields",
                (
                    row["order_id"],
                    row["email"],
                    row["rating"],
                    row["feedback"]
                ),
                (
                    order_id,
                    email,
                    4,
                    feedback_text
                )
            )

            datetime.fromisoformat(row["created_at"])

            print(f"{status:<10} {order_id}: accepted correctly")


def test_invalid_orders():
    before = len(saved_rows())

    for bad_id in INVALID_IDS:
        result = tools.add_feedback(
            bad_id,
            TEST_EMAIL,
            5,
            f"Invalid order test {TEST_MARKER}"
        )

        assert "error" in result, f"{bad_id!r}: got {result}"
        assert "not found" in result["error"].lower(), (
            f"{bad_id!r}: expected 'not found', got {result}"
        )

    check(
        "rows saved for invalid IDs",
        len(saved_rows()),
        before
    )

    print("Invalid order IDs: all rejected correctly")


def flush_wal():
    conn = connect()
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()


def main():
    init_db()
    delete_test_rows()

    orders = pick_one_order_per_status()

    for status in BLOCKED:
        assert status in orders, (
            f"No {status} order found. Run python generate_data.py"
        )

    test_each_status(orders)
    test_invalid_orders()

    accepted = [
        status for status in orders
        if status not in BLOCKED
    ]

    check(
        "total feedback rows",
        len(saved_rows()),
        len(accepted)
    )

    flush_wal()

    print("\nStatuses tested:", ", ".join(orders))
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
