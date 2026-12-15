import unittest

from budget_app.errors import ValidationError
from budget_app.models import (
    MonthlySummary,
    SearchFilter,
    Transaction,
    TxType,
    parse_amount,
    parse_date,
    parse_month,
    parse_tags,
    parse_type,
)


def make_tx(**overrides: object) -> Transaction:
    data: dict[str, object] = {
        "id": "t1",
        "type": "expense",
        "date": "2026-12-01",
        "amount": 1000,
        "category": "food",
        "memo": "점심",
        "tags": ["회사"],
    }
    data.update(overrides)
    return Transaction(**data)  # type: ignore[arg-type]


class ParseTest(unittest.TestCase):
    def test_date(self) -> None:
        self.assertEqual(parse_date(" 2026-02-28 "), "2026-02-28")
        for bad in ("2026-02-30", "2026/12/01", "2026-1-5", "20261201", ""):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                parse_date(bad)

    def test_month(self) -> None:
        self.assertEqual(parse_month("2026-12"), "2026-12")
        for bad in ("2026-13", "2026-1", "202612"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                parse_month(bad)

    def test_amount(self) -> None:
        self.assertEqual(parse_amount("12,000원"), 12000)
        self.assertEqual(parse_amount(5), 5)
        for bad in ("0", "-100", "1.5", "abc", "", True):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                parse_amount(bad)  # type: ignore[arg-type]

    def test_type_aliases(self) -> None:
        self.assertIs(parse_type("수입"), TxType.INCOME)
        self.assertIs(parse_type("E"), TxType.EXPENSE)
        with self.assertRaises(ValidationError):
            parse_type("spend")

    def test_tags(self) -> None:
        self.assertEqual(parse_tags(" 점심, 회사 ,,점심"), ["점심", "회사"])
        self.assertEqual(parse_tags(None), [])


class TransactionTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        tx = make_tx(category="Food")
        self.assertEqual(tx.category, "food")  # 소문자로 정리
        self.assertEqual(Transaction.from_dict(tx.to_dict()), tx)

    def test_invalid_amount_rejected_on_creation(self) -> None:
        with self.assertRaises(ValidationError):
            make_tx(amount=0)


class SearchFilterTest(unittest.TestCase):
    def test_matches(self) -> None:
        tx = make_tx()
        self.assertTrue(SearchFilter(date_from="2026-12-01", date_to="2026-12-01").matches(tx))
        self.assertTrue(SearchFilter(keyword="점", tag="회사", type=TxType.EXPENSE).matches(tx))
        self.assertFalse(SearchFilter(month="2026-11").matches(tx))
        self.assertFalse(SearchFilter(category="cafe").matches(tx))

    def test_reversed_range_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            SearchFilter(date_from="2026-12-31", date_to="2026-12-01")


class MonthlySummaryTest(unittest.TestCase):
    def test_budget_usage(self) -> None:
        summary = MonthlySummary("2026-12", income=0, expense=1500, count=1, top_expenses=[], budget=1000)
        self.assertAlmostEqual(summary.usage_rate or 0, 150.0)
        self.assertEqual(summary.over_budget, 500)
        no_budget = MonthlySummary("2026-12", income=0, expense=1500, count=1, top_expenses=[])
        self.assertIsNone(no_budget.usage_rate)


if __name__ == "__main__":
    unittest.main()
