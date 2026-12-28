"""Capture Oracle demo SELECT timings and explain plans without applying indexes."""

import argparse
import json
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import oracledb


QUERIES = {
    "Q1_RECENT_ORDERS_BY_STATUS": """
        SELECT ORDER_STATUS, COUNT(*) AS ORDER_COUNT, SUM(TOTAL_AMOUNT) AS TOTAL
        FROM DEMO_DATA.ORDERS
        WHERE ORDER_DATE >= TRUNC(SYSDATE) - 30
        GROUP BY ORDER_STATUS
    """,
    "Q2_PENDING_ORDERS_BY_CUSTOMER": """
        SELECT CUSTOMER_ID, COUNT(*) AS ORDER_COUNT, SUM(TOTAL_AMOUNT) AS TOTAL
        FROM DEMO_DATA.ORDERS
        WHERE ORDER_STATUS = 'PENDING'
        GROUP BY CUSTOMER_ID
    """,
    "Q3_NORTH_REGION_RECENT_SALES": """
        SELECT CUSTOMERS.REGION, SUM(ORDERS.TOTAL_AMOUNT) AS TOTAL
        FROM DEMO_DATA.CUSTOMERS
        JOIN DEMO_DATA.ORDERS
          ON ORDERS.CUSTOMER_ID = CUSTOMERS.CUSTOMER_ID
        WHERE CUSTOMERS.REGION = 'NORTH'
          AND ORDERS.ORDER_DATE >= TRUNC(SYSDATE) - 180
        GROUP BY CUSTOMERS.REGION
    """,
    "Q4_PRODUCT_ORDER_COUNTS": """
        SELECT PRODUCT_ID, COUNT(*) AS ITEM_COUNT, SUM(QUANTITY) AS TOTAL_QUANTITY
        FROM DEMO_DATA.ORDER_ITEMS
        WHERE PRODUCT_ID = 42
        GROUP BY PRODUCT_ID
    """,
    "Q5_HIGH_VALUE_RECENT_ORDERS": """
        SELECT CUSTOMER_ID, COUNT(*) AS ORDER_COUNT, SUM(TOTAL_AMOUNT) AS TOTAL
        FROM DEMO_DATA.ORDERS
        WHERE TOTAL_AMOUNT BETWEEN 1500 AND 2200
          AND ORDER_DATE >= TRUNC(SYSDATE) - 365
        GROUP BY CUSTOMER_ID
    """,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        help="Output JSON path (defaults under data/oracle_exports/oracle_demo).",
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    password = os.getenv("DEMO_OWNER_PASSWORD")
    if not password:
        raise RuntimeError("DEMO_OWNER_PASSWORD must be set in the environment")
    host = os.getenv("ORACLE_HOST", "localhost")
    port = int(os.getenv("ORACLE_PORT", "1521"))
    service = os.getenv("ORACLE_SERVICE", "XEPDB1")
    dsn = oracledb.makedsn(host, port, service_name=service)
    output_path = args.output or (
        Path(__file__).resolve().parents[1]
        / "data"
        / "oracle_exports"
        / "oracle_demo"
        / f"performance_{args.phase}.json"
    )

    connection = oracledb.connect(
        user="DEMO_DATA",
        password=password,
        dsn=dsn,
    )
    try:
        results = []
        with connection.cursor() as cursor:
            for query_id, query in QUERIES.items():
                statement_id = (
                    f"{query_id[:8]}_{args.phase.upper()}_{int(time.time())}"
                )
                cursor.execute(
                    f"EXPLAIN PLAN SET STATEMENT_ID = '{statement_id}' FOR {query}"
                )
                cursor.execute(
                    """
                    SELECT PLAN_TABLE_OUTPUT
                    FROM TABLE(
                        DBMS_XPLAN.DISPLAY(
                            'PLAN_TABLE',
                            :statement_id,
                            'BASIC +PREDICATE'
                        )
                    )
                    """,
                    statement_id=statement_id,
                )
                plan = "\n".join(row[0] for row in cursor.fetchall())

                durations_ms = []
                result_count = 0
                for _ in range(args.repeats):
                    started = time.perf_counter()
                    cursor.execute(query)
                    rows = cursor.fetchall()
                    durations_ms.append((time.perf_counter() - started) * 1000)
                    result_count = len(rows)

                results.append(
                    {
                        "query_id": query_id,
                        "sql": " ".join(query.split()),
                        "explain_plan": plan,
                        "durations_ms": durations_ms,
                        "median_duration_ms": statistics.median(durations_ms),
                        "result_rows": result_count,
                    }
                )
    finally:
        connection.close()

    report = {
        "phase": args.phase,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "host": host,
        "service": service,
        "repeats": args.repeats,
        "index_ddl_executed": False,
        "queries": results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    for result in results:
        print(
            f"{result['query_id']}: median={result['median_duration_ms']:.3f} ms "
            f"({args.repeats} runs)"
        )
    print(f"Saved {args.phase} report: {output_path}")


if __name__ == "__main__":
    main()
