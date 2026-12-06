import math
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence, Tuple


MIN_REAL_HISTORY_DAYS = 20
DEMO_HISTORY_DAYS = 2920
MIN_COMPARABLE_DAYS = 5
WEATHER_TYPES = ("sunny", "rainy", "cloudy", "cold")
EVENT_TYPES = ("College Fest", "Sports Day", "Cultural Day")
MEAL_CUSTOMERS = {
    "breakfast": 180,
    "lunch": 280,
    "snacks": 150,
    "dinner": 110,
}


def build_demo_history(target_date: date, item: Dict, meal_type: str) -> List[Dict]:
    """Create isolated, repeatable demo observations without writing to either database."""
    history = []
    item_id = int(item["item_id"])
    item_name = str(item["name"]).casefold()
    category = str(item.get("category") or "").casefold()

    for days_ago in range(1, DEMO_HISTORY_DAYS + 1):
        record_date = target_date - timedelta(days=days_ago)
        ordinal = record_date.toordinal()
        weather = WEATHER_TYPES[ordinal % len(WEATHER_TYPES)]

        has_event = ordinal % 31 in (5, 6)
        is_holiday = not has_event and ordinal % 29 in (3, 4)
        exam_period = not has_event and not is_holiday and ordinal % 37 in range(8, 15)
        special_event = EVENT_TYPES[ordinal % len(EVENT_TYPES)] if has_event else ""

        customers = _demo_customer_count(
            ordinal, record_date, meal_type, weather, is_holiday, exam_period, has_event
        )
        item_rate = _demo_item_rate(item_id, item_name, category, weather)
        daily_variation = 1 + 0.045 * math.sin((ordinal + item_id * 11) * 0.71)
        expected_sales = max(0, round(customers * item_rate * daily_variation))

        stockout = (ordinal + item_id * 3) % 37 == 0
        if stockout:
            prepared = max(1, round(expected_sales * 0.94))
            sold = prepared
        else:
            surplus_rate = 0.06 + 0.07 * (1 + math.sin((ordinal + item_id) * 0.43)) / 2
            prepared = max(expected_sales, round(expected_sales * (1 + surplus_rate)))
            sold = expected_sales

        leftover = max(0, prepared - sold)
        waste_share = 0.40 + 0.18 * (1 + math.sin(ordinal * 0.31)) / 2
        wasted = min(leftover, round(leftover * waste_share))
        note = ""
        if ordinal % 47 == 0:
            note = "Shorter service due to campus power interruption."
        elif ordinal % 41 == 0:
            note = "Longer queue during the lunch rush."

        history.append({
            "meal_date": record_date,
            "meal_type": meal_type,
            "qty_prepared": prepared,
            "qty_sold": sold,
            "qty_wasted": wasted,
            "customer_count_est": customers,
            "weather": weather,
            "is_holiday": is_holiday,
            "exam_period": exam_period,
            "special_event": special_event,
            "notes": note,
            "source": "simulated",
        })

    return history


def predict_preparation(
    item: Dict,
    meal_type: str,
    target_date: date,
    target_context: Dict,
    actual_history: Sequence[Dict],
    historical_contexts: Optional[Dict] = None,
) -> Dict:
    usable_history = [
        row for row in actual_history
        if row.get("customer_count_est") is not None and int(row["customer_count_est"]) > 0
    ]
    actual_days = len({str(_as_date(row["meal_date"])) for row in usable_history})

    if actual_days >= MIN_REAL_HISTORY_DAYS:
        history = [_normalize_history_row(row, historical_contexts) for row in usable_history]
        source_mode = "observed"
        source_label = "Observed canteen records"
        source_description = (
            f"Based on {actual_days} distinct observed service days for this item and meal."
        )
    else:
        history = build_demo_history(target_date, item, meal_type)
        source_mode = "simulated_demo"
        source_label = "Demonstration scenario data"
        source_description = (
            "This estimate uses a separate scenario dataset because available "
            "item-level canteen history is limited."
        )

    target = {
        **target_context,
        "weekday": target_date.weekday(),
        "weather": target_context.get("weather") or "sunny",
        "is_holiday": bool(target_context.get("is_holiday")),
        "exam_period": bool(target_context.get("exam_period")),
        "special_event": (target_context.get("special_event") or "").strip(),
    }
    cohort, cohort_basis = _select_comparable_days(history, target)
    if not cohort:
        raise ValueError("No historical meal records are available for this prediction.")

    customer_values = [float(row["customer_count_est"]) for row in cohort]
    demand_values = [float(row["qty_sold"]) for row in cohort]
    customers = _median(customer_values)
    expected_demand = _median(demand_values)
    customer_low, customer_high = _percentile_range(customer_values)
    demand_low, demand_high = _percentile_range(demand_values)

    history_prepared = sum(float(row["qty_prepared"]) for row in history)
    history_wasted = sum(float(row["qty_wasted"]) for row in history)
    waste_rate = history_wasted / history_prepared if history_prepared else 0.0
    stockout_rate = (
        sum(int(row["qty_sold"]) >= int(row["qty_prepared"]) for row in history) / len(history)
        if history else 0.0
    )
    safety_buffer = min(0.12, max(0.02, 0.06 + 0.20 * stockout_rate - 0.50 * waste_rate))
    recommended = math.ceil(expected_demand * (1 + safety_buffer))
    preparation_low = math.floor(demand_low * (1 + safety_buffer))
    preparation_high = math.ceil(demand_high * (1 + safety_buffer))

    demand_per_customer = _median([
        float(row["qty_sold"]) / max(1.0, float(row["customer_count_est"]))
        for row in cohort
    ])
    confidence = (
        "High" if len(cohort) >= 20 else
        "Medium" if len(cohort) >= 8 else
        "Low"
    )
    return {
        "item": {
            "item_id": int(item["item_id"]),
            "name": item["name"],
            "unit": item.get("unit") or "units",
        },
        "meal_type": meal_type,
        "target_date": target_date.isoformat(),
        "context": {
            "weather": target["weather"],
            "is_holiday": target["is_holiday"],
            "exam_period": target["exam_period"],
            "special_event": target["special_event"],
            "notes": (target_context.get("notes") or "").strip(),
        },
        "data_source": {
            "mode": source_mode,
            "label": source_label,
            "description": source_description,
            "actual_history_days": actual_days,
            "required_real_history_days": MIN_REAL_HISTORY_DAYS,
            "history_days_used": len(history),
        },
        "estimate": {
            "estimated_customers": round(customers),
            "customers_range": [round(customer_low), round(customer_high)],
            "expected_item_demand": round(expected_demand),
            "demand_range": [math.floor(demand_low), math.ceil(demand_high)],
            "recommended_preparation": recommended,
            "preparation_range": [preparation_low, preparation_high],
            "confidence": confidence,
            "effective_comparable_days": len(cohort),
            "minimum_context_support": len(cohort),
        },
        "explanation": {
            "demand_per_customer": round(demand_per_customer, 3),
            "safety_buffer_percent": round(safety_buffer * 100, 1),
            "historical_wastage_percent": round(waste_rate * 100, 1),
            "historical_stockout_percent": round(stockout_rate * 100, 1),
            "context_effects": _context_effects(history, target),
            "customer_estimation_method": (
                "Customer footfall is estimated as the median count across comparable service days."
            ),
            "buffer_formula": (
                "Preparation allowance is informed by the source data's wastage and sell-out patterns."
            ),
            "notes_message": (
                "Operational notes are shown for reference and are not used in numerical estimates."
            ),
            "calculation": (
                f"Expected demand is the median quantity sold across {len(cohort)} comparable "
                f"service days. The estimate uses {cohort_basis}; the range shows observed "
                "variation across that group."
            ),
        },
    }


def _normalize_history_row(row: Dict, context_map: Optional[Dict] = None) -> Dict:
    record_date = _as_date(row["meal_date"])
    context = (context_map or {}).get(record_date.isoformat(), {})
    return {
        **row,
        "meal_date": record_date,
        "customer_count_est": int(row.get("customer_count_est") or 0),
        "qty_prepared": int(row.get("qty_prepared") or 0),
        "qty_sold": int(row.get("qty_sold") or 0),
        "qty_wasted": int(row.get("qty_wasted") or 0),
        "weather": context.get("weather"),
        "is_holiday": bool(context.get("is_holiday", False)),
        "exam_period": bool(context.get("exam_period", False)),
        "special_event": context.get("special_event") or "",
        "notes": context.get("notes") or "",
        "_context_available": bool(context),
        "source": "observed",
    }


def _demo_customer_count(
    ordinal: int,
    record_date: date,
    meal_type: str,
    weather: str,
    is_holiday: bool,
    exam_period: bool,
    has_event: bool,
) -> int:
    weekday_factor = (
        0.56 if record_date.weekday() == 5 else
        0.32 if record_date.weekday() == 6 else
        1.0 + 0.035 * math.sin(record_date.weekday() * 1.7)
    )
    weather_factor = {"sunny": 1.0, "rainy": 0.70, "cloudy": 0.96, "cold": 1.0}[weather]
    scenario_factor = (
        1.48 if has_event else
        0.22 if is_holiday else
        0.32 if exam_period else
        1.0
    )
    variation = 1 + 0.035 * math.sin(ordinal * 0.37) + 0.02 * math.cos(ordinal * 0.13)
    baseline = MEAL_CUSTOMERS.get(meal_type, 150)
    return max(5, round(baseline * weekday_factor * weather_factor * scenario_factor * variation))


def _demo_item_rate(item_id: int, name: str, category: str, weather: str) -> float:
    if "dosa" in name:
        rate = 0.39
    elif "coffee" in name or "tea" in name:
        rate = 0.42
    elif "biryani" in name:
        rate = 0.23
    elif "samosa" in name:
        rate = 0.31
    else:
        rate = {
            "veg": 0.34,
            "non_veg": 0.23,
            "beverage": 0.40,
            "snack": 0.30,
        }.get(category, 0.28)

    if weather == "cold" and ("coffee" in name or "tea" in name):
        rate *= 1.30
    return max(0.08, rate + ((item_id % 7) - 3) * 0.004)


def _select_comparable_days(history: Sequence[Dict], target: Dict) -> Tuple[List[Dict], str]:
    available = [row for row in history if row.get("_context_available", True)]
    scenario = _scenario(target)
    scenario_rows = [row for row in available if _scenario(row) == scenario]

    if not scenario_rows:
        scenario_rows = [row for row in history if not row.get("_context_available", True)]
    if not scenario_rows:
        scenario_rows = list(history)

    same_weekday_weather = [
        row for row in scenario_rows
        if row["meal_date"].weekday() == target["weekday"]
        and row.get("weather") == target["weather"]
    ]
    if len(same_weekday_weather) >= MIN_COMPARABLE_DAYS:
        return same_weekday_weather, "the same item, meal, weekday, weather, and day type"

    same_weather = [row for row in scenario_rows if row.get("weather") == target["weather"]]
    if len(same_weather) >= MIN_COMPARABLE_DAYS:
        return same_weather, "the same item, meal, weather, and day type"

    same_weekday = [
        row for row in scenario_rows if row["meal_date"].weekday() == target["weekday"]
    ]
    if len(same_weekday) >= MIN_COMPARABLE_DAYS:
        return same_weekday, "the same item, meal, weekday, and day type"

    if scenario_rows:
        return scenario_rows, "the same item, meal, and day type"
    return list(history), "the available item and meal history"


def _scenario(row: Dict) -> str:
    if (row.get("special_event") or "").strip():
        return "event"
    if bool(row.get("is_holiday")):
        return "holiday"
    if bool(row.get("exam_period")):
        return "exam"
    return "normal"


def _context_effects(history: Sequence[Dict], target: Dict) -> List[Dict]:
    effects = []
    weekday_names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    current_scenario = _scenario(target)

    comparisons = [
        ("Day of week", weekday_names[target["weekday"]], "weekday"),
        ("Weather", target["weather"].capitalize(), "weather"),
        ("College holiday", "Yes" if target["is_holiday"] else "No", "holiday"),
        ("Exam period", "Yes" if target["exam_period"] else "No", "exam"),
        ("Special event", target["special_event"] or "None", "event"),
    ]
    for label, selected, feature in comparisons:
        matching, comparison = _comparison_groups(history, target, feature, current_scenario)
        if len(matching) < 2 or len(comparison) < 2:
            comparison_text = "Not enough comparable history"
        else:
            selected_median = _median([float(row["qty_sold"]) for row in matching])
            comparison_median = _median([float(row["qty_sold"]) for row in comparison])
            if comparison_median <= 0:
                comparison_text = "Not enough comparable sales"
            else:
                change = (selected_median / comparison_median - 1) * 100
                direction = "higher" if change >= 0 else "lower"
                comparison_text = (
                    f"Median sales were {abs(change):.1f}% {direction} than comparison days"
                )
        effects.append({
            "factor": label,
            "selected": selected,
            "comparison": comparison_text,
            "matching_days": len(matching),
            "comparison_days": len(comparison),
        })
    return effects


def _comparison_groups(
    history: Sequence[Dict],
    target: Dict,
    feature: str,
    current_scenario: str,
) -> Tuple[List[Dict], List[Dict]]:
    available = [row for row in history if row.get("_context_available", True)]
    if feature == "weekday":
        rows = [row for row in available if _scenario(row) == current_scenario]
        matching = [row for row in rows if row["meal_date"].weekday() == target["weekday"]]
        comparison = [row for row in rows if row["meal_date"].weekday() != target["weekday"]]
    elif feature == "weather":
        rows = [row for row in available if _scenario(row) == current_scenario]
        matching = [row for row in rows if row.get("weather") == target["weather"]]
        comparison = [row for row in rows if row.get("weather") != target["weather"]]
    elif feature == "holiday":
        rows = [
            row for row in available
            if not row.get("exam_period") and not (row.get("special_event") or "").strip()
        ]
        matching = [row for row in rows if bool(row.get("is_holiday")) == target["is_holiday"]]
        comparison = [row for row in rows if bool(row.get("is_holiday")) != target["is_holiday"]]
    elif feature == "exam":
        rows = [
            row for row in available
            if not row.get("is_holiday") and not (row.get("special_event") or "").strip()
        ]
        matching = [row for row in rows if bool(row.get("exam_period")) == target["exam_period"]]
        comparison = [row for row in rows if bool(row.get("exam_period")) != target["exam_period"]]
    else:
        rows = [
            row for row in available
            if not row.get("is_holiday") and not row.get("exam_period")
        ]
        target_has_event = bool(target["special_event"])
        matching = [
            row for row in rows
            if bool((row.get("special_event") or "").strip()) == target_has_event
        ]
        comparison = [
            row for row in rows
            if bool((row.get("special_event") or "").strip()) != target_has_event
        ]

    same_weekday_weather = [
        row for row in matching
        if row["meal_date"].weekday() == target["weekday"]
        and row.get("weather") == target["weather"]
    ]
    same_weekday_weather_other = [
        row for row in comparison
        if row["meal_date"].weekday() == target["weekday"]
        and row.get("weather") == target["weather"]
    ]
    if len(same_weekday_weather) >= 2 and len(same_weekday_weather_other) >= 2:
        return same_weekday_weather, same_weekday_weather_other

    same_weekday = [
        row for row in matching if row["meal_date"].weekday() == target["weekday"]
    ]
    same_weekday_other = [
        row for row in comparison if row["meal_date"].weekday() == target["weekday"]
    ]
    if len(same_weekday) >= 2 and len(same_weekday_other) >= 2:
        return same_weekday, same_weekday_other

    same_weather = [row for row in matching if row.get("weather") == target["weather"]]
    same_weather_other = [row for row in comparison if row.get("weather") == target["weather"]]
    if len(same_weather) >= 2 and len(same_weather_other) >= 2:
        return same_weather, same_weather_other
    return matching, comparison


def _percentile_range(values: Sequence[float]) -> Tuple[float, float]:
    return _quantile(values, 0.10), _quantile(values, 0.90)


def _median(values: Sequence[float]) -> float:
    return _quantile(values, 0.50)


def _quantile(values: Sequence[float], percentile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(ordered[lower])
    fraction = position - lower
    return float(ordered[lower]) * (1 - fraction) + float(ordered[upper]) * fraction


def _as_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
