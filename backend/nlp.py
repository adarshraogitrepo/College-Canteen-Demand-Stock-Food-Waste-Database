import calendar
import re
from datetime import date

from backend.sql import get_connection


MONTHS = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}


def resolve_date_range(question, history=None):
    text = question.lower()
    today = date.today()

    if "last week" in text:
        end = today - __import__("datetime").timedelta(days=today.weekday() + 1)
        start = end - __import__("datetime").timedelta(days=6)
        return start.isoformat(), end.isoformat(), "Last week"
    if "this month" in text or "current month" in text:
        start = today.replace(day=1)
        end = today
        return start.isoformat(), end.isoformat(), "This month"

    month_match = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", text)
    if month_match:
        month = MONTHS[month_match.group(1)]
        year_match = re.search(r"\b(20\d{2})\b", text)
        year = int(year_match.group(1)) if year_match else today.year
        start = date(year, month, 1)
        end = date(year, month, calendar.monthrange(year, month)[1])
        label = f"{calendar.month_name[month]} {year}"
        return start.isoformat(), end.isoformat(), label

    return None, None, "All available records"


def _master_names(table, name_column, id_column):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {id_column}, {name_column} FROM {table}")
            return cur.fetchall()


def find_entity(question, table, name_column, id_column):
    text = question.lower()
    for row in _master_names(table, name_column, id_column):
        name = str(row[name_column]).lower()
        if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text):
            return row
    return None


def find_entities(question, table, name_column, id_column):
    text = question.lower()
    words = set(re.findall(r"[a-z]+", text))
    generic_words = {
        "and", "are", "average", "bought", "buy", "compare", "cost", "expenditure",
        "for", "from", "how", "in", "last", "material", "materials", "month", "much",
        "of", "on", "or", "payment", "payments", "price", "prices", "purchase",
        "purchases", "purchased", "quantity", "raw", "spent", "spend", "the", "this",
        "total", "vendor", "vendors", "was", "were", "with", "year"
    }
    matches = []
    for row in _master_names(table, name_column, id_column):
        name = str(row[name_column]).lower()
        name_words = set(re.findall(r"[a-z]+", name)) - generic_words
        if (
            re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text)
            or name_words & words
        ):
            matches.append(row)
    return matches


def find_food_item(question):
    item = find_entity(question, "food_item", "name", "item_id")
    if item:
        return item

    text_words = set(re.findall(r"[a-z]+", question.lower()))
    generic_words = {"food", "foods", "item", "items", "meal", "meals"}
    matches = []
    for row in _master_names("food_item", "name", "item_id"):
        name_words = set(re.findall(r"[a-z]+", str(row["name"]).lower())) - generic_words
        matching_words = name_words & text_words
        if matching_words:
            matches.append((len(matching_words), row))

    if not matches:
        return None
    best_score = max(score for score, _ in matches)
    best_matches = [row for score, row in matches if score == best_score]
    return best_matches[0] if len(best_matches) == 1 else None


def date_where(alias, start, end):
    if start and end:
        return f"{alias}.meal_date BETWEEN %s AND %s" if alias == "m" else f"{alias}.purchase_date BETWEEN %s AND %s"
    return "1=1"


def execute_read_only(query, params=()):
    forbidden = re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|CALL|EXEC|GRANT|REVOKE)\b", query, re.I)
    if forbidden:
        raise ValueError("Only read-only analytical queries are permitted.")
    if not re.match(r"^\s*SELECT\b", query, re.I):
        raise ValueError("Only SELECT queries are permitted.")
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall()


def meal_report(question):
    text = question.lower()
    start, end, label = resolve_date_range(question)
    item = find_entity(question, "food_item", "name", "item_id")
    params = []

    mentioned_months = [name for name in MONTHS if re.search(r"\b" + re.escape(name) + r"\b", text)]
    if "compare" in text and len(mentioned_months) >= 2 and ("consum" in text or "meal" in text or "sold" in text):
        year = date.today().year
        rows = []
        for month_name in mentioned_months:
            month_number = MONTHS[month_name]
            first = date(year, month_number, 1)
            last = date(year, month_number, calendar.monthrange(year, month_number)[1])
            if item:
                result = execute_read_only("""
                    SELECT COALESCE(SUM(ml.qty_prepared),0) AS prepared,
                           COALESCE(SUM(ml.qty_sold),0) AS sold,
                           COALESCE(SUM(ml.leftover_qty),0) AS leftover
                    FROM meal_log ml JOIN meal m ON m.meal_id=ml.meal_id
                    WHERE ml.item_id=%s AND m.meal_date BETWEEN %s AND %s
                """, (item["item_id"], first.isoformat(), last.isoformat()))[0]
            else:
                result = execute_read_only("""
                    SELECT COALESCE(SUM(qty_prepared),0) AS prepared,
                           COALESCE(SUM(qty_sold),0) AS sold,
                           COALESCE(SUM(leftover_qty),0) AS leftover
                    FROM meal_log ml JOIN meal m ON m.meal_id=ml.meal_id
                    WHERE m.meal_date BETWEEN %s AND %s
                """, (first.isoformat(), last.isoformat()))[0]
            rows.append([month_name.title(), int(result["prepared"] or 0), int(result["sold"] or 0), int(result["leftover"] or 0)])
        title_entity = item["name"] if item else "Meal"
        return {"title": f"{title_entity} Consumption Comparison", "date_range": f"{' versus '.join(m.title() for m in mentioned_months)} {year}", "summary": {}, "table": {"columns": ["Month", "Prepared", "Sold", "Leftover"], "rows": rows}, "explanation": "The periods are compared using only recorded meal transactions."}

    if "highest" in text and ("wast" in text or "waste" in text):
        rows = execute_read_only("""
            SELECT fi.name AS item_name, SUM(w.qty_wasted) AS qty_wasted
            FROM wastage_log w JOIN meal_log ml ON ml.log_id = w.log_id
            JOIN meal m ON m.meal_id = ml.meal_id JOIN food_item fi ON fi.item_id = ml.item_id
            WHERE m.meal_date BETWEEN %s AND %s
            GROUP BY fi.item_id, fi.name ORDER BY qty_wasted DESC LIMIT 5
        """, (start, end) if start else (date.min.isoformat(), date.max.isoformat()))
        return {"title": f"Highest Wastage — {label}", "date_range": label, "summary": {}, "table": {"columns": ["Food item", "Quantity wasted"], "rows": [[r["item_name"], r["qty_wasted"]] for r in rows]}, "explanation": "This report lists food items with the greatest recorded wastage."}

    if "weekday" in text and ("wast" in text or "waste" in text):
        rows = execute_read_only("""
            SELECT DAYNAME(m.meal_date) AS weekday, SUM(w.qty_wasted) AS qty_wasted
            FROM wastage_log w JOIN meal_log ml ON ml.log_id = w.log_id
            JOIN meal m ON m.meal_id = ml.meal_id
            WHERE m.meal_date BETWEEN %s AND %s
            GROUP BY DAYNAME(m.meal_date) ORDER BY qty_wasted DESC
        """, (start, end) if start else (date.min.isoformat(), date.max.isoformat()))
        return {"title": f"Wastage by Weekday — {label}", "date_range": label, "summary": {}, "table": {"columns": ["Weekday", "Quantity wasted"], "rows": [[r["weekday"], r["qty_wasted"]] for r in rows]}, "explanation": "Weekdays are ranked by total recorded wastage."}

    if "highest" in text and ("sales" in text or "sold" in text or "consum" in text):
        rows = execute_read_only("""
            SELECT fi.name AS item_name, SUM(ml.qty_sold) AS qty_sold,
                   SUM(ml.qty_sold * ml.price_per_unit) AS revenue
            FROM meal_log ml JOIN meal m ON m.meal_id = ml.meal_id
            JOIN food_item fi ON fi.item_id = ml.item_id
            WHERE m.meal_date BETWEEN %s AND %s
            GROUP BY fi.item_id, fi.name ORDER BY qty_sold DESC LIMIT 5
        """, (start, end) if start else (date.min.isoformat(), date.max.isoformat()))
        return {"title": f"Highest Sales — {label}", "date_range": label, "summary": {}, "table": {"columns": ["Food item", "Quantity sold", "Sales revenue"], "rows": [[r["item_name"], r["qty_sold"], float(r["revenue"] or 0)] for r in rows]}, "explanation": "Food items are ranked by quantity sold."}

    asks_production = re.search(r"\b(produc(?:ed|tion)?|prepared|made|cooked)\b", text)
    asks_wastage = re.search(r"\bwast(?:e|ed|age)\b", text)
    if not item and asks_production and asks_wastage:
        item = find_food_item(question)
    if item and asks_production and asks_wastage:
        date_params = (start, end) if start else (date.min.isoformat(), date.max.isoformat())
        production = execute_read_only("""
            SELECT fi.name AS item_name, fi.unit,
                   COUNT(ml.log_id) AS meal_count,
                   COALESCE(SUM(ml.qty_prepared), 0) AS qty_prepared
            FROM meal_log ml
            JOIN meal m ON m.meal_id = ml.meal_id
            JOIN food_item fi ON fi.item_id = ml.item_id
            WHERE fi.item_id = %s AND m.meal_date BETWEEN %s AND %s
            GROUP BY fi.item_id, fi.name, fi.unit
        """, (item["item_id"], *date_params))
        if not production or not production[0]["meal_count"]:
            return {
                "title": f"{item['name']} Production & Wastage — {label}",
                "date_range": label,
                "summary": {},
                "table": None,
                "explanation": f"No meal records were found for {item['name']} in this date range."
            }

        wastage = execute_read_only("""
            SELECT w.reason_code, SUM(w.qty_wasted) AS qty_wasted
            FROM wastage_log w
            JOIN meal_log ml ON ml.log_id = w.log_id
            JOIN meal m ON m.meal_id = ml.meal_id
            WHERE ml.item_id = %s AND m.meal_date BETWEEN %s AND %s
            GROUP BY w.reason_code
            ORDER BY qty_wasted DESC
        """, (item["item_id"], *date_params))
        total_wasted = sum(int(row["qty_wasted"] or 0) for row in wastage)
        unit = production[0]["unit"]
        return {
            "title": f"{item['name']} Production & Wastage — {label}",
            "date_range": label,
            "summary": {
                f"Quantity produced ({unit})": int(production[0]["qty_prepared"] or 0),
                f"Quantity wasted ({unit})": total_wasted
            },
            "table": {
                "columns": ["Wastage reason", "Quantity wasted"],
                "rows": [[row["reason_code"], int(row["qty_wasted"] or 0)] for row in wastage]
            },
            "explanation": f"Production and wastage figures are from recorded {item['name']} meal logs."
        }

    if "leftover" in text:
        query = """
            SELECT fi.name AS item_name, SUM(ml.leftover_qty) AS qty_leftover
            FROM meal_log ml JOIN meal m ON m.meal_id = ml.meal_id
            JOIN food_item fi ON fi.item_id = ml.item_id
            WHERE m.meal_date BETWEEN %s AND %s
        """
        params = [start, end] if start else [date.min.isoformat(), date.max.isoformat()]
        if item:
            query += " AND fi.item_id = %s"
            params.append(item["item_id"])
        query += " GROUP BY fi.item_id, fi.name ORDER BY qty_leftover DESC"
        rows = execute_read_only(query, tuple(params))
        total = sum(float(r["qty_leftover"] or 0) for r in rows)
        return {"title": f"Leftover Quantity — {label}", "date_range": label, "summary": {"Total leftover": int(total)}, "table": {"columns": ["Food item", "Leftover quantity"], "rows": [[r["item_name"], r["qty_leftover"]] for r in rows]}, "explanation": "Total leftover quantity is the sum of prepared quantity minus sold quantity."}

    if "wast" in text or "waste" in text:
        query = """
            SELECT fi.name AS item_name, SUM(w.qty_wasted) AS qty_wasted,
                   w.reason_code
            FROM wastage_log w JOIN meal_log ml ON ml.log_id = w.log_id
            JOIN meal m ON m.meal_id = ml.meal_id JOIN food_item fi ON fi.item_id = ml.item_id
            WHERE m.meal_date BETWEEN %s AND %s
        """
        params = [start, end] if start else [date.min.isoformat(), date.max.isoformat()]
        if item:
            query += " AND fi.item_id = %s"
            params.append(item["item_id"])
        query += " GROUP BY fi.item_id, fi.name, w.reason_code ORDER BY qty_wasted DESC"
        rows = execute_read_only(query, tuple(params))
        total = sum(float(r["qty_wasted"] or 0) for r in rows)
        item_label = item["name"] if item else "All food items"
        return {"title": f"{item_label} Wastage — {label}", "date_range": label, "summary": {"Total quantity wasted": int(total)}, "table": {"columns": ["Food item", "Reason", "Quantity wasted"], "rows": [[r["item_name"], r["reason_code"], r["qty_wasted"]] for r in rows]}, "explanation": "The result contains only wastage recorded in the database."}

    if "consum" in text or "prepared" in text or "trend" in text:
        query = """
            SELECT m.meal_date, fi.name AS item_name, SUM(ml.qty_prepared) AS prepared,
                   SUM(ml.qty_sold) AS sold, SUM(ml.leftover_qty) AS leftover
            FROM meal_log ml JOIN meal m ON m.meal_id = ml.meal_id
            JOIN food_item fi ON fi.item_id = ml.item_id
            WHERE m.meal_date BETWEEN %s AND %s
        """
        params = [start, end] if start else [date.min.isoformat(), date.max.isoformat()]
        if item:
            query += " AND fi.item_id = %s"
            params.append(item["item_id"])
        query += " GROUP BY m.meal_date, fi.item_id, fi.name ORDER BY m.meal_date"
        rows = execute_read_only(query, tuple(params))
        return {"title": f"Meal Consumption — {label}", "date_range": label, "summary": {}, "table": {"columns": ["Date", "Food item", "Prepared", "Sold", "Leftover"], "rows": [[r["meal_date"], r["item_name"], r["prepared"], r["sold"], r["leftover"]] for r in rows]}, "explanation": "Prepared, sold and leftover quantities are grouped by date and food item."}

    return {"title": "Meals & Wastage Assistant", "date_range": label, "summary": {}, "table": None, "explanation": "I could not match that question to an approved meals or wastage report. Try asking about wastage, leftover quantity, sales, consumption, or weekday wastage."}


def purchase_report(question, history=None):
    text = question.lower()
    start, end, label = resolve_date_range(question)
    materials = find_entities(question, "raw_material", "name", "material_id")
    material = find_entity(question, "raw_material", "name", "material_id")
    if not material and materials:
        material = materials[0]
    if not materials and history:
        for item in reversed(history):
            if item.get("role") == "user" and item.get("content"):
                materials = find_entities(item["content"], "raw_material", "name", "material_id")
                material = materials[0] if materials else find_entity(
                    item["content"], "raw_material", "name", "material_id"
                )
                if materials or material:
                    if material and not materials:
                        materials = [material]
                    break
    vendor = find_entity(question, "vendor", "name", "vendor_id")
    params = [start, end] if start else [date.min.isoformat(), date.max.isoformat()]

    mentioned_months = [name for name in MONTHS if re.search(r"\b" + re.escape(name) + r"\b", text)]
    if "compare" in text and len(mentioned_months) >= 2:
        year = date.today().year
        rows = []
        for month_name in mentioned_months:
            month_number = MONTHS[month_name]
            first = date(year, month_number, 1)
            last = date(year, month_number, calendar.monthrange(year, month_number)[1])
            if material:
                row = execute_read_only("""
                    SELECT COALESCE(SUM(cost),0) AS expenditure,
                           COALESCE(SUM(qty_purchased),0) AS quantity,
                           COUNT(*) AS purchase_count
                    FROM purchase WHERE material_id=%s AND purchase_date BETWEEN %s AND %s
                """, (material["material_id"], first.isoformat(), last.isoformat()))[0]
            else:
                row = execute_read_only("""
                    SELECT COALESCE(SUM(cost),0) AS expenditure,
                           COALESCE(SUM(qty_purchased),0) AS quantity,
                           COUNT(*) AS purchase_count
                    FROM purchase WHERE purchase_date BETWEEN %s AND %s
                """, (first.isoformat(), last.isoformat()))[0]
            rows.append([month_name.title(), float(row["quantity"] or 0), float(row["expenditure"] or 0), int(row["purchase_count"] or 0)])
        title_entity = material["name"] if material else "Purchase"
        return {"title": f"{title_entity} Monthly Comparison", "date_range": f"{' versus '.join(m.title() for m in mentioned_months)} {year}", "summary": {}, "table": {"columns": ["Month", "Quantity", "Expenditure", "Purchases"], "rows": rows}, "explanation": "The periods are compared using only recorded purchase transactions."}

    if "compare" in text and len(mentioned_months) == 1 and history:
        prior_month = mentioned_months[0]
        for item in reversed(history):
            if item.get("role") == "user" and item.get("content"):
                prior_text = item["content"].lower()
                prior_month_match = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", prior_text)
                if prior_month_match:
                    compared_month = prior_month_match.group(1)
                    year = date.today().year
                    periods = []
                    for month_name in (compared_month, prior_month):
                        month_number = MONTHS[month_name]
                        first = date(year, month_number, 1)
                        last = date(year, month_number, calendar.monthrange(year, month_number)[1])
                        periods.append((month_name.title(), first.isoformat(), last.isoformat()))
                    rows = []
                    for period_name, period_start, period_end in periods:
                        if material:
                            row = execute_read_only("""
                                SELECT COALESCE(SUM(cost),0) AS expenditure,
                                       COALESCE(SUM(qty_purchased),0) AS quantity,
                                       COUNT(*) AS purchase_count
                                FROM purchase WHERE material_id=%s AND purchase_date BETWEEN %s AND %s
                            """, (material["material_id"], period_start, period_end))[0]
                        else:
                            row = execute_read_only("""
                                SELECT COALESCE(SUM(cost),0) AS expenditure,
                                       COALESCE(SUM(qty_purchased),0) AS quantity,
                                       COUNT(*) AS purchase_count
                                FROM purchase WHERE purchase_date BETWEEN %s AND %s
                            """, (period_start, period_end))[0]
                        rows.append([period_name, float(row["quantity"] or 0), float(row["expenditure"] or 0), int(row["purchase_count"] or 0)])
                    title_entity = material["name"] if material else "Purchase"
                    return {"title": f"{title_entity} Monthly Comparison", "date_range": f"{compared_month.title()} versus {prior_month.title()} {year}", "summary": {}, "table": {"columns": ["Month", "Quantity", "Expenditure", "Purchases"], "rows": rows}, "explanation": "The two periods are compared using only recorded purchase transactions."}

    if "average" in text and "price" in text:
        if not material:
            return {"title": "Average Purchase Price", "date_range": label, "summary": {}, "table": None, "explanation": "Please include a raw material name, such as milk or rice."}
        if len(materials) > 1:
            return {"title": "Average Purchase Price", "date_range": label, "summary": {}, "table": None, "explanation": "Please ask for the average price of one raw material at a time."}
        row = execute_read_only("""
            SELECT COALESCE(SUM(cost),0) AS expenditure,
                   COALESCE(SUM(qty_purchased),0) AS quantity,
                   CASE WHEN SUM(qty_purchased) > 0 THEN SUM(cost)/SUM(qty_purchased) ELSE 0 END AS average_price
            FROM purchase WHERE material_id=%s AND purchase_date BETWEEN %s AND %s
        """, (material["material_id"], start, end) if start else (material["material_id"], date.min.isoformat(), date.max.isoformat()))[0]
        return {"title": f"{material['name']} Average Purchase Price — {label}", "date_range": label, "summary": {"Average purchase price": round(float(row["average_price"] or 0), 2), "Total quantity": float(row["quantity"] or 0), "Total expenditure": float(row["expenditure"] or 0)}, "table": None, "explanation": "Average price is total purchase cost divided by total quantity purchased."}

    if "highest" in text and "vendor" in text:
        rows = execute_read_only("""
            SELECT v.name AS vendor_name, COUNT(p.purchase_id) AS purchase_count, SUM(p.cost) AS expenditure
            FROM purchase p JOIN vendor v ON v.vendor_id=p.vendor_id
            WHERE p.purchase_date BETWEEN %s AND %s
            GROUP BY v.vendor_id,v.name ORDER BY expenditure DESC LIMIT 5
        """, tuple(params))
        return {"title": f"Highest-Paid Vendor — {label}", "date_range": label, "summary": {}, "table": {"columns": ["Vendor", "Purchases", "Expenditure"], "rows": [[r["vendor_name"], r["purchase_count"], float(r["expenditure"] or 0)] for r in rows]}, "explanation": "Vendors are ranked by total payments."}

    if "quantity" in text or "how much rice" in text or "purchased" in text:
        query = """
            SELECT rm.name AS material_name, rm.unit, SUM(p.qty_purchased) AS quantity,
                   SUM(p.cost) AS expenditure, COUNT(*) AS purchase_count
            FROM purchase p JOIN raw_material rm ON rm.material_id=p.material_id
            JOIN vendor v ON v.vendor_id=p.vendor_id
            WHERE p.purchase_date BETWEEN %s AND %s
        """
        query_params = list(params)
        if len(materials) > 1:
            placeholders = ", ".join(["%s"] * len(materials))
            query += f" AND rm.material_id IN ({placeholders})"
            query_params.extend(row["material_id"] for row in materials)
        elif material:
            query += " AND rm.material_id=%s"
            query_params.append(material["material_id"])
        if vendor:
            query += " AND v.vendor_id=%s"
            query_params.append(vendor["vendor_id"])
        query += " GROUP BY rm.material_id,rm.name,rm.unit ORDER BY quantity DESC"
        rows = execute_read_only(query, tuple(query_params))
        return {"title": f"Purchase Quantity — {label}", "date_range": label, "summary": {"Total quantity records": len(rows)}, "table": {"columns": ["Raw material", "Unit", "Quantity", "Expenditure", "Purchases"], "rows": [[r["material_name"], r["unit"], float(r["quantity"] or 0), float(r["expenditure"] or 0), r["purchase_count"]] for r in rows]}, "explanation": "The report reflects recorded purchase quantities."}

    if "money" in text or "spent" in text or "expenditure" in text or "cost" in text:
        query = """
            SELECT rm.name AS material_name, SUM(p.qty_purchased) AS quantity,
                   SUM(p.cost) AS expenditure, COUNT(*) AS purchase_count
            FROM purchase p JOIN raw_material rm ON rm.material_id=p.material_id
            JOIN vendor v ON v.vendor_id=p.vendor_id
            WHERE p.purchase_date BETWEEN %s AND %s
        """
        query_params = list(params)
        if len(materials) > 1:
            placeholders = ", ".join(["%s"] * len(materials))
            query += f" AND rm.material_id IN ({placeholders})"
            query_params.extend(row["material_id"] for row in materials)
        elif material:
            query += " AND rm.material_id=%s"
            query_params.append(material["material_id"])
        if vendor:
            query += " AND v.vendor_id=%s"
            query_params.append(vendor["vendor_id"])
        query += " GROUP BY rm.material_id,rm.name ORDER BY expenditure DESC"
        rows = execute_read_only(query, tuple(query_params))
        total = sum(float(r["expenditure"] or 0) for r in rows)
        count = sum(int(r["purchase_count"] or 0) for r in rows)
        name = " and ".join(row["name"] for row in materials) if materials else "All raw materials"
        return {"title": f"{name} Purchase Expenditure — {label}", "date_range": label, "summary": {"Total expenditure": round(total, 2), "Number of purchases": count}, "table": {"columns": ["Raw material", "Quantity", "Expenditure", "Purchases"], "rows": [[r["material_name"], float(r["quantity"] or 0), float(r["expenditure"] or 0), r["purchase_count"]] for r in rows]}, "explanation": "Expenditure is summed from recorded purchase invoices."}

    return {"title": "Raw Purchases Assistant", "date_range": label, "summary": {}, "table": None, "explanation": "I could not match that question to an approved purchase report. Try asking about purchase expenditure, quantity, average price, vendor payments, or monthly trends."}


def generate_analytics_report(context, question, history=None):
    if context == "meals":
        return meal_report(question)
    if context == "purchases":
        return purchase_report(question, history)
    raise ValueError("Unknown assistant context.")
