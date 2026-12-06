import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi import HTTPException

from backend.prediction import (
    DEMO_HISTORY_DAYS,
    MIN_REAL_HISTORY_DAYS,
    build_demo_history,
    predict_preparation,
)
from backend.main import PreparationPredictionRequest, predict_meal_preparation


ITEM = {
    "item_id": 1,
    "name": "Masala Dosa",
    "category": "snack",
    "unit": "plate",
}
SEEDED_ITEMS = [
    ITEM,
    {"item_id": 2, "name": "Veg Meals (Thali)", "category": "veg", "unit": "plate"},
    {"item_id": 3, "name": "Chicken Biryani", "category": "non_veg", "unit": "plate"},
    {"item_id": 4, "name": "Filter Coffee", "category": "beverage", "unit": "cup"},
    {"item_id": 5, "name": "Samosa", "category": "snack", "unit": "piece"},
]


class PreparationPredictionTests(unittest.TestCase):
    def test_api_route_wires_selected_item_and_context_into_planner(self):
        request = PreparationPredictionRequest(
            target_date=date(2026, 12, 4),
            meal_type="lunch",
            item_id=ITEM["item_id"],
            weather="rainy",
            is_holiday=False,
            exam_period=False,
            special_event="College Fest",
            notes="Longer service hours",
        )
        with patch("backend.main.get_food_items", return_value=[ITEM]), \
                patch("backend.main.get_prediction_history", return_value=[]) as history_query, \
                patch("backend.main.get_all_contexts", return_value=[]):
            result = predict_meal_preparation(request)

        history_query.assert_called_once_with(ITEM["item_id"], "lunch", "2026-12-04")
        self.assertEqual(result["context"]["weather"], "rainy")
        self.assertFalse(result["context"]["exam_period"])
        self.assertEqual(result["context"]["special_event"], "College Fest")
        self.assertEqual(result["context"]["notes"], "Longer service hours")
        self.assertEqual(result["data_source"]["mode"], "simulated_demo")

    def test_demo_history_is_deterministic_and_covers_context_fields(self):
        target_date = date(2026, 12, 6)
        first = build_demo_history(target_date, ITEM, "lunch")
        second = build_demo_history(target_date, ITEM, "lunch")

        self.assertEqual(len(first), DEMO_HISTORY_DAYS)
        self.assertEqual(first, second)
        self.assertEqual({row["weather"] for row in first}, {"sunny", "rainy", "cloudy", "cold"})
        self.assertTrue(any(row["is_holiday"] for row in first))
        self.assertTrue(any(row["exam_period"] for row in first))
        self.assertTrue(any(row["special_event"] for row in first))
        self.assertTrue(any(row["notes"] for row in first))
        self.assertTrue(all(
            sum((
                row["is_holiday"],
                row["exam_period"],
                bool(row["special_event"]),
            )) <= 1
            for row in first
        ))

    def test_scenario_directions_hold_for_seeded_menu_and_cold_boosts_coffee(self):
        target_date = date(2026, 12, 4)
        normal_context = {
            "weather": "sunny",
            "is_holiday": False,
            "exam_period": False,
            "special_event": "",
        }
        cases = {
            "normal": normal_context,
            "rain": dict(normal_context, weather="rainy"),
            "event": dict(normal_context, special_event="College Fest"),
            "holiday": dict(normal_context, is_holiday=True),
            "exam": dict(normal_context, exam_period=True),
        }
        predictions = {}
        for item in SEEDED_ITEMS:
            predictions[item["name"]] = {
                name: predict_preparation(item, "lunch", target_date, context, [])
                for name, context in cases.items()
            }

        for item_predictions in predictions.values():
            normal = item_predictions["normal"]["estimate"]
            for scenario in ("rain", "event", "holiday", "exam"):
                estimate = item_predictions[scenario]["estimate"]
                for key in ("expected_item_demand", "recommended_preparation"):
                    if scenario == "event":
                        self.assertGreater(estimate[key], normal[key])
                    else:
                        self.assertLess(estimate[key], normal[key])

        coffee_context = dict(normal_context, weather="cold")
        cold_coffee = predict_preparation(
            SEEDED_ITEMS[3],
            "lunch",
            target_date,
            coffee_context,
            [],
        )
        self.assertGreater(
            cold_coffee["estimate"]["expected_item_demand"],
            predictions["Filter Coffee"]["normal"]["estimate"]["expected_item_demand"],
        )

    def test_planner_rejects_overlapping_day_scenarios(self):
        request = PreparationPredictionRequest(
            target_date=date(2026, 12, 4),
            meal_type="lunch",
            item_id=ITEM["item_id"],
            is_holiday=True,
            special_event="College Fest",
        )
        with self.assertRaises(HTTPException) as raised:
            predict_meal_preparation(request)
        self.assertEqual(raised.exception.status_code, 422)

    def test_small_test_history_is_excluded_and_event_prediction_is_contextual(self):
        target_date = date(2026, 12, 6)
        test_rows = [
            {
                "meal_date": target_date - timedelta(days=day + 1),
                "customer_count_est": 1,
                "qty_prepared": 1,
                "qty_sold": 1,
                "qty_wasted": 0,
            }
            for day in range(8)
        ]
        context = {
            "weather": "sunny",
            "is_holiday": False,
            "exam_period": False,
            "special_event": "College Fest",
            "notes": "Fest day",
        }

        result = predict_preparation(ITEM, "lunch", target_date, context, test_rows)
        self.assertEqual(result["data_source"]["mode"], "simulated_demo")
        self.assertEqual(result["data_source"]["actual_history_days"], 8)
        self.assertEqual(result["data_source"]["history_days_used"], DEMO_HISTORY_DAYS)
        self.assertGreater(result["estimate"]["estimated_customers"], 1)
        self.assertGreaterEqual(
            result["estimate"]["recommended_preparation"],
            result["estimate"]["expected_item_demand"],
        )
        self.assertEqual(len(result["explanation"]["context_effects"]), 5)

    def test_event_context_changes_the_calculated_forecast(self):
        target_date = date(2026, 12, 4)
        normal_context = {
            "weather": "sunny",
            "is_holiday": False,
            "exam_period": False,
            "special_event": "",
            "notes": "",
        }
        event_context = dict(normal_context, special_event="College Fest")
        holiday_context = dict(normal_context, is_holiday=True)
        rainy_context = dict(normal_context, weather="rainy")
        notes_only_context = dict(normal_context, notes="Unexpected queue near the counter")

        normal = predict_preparation(ITEM, "lunch", target_date, normal_context, [])
        event = predict_preparation(ITEM, "lunch", target_date, event_context, [])
        holiday = predict_preparation(ITEM, "lunch", target_date, holiday_context, [])
        rainy = predict_preparation(ITEM, "lunch", target_date, rainy_context, [])
        notes_only = predict_preparation(ITEM, "lunch", target_date, notes_only_context, [])

        self.assertGreater(
            event["estimate"]["estimated_customers"],
            normal["estimate"]["estimated_customers"],
        )
        self.assertGreater(
            event["estimate"]["recommended_preparation"],
            normal["estimate"]["recommended_preparation"],
        )
        self.assertNotEqual(
            event["estimate"]["recommended_preparation"],
            event["estimate"]["expected_item_demand"],
        )
        self.assertLess(
            holiday["estimate"]["estimated_customers"],
            normal["estimate"]["estimated_customers"],
        )
        self.assertLess(
            rainy["estimate"]["estimated_customers"],
            normal["estimate"]["estimated_customers"],
        )
        self.assertEqual(
            notes_only["estimate"]["recommended_preparation"],
            normal["estimate"]["recommended_preparation"],
        )

    def test_sufficient_observed_history_is_used_and_wastage_is_explained(self):
        target_date = date(2026, 12, 6)
        history = [
            {
                "meal_date": target_date - timedelta(days=day + 1),
                "meal_type": "lunch",
                "qty_prepared": 100,
                "qty_sold": 90,
                "qty_wasted": 8,
                "customer_count_est": 200,
            }
            for day in range(MIN_REAL_HISTORY_DAYS)
        ]
        context_map = {
            row["meal_date"].isoformat(): {
                "weather": "sunny",
                "is_holiday": False,
                "exam_period": False,
                "special_event": "",
            }
            for row in history
        }

        result = predict_preparation(
            ITEM, "lunch", target_date,
            {"weather": "sunny", "is_holiday": False, "exam_period": False, "special_event": ""},
            history,
            context_map,
        )
        self.assertEqual(result["data_source"]["mode"], "observed")
        self.assertEqual(result["data_source"]["actual_history_days"], MIN_REAL_HISTORY_DAYS)
        self.assertEqual(result["explanation"]["historical_wastage_percent"], 8.0)
        self.assertLess(result["explanation"]["safety_buffer_percent"], 6.0)


if __name__ == "__main__":
    unittest.main()
