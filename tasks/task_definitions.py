"""
Task definitions and graders for the SQL Query Environment.

Each task defines:
- A natural language description
- The expected query behavior
- A grader that scores agent SQL queries (0.0 - 1.0)
"""

import sqlite3
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    country TEXT NOT NULL,
    signup_date TEXT NOT NULL,
    tier TEXT DEFAULT 'standard'  -- 'standard', 'premium', 'vip'
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price REAL NOT NULL,
    stock_quantity INTEGER NOT NULL,
    supplier_id INTEGER
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date TEXT NOT NULL,
    status TEXT NOT NULL,  -- 'pending', 'shipped', 'delivered', 'cancelled'
    total_amount REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
    review_date TEXT NOT NULL,
    body TEXT
);
"""

SCHEMA_INFO = """
Database: E-Commerce Platform

Tables:
  customers(id, name, email, country, signup_date, tier)
    - tier: 'standard', 'premium', 'vip'
  
  products(id, name, category, price, stock_quantity, supplier_id)
  
  orders(id, customer_id, order_date, status, total_amount)
    - status: 'pending', 'shipped', 'delivered', 'cancelled'
  
  order_items(id, order_id, product_id, quantity, unit_price)
  
  reviews(id, product_id, customer_id, rating, review_date, body)
    - rating: 1 to 5
"""

SEED_SQL = """
INSERT OR IGNORE INTO customers VALUES
(1,'Alice Johnson','alice@example.com','US','2022-01-15','vip'),
(2,'Bob Smith','bob@example.com','UK','2022-03-20','premium'),
(3,'Carol White','carol@example.com','US','2022-05-10','standard'),
(4,'David Lee','david@example.com','CA','2021-11-01','vip'),
(5,'Eva Brown','eva@example.com','AU','2023-02-28','standard'),
(6,'Frank Miller','frank@example.com','US','2021-07-14','premium'),
(7,'Grace Kim','grace@example.com','KR','2022-09-05','vip'),
(8,'Hank Davis','hank@example.com','UK','2023-01-10','standard'),
(9,'Iris Patel','iris@example.com','IN','2022-12-01','premium'),
(10,'Jack Wilson','jack@example.com','US','2023-03-15','standard');

INSERT OR IGNORE INTO products VALUES
(1,'Laptop Pro','Electronics',1299.99,50,101),
(2,'Wireless Mouse','Electronics',29.99,200,101),
(3,'Desk Chair','Furniture',349.99,30,102),
(4,'Standing Desk','Furniture',599.99,15,102),
(5,'Coffee Maker','Appliances',89.99,75,103),
(6,'Water Bottle','Sports',24.99,300,104),
(7,'Running Shoes','Sports',119.99,80,104),
(8,'Python Book','Books',49.99,120,105),
(9,'SQL Guide','Books',39.99,90,105),
(10,'Headphones','Electronics',199.99,60,101);

INSERT OR IGNORE INTO orders VALUES
(1,1,'2023-01-10','delivered',1329.98),
(2,1,'2023-03-15','delivered',349.99),
(3,2,'2023-02-20','delivered',229.98),
(4,3,'2023-04-01','shipped',89.99),
(5,4,'2023-01-25','delivered',1899.97),
(6,4,'2023-05-10','delivered',599.99),
(7,5,'2023-06-01','pending',24.99),
(8,6,'2023-03-20','delivered',449.98),
(9,7,'2023-04-15','delivered',1499.98),
(10,7,'2023-05-20','cancelled',119.99),
(11,8,'2023-06-10','shipped',39.99),
(12,9,'2023-02-14','delivered',279.98),
(13,10,'2023-07-01','pending',49.99),
(14,1,'2023-07-15','shipped',199.99),
(15,2,'2023-06-25','delivered',599.99);

INSERT OR IGNORE INTO order_items VALUES
(1,1,1,1,1299.99),(2,1,2,1,29.99),
(3,2,3,1,349.99),
(4,3,10,1,199.99),(5,3,2,1,29.99),
(6,4,5,1,89.99),
(7,5,1,1,1299.99),(8,5,3,1,349.99),(9,5,10,1,199.99),(10,5,6,1,24.99),
(11,6,4,1,599.99),
(12,7,6,1,24.99),
(13,8,3,1,349.99),(14,8,2,1,29.99),(15,8,5,1,89.99),
(16,9,1,1,1299.99),(17,9,10,1,199.99),
(18,10,7,1,119.99),
(19,11,9,1,39.99),
(20,12,2,2,29.99),(21,12,10,1,199.99),(22,12,6,1,24.99),
(23,13,8,1,49.99),
(24,14,10,1,199.99),
(25,15,4,1,599.99);

INSERT OR IGNORE INTO reviews VALUES
(1,1,1,5,'2023-01-20','Amazing laptop!'),
(2,1,4,4,'2023-02-10','Great performance'),
(3,1,7,5,'2023-04-20','Best purchase ever'),
(4,2,2,3,'2023-03-01','Average mouse'),
(5,3,1,5,'2023-03-25','Very comfortable'),
(6,3,6,4,'2023-04-01','Good quality'),
(7,5,3,2,'2023-04-15','Broke after 2 months'),
(8,10,7,5,'2023-05-01','Crystal clear sound'),
(9,10,9,4,'2023-03-01','Great value'),
(10,7,10,3,'2023-07-10','Decent shoes'),
(11,4,4,5,'2023-06-01','Transformed my workspace'),
(12,9,8,4,'2023-07-05','Very informative book');
"""


@dataclass
class TaskDefinition:
    task_id: str
    difficulty: str
    description: str
    hint: str


TASKS: Dict[str, TaskDefinition] = {
    "easy": TaskDefinition(
        task_id="easy",
        difficulty="easy",
        description=(
            "Find all customers from the United States ('US') who have 'vip' tier. "
            "Return their name, email, and signup_date. "
            "Order results by signup_date ascending."
        ),
        hint="Use WHERE clause with AND to filter country='US' AND tier='vip', then ORDER BY signup_date."
    ),
    "medium": TaskDefinition(
        task_id="medium",
        difficulty="medium",
        description=(
            "For each product category, calculate: "
            "(1) total revenue from delivered orders only, "
            "(2) number of distinct products sold, "
            "(3) average product rating (NULL if no reviews). "
            "Only include categories with total revenue > 500. "
            "Order by total revenue descending."
        ),
        hint=(
            "Join products → order_items → orders (filter status='delivered') "
            "and LEFT JOIN reviews. GROUP BY category. Use HAVING for revenue filter."
        )
    ),
    "hard": TaskDefinition(
        task_id="hard",
        difficulty="hard",
        description=(
            "The following query is BROKEN and/or inefficient. Fix and optimize it:\n\n"
            "SELECT c.name, COUNT(o.id) as order_count, SUM(o.total_amount) as lifetime_value\n"
            "FROM customers c\n"
            "JOIN orders o ON c.id = o.customer_id\n"
            "WHERE o.status != 'cancelled'\n"
            "HAVING lifetime_value > 500\n"
            "ORDER BY lifetime_value DESC;\n\n"
            "The query is missing GROUP BY which causes a SQL error. "
            "Fix the GROUP BY, ensure it only counts non-cancelled orders, "
            "and add: for each customer also return their tier and country. "
            "Customers with no qualifying orders should still appear with 0 count and 0 value."
        ),
        hint=(
            "Add GROUP BY c.id, c.name, c.tier, c.country. "
            "Use LEFT JOIN so customers with no non-cancelled orders still appear. "
            "Use COALESCE for NULL sums."
        )
    ),
}


def _normalize_query(query: str) -> str:
    """Normalize whitespace and case for comparison."""
    return re.sub(r'\s+', ' ', query.strip().lower())


def _run_query(conn: sqlite3.Connection, sql: str) -> Tuple[Optional[List], Optional[str], float]:
    """Execute SQL and return (rows, error, time_ms)."""
    start = time.time()
    try:
        cursor = conn.execute(sql)
        rows = cursor.fetchall()
        cols = [d[0] for d in cursor.description] if cursor.description else []
        elapsed = (time.time() - start) * 1000
        return (cols, rows), None, elapsed
    except Exception as e:
        return None, str(e), (time.time() - start) * 1000


class EasyGrader:
    """Grades the easy task: US VIP customers query."""

    EXPECTED_COLUMNS = {"name", "email", "signup_date"}
    EXPECTED_ROW_COUNT = 2  # Alice (US, vip) and David... wait David is CA. Let's check seed.
    # US+vip: Alice (id=1, US, vip), Frank is premium... 
    # From seed: id=1 Alice US vip, id=4 David CA vip, id=7 Grace KR vip
    # US+vip = only Alice (id=1)
    EXPECTED_NAMES = {"alice johnson"}

    def grade(self, conn: sqlite3.Connection, sql: str) -> Tuple[float, str]:
        result, error, _ = _run_query(conn, sql)
        if error:
            return 0.0, f"Query error: {error}"

        cols, rows = result
        col_names = {c.lower() for c in cols}

        score = 0.0
        reasons = []

        # Check required columns present (0.3)
        missing = self.EXPECTED_COLUMNS - col_names
        if not missing:
            score += 0.3
        else:
            reasons.append(f"Missing columns: {missing}")

        # Check filtering (US + vip only) — should return exactly Alice Johnson
        if rows:
            returned_names = {str(r[cols.index(next(c for c in cols if c.lower()=='name'))]).lower()
                              for r in rows if 'name' in col_names}
            if returned_names == self.EXPECTED_NAMES:
                score += 0.4
            elif returned_names & self.EXPECTED_NAMES:
                score += 0.2
                reasons.append("Partial match on expected rows")
            else:
                reasons.append(f"Wrong rows returned: {returned_names}")
        else:
            reasons.append("No rows returned")

        # Check ORDER BY signup_date (0.2): verify dates are ascending
        if rows and len(rows) > 1:
            date_col = next((i for i, c in enumerate(cols) if c.lower() == 'signup_date'), None)
            if date_col is not None:
                dates = [r[date_col] for r in rows]
                if dates == sorted(dates):
                    score += 0.3
                else:
                    reasons.append("Results not ordered by signup_date ascending")
        elif rows:
            score += 0.3  # single row trivially ordered

        # Bonus: exact correct result with no extra cols (0.1)
        if score >= 0.9 and col_names == self.EXPECTED_COLUMNS:
            score = min(1.0, score + 0.1)

        reason = "Correct!" if score >= 0.9 else "; ".join(reasons) if reasons else "Partial credit"
        return round(min(score, 1.0), 3), reason


class MediumGrader:
    """Grades the medium task: category revenue aggregation."""

    EXPECTED_COLUMNS = {"category", "total_revenue", "distinct_products", "avg_rating"}

    def grade(self, conn: sqlite3.Connection, sql: str) -> Tuple[float, str]:
        result, error, _ = _run_query(conn, sql)
        if error:
            return 0.0, f"Query error: {error}"

        cols, rows = result
        col_names_lower = [c.lower() for c in cols]
        col_set = set(col_names_lower)

        score = 0.0
        reasons = []

        # (1) Required columns present (0.25)
        required = {"category", "total_revenue", "distinct_products", "avg_rating"}
        if required <= col_set:
            score += 0.25
        else:
            found = required & col_set
            partial = len(found) / len(required) * 0.25
            score += partial
            reasons.append(f"Missing columns: {required - col_set}")

        # (2) Only delivered orders (0.25): run reference query to get expected categories
        ref_sql = """
            SELECT p.category,
                   ROUND(SUM(oi.quantity * oi.unit_price), 2) as total_revenue,
                   COUNT(DISTINCT p.id) as distinct_products
            FROM products p
            JOIN order_items oi ON p.id = oi.product_id
            JOIN orders o ON oi.order_id = o.id
            WHERE o.status = 'delivered'
            GROUP BY p.category
            HAVING total_revenue > 500
            ORDER BY total_revenue DESC
        """
        ref_result, ref_error, _ = _run_query(conn, ref_sql)
        if not ref_error:
            ref_cols, ref_rows = ref_result
            expected_cats = {r[0].lower() for r in ref_rows}
            if rows:
                cat_idx = next((i for i, c in enumerate(col_names_lower) if c == 'category'), None)
                if cat_idx is not None:
                    got_cats = {str(r[cat_idx]).lower() for r in rows}
                    if got_cats == expected_cats:
                        score += 0.25
                    elif got_cats & expected_cats:
                        score += 0.1
                        reasons.append("Category filter partially correct (check HAVING > 500 and delivered only)")
                    else:
                        reasons.append("Categories don't match expected (check delivered filter and HAVING)")
            else:
                reasons.append("No rows returned")

        # (3) Revenue > 500 filter applied (0.2)
        if rows and 'total_revenue' in col_set:
            rev_idx = col_names_lower.index('total_revenue')
            try:
                all_above = all(float(r[rev_idx]) > 500 for r in rows)
                if all_above:
                    score += 0.2
                else:
                    reasons.append("Some rows have revenue <= 500 (HAVING filter missing)")
            except (ValueError, TypeError):
                reasons.append("Could not parse total_revenue values")

        # (4) Ordered by revenue DESC (0.15)
        if rows and 'total_revenue' in col_set:
            rev_idx = col_names_lower.index('total_revenue')
            try:
                revs = [float(r[rev_idx]) for r in rows]
                if revs == sorted(revs, reverse=True):
                    score += 0.15
                else:
                    reasons.append("Not ordered by total_revenue descending")
            except (ValueError, TypeError):
                pass

        # (5) avg_rating is nullable (0.15)
        if rows and 'avg_rating' in col_set:
            score += 0.15  # presence and no crash is enough for this sub-check

        reason = "Correct!" if score >= 0.9 else "; ".join(reasons) if reasons else "Partial credit"
        return round(min(score, 1.0), 3), reason


class HardGrader:
    """Grades the hard task: fix and enhance a broken query."""

    def grade(self, conn: sqlite3.Connection, sql: str) -> Tuple[float, str]:
        result, error, _ = _run_query(conn, sql)
        if error:
            # Partial: check if GROUP BY is mentioned (basic fix attempt)
            if 'group by' in sql.lower():
                return 0.1, f"GROUP BY present but query still errors: {error}"
            return 0.0, f"Query error (missing GROUP BY?): {error}"

        cols, rows = result
        col_names_lower = [c.lower() for c in cols]
        col_set = set(col_names_lower)

        score = 0.0
        reasons = []

        # (1) Query executes without error — already confirmed (0.15)
        score += 0.15

        # (2) Has GROUP BY (0.1) — infer from results being aggregated
        # We verify by checking that name, count, sum columns all exist
        has_name = 'name' in col_set
        has_count = any('count' in c or 'order_count' in c for c in col_names_lower)
        has_sum = any('sum' in c or 'lifetime' in c or 'value' in c for c in col_names_lower)
        if has_name and has_count and has_sum:
            score += 0.1

        # (3) tier and country included (0.2)
        if 'tier' in col_set and 'country' in col_set:
            score += 0.2
        elif 'tier' in col_set or 'country' in col_set:
            score += 0.1
            reasons.append("Missing tier or country column")
        else:
            reasons.append("Missing tier and country columns")

        # (4) Excludes cancelled orders (0.2)
        # Reference: run cancelled check
        ref_sql = """
            SELECT c.name, COUNT(o.id) as order_count, COALESCE(SUM(o.total_amount),0) as lifetime_value,
                   c.tier, c.country
            FROM customers c
            LEFT JOIN orders o ON c.id = o.customer_id AND o.status != 'cancelled'
            GROUP BY c.id, c.name, c.tier, c.country
            ORDER BY lifetime_value DESC
        """  
        ref_result, ref_err, _ = _run_query(conn, ref_sql)
        if not ref_err:
            ref_cols, ref_rows = ref_result
            expected_names = {str(r[0]).lower() for r in ref_rows}
            if rows:
                name_idx = next((i for i, c in enumerate(col_names_lower) if c == 'name'), None)
                if name_idx is not None:
                    got_names = {str(r[name_idx]).lower() for r in rows}
                    if got_names == expected_names:
                        score += 0.2
                    elif got_names & expected_names:
                        score += 0.1
                        reasons.append("Partially correct result set (check cancelled filter)")
                    else:
                        reasons.append("Result set doesn't match (check cancelled exclusion)")

        # (5) Customers with 0 orders included (LEFT JOIN) (0.2)
        if rows:
            name_idx = next((i for i, c in enumerate(col_names_lower) if c == 'name'), None)
            count_idx = next((i for i, c in enumerate(col_names_lower) if 'count' in c), None)
            if name_idx is not None and count_idx is not None:
                # If any row has count=0, LEFT JOIN is working
                zero_count_rows = [r for r in rows if r[count_idx] == 0]
                if zero_count_rows or 'left join' in sql.lower():
                    score += 0.2
                else:
                    # Check if all customers are present
                    if len(rows) >= 10:
                        score += 0.1
                    reasons.append("May be missing customers with 0 non-cancelled orders (use LEFT JOIN)")

        # (6) Ordered by lifetime_value DESC (0.15)
        val_idx = next((i for i, c in enumerate(col_names_lower)
                        if 'value' in c or 'sum' in c or 'lifetime' in c), None)
        if val_idx is not None and rows:
            try:
                vals = [float(r[val_idx]) for r in rows]
                if vals == sorted(vals, reverse=True):
                    score += 0.15
                else:
                    reasons.append("Not ordered by lifetime_value descending")
            except (ValueError, TypeError):
                pass

        reason = "Correct!" if score >= 0.9 else "; ".join(reasons) if reasons else "Partial credit"
        return round(min(score, 1.0), 3), reason


GRADERS = {
    "easy": EasyGrader(),
    "medium": MediumGrader(),
    "hard": HardGrader(),
}
