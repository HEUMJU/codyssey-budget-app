import tempfile
import unittest
from pathlib import Path

from budget_app.errors import DataFileError, NotFoundError, ValidationError
from budget_app.models import SearchFilter, TxType
from budget_app.services import LedgerService
from budget_app.storage import TRANSACTIONS_FILE, prepare_data_dir


class ServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        prepare_data_dir(self.data_dir)
        self.service = LedgerService.from_data_dir(self.data_dir)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def add(self, date: str, amount: int, category: str = "food", type: str = "expense", memo: str = "") -> str:
        return self.service.add_transaction(date=date, type=type, category=category, amount=amount, memo=memo).id


class CrudTest(ServiceTestCase):
    def test_add_requires_registered_category(self) -> None:
        with self.assertRaises(ValidationError):
            self.add("2026-12-01", 1000, category="unknown")

    def test_recent_is_newest_first_with_limit(self) -> None:
        self.add("2026-12-01", 1)
        self.add("2026-12-03", 2)
        same_day_later = self.add("2026-12-03", 3)
        recent = self.service.recent(limit=2)
        self.assertEqual([tx.amount for tx in recent], [3, 2])
        self.assertEqual(recent[0].id, same_day_later)  # 같은 날짜면 나중에 추가한 것이 먼저

    def test_update_and_delete(self) -> None:
        tx_id = self.add("2026-12-01", 1000)
        before, after = self.service.update_transaction(tx_id, {"amount": "2,500", "memo": "수정"})
        self.assertEqual((before.amount, after.amount, after.memo), (1000, 2500, "수정"))
        self.assertEqual(self.service.get_transaction(tx_id).amount, 2500)

        self.service.delete_transaction(tx_id)
        with self.assertRaises(NotFoundError):
            self.service.delete_transaction(tx_id)

    def test_failed_update_keeps_file_unchanged(self) -> None:
        tx_id = self.add("2026-12-01", 1000)
        path = self.data_dir / TRANSACTIONS_FILE
        original = path.read_text(encoding="utf-8")
        with self.assertRaises(ValidationError):
            self.service.update_transaction(tx_id, {"amount": "-5"})
        self.assertEqual(path.read_text(encoding="utf-8"), original)
        self.assertEqual(list(self.data_dir.glob("*.tmp")), [])  # 임시 파일이 남지 않음


class CategoryTest(ServiceTestCase):
    def test_remove_in_use_category_needs_replacement(self) -> None:
        self.add("2026-12-01", 1000, category="food")
        with self.assertRaises(ValidationError):
            self.service.remove_category("food")

        moved = self.service.remove_category("food", replace_with="etc")
        self.assertEqual(moved, 1)
        self.assertNotIn("food", self.service.list_categories())
        self.assertEqual(self.service.recent(1)[0].category, "etc")

    def test_duplicate_category_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            self.service.add_category("FOOD")


class SummaryTest(ServiceTestCase):
    def test_monthly_summary_with_budget(self) -> None:
        self.add("2026-12-01", 100000, category="salary", type="income")
        self.add("2026-12-02", 7000, category="food")
        self.add("2026-12-03", 3000, category="transport")
        self.add("2026-12-04", 5000, category="food")
        self.add("2026-11-30", 99999, category="food")  # 다른 달은 제외
        self.service.set_budget("2026-12", 10000)

        summary = self.service.monthly_summary("2026-12", top=1)
        self.assertEqual((summary.income, summary.expense, summary.balance), (100000, 15000, 85000))
        self.assertEqual(summary.top_expenses, [("food", 12000)])
        self.assertEqual(summary.over_budget, 5000)

    def test_empty_month(self) -> None:
        self.assertEqual(self.service.monthly_summary("2026-01", top=5).count, 0)


class CsvTest(ServiceTestCase):
    def write_csv(self, text: str) -> Path:
        path = self.data_dir / "input.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_import_then_export(self) -> None:
        source = self.write_csv(
            "date,type,category,amount,memo,tags\n"
            "2026-12-01,expense,food,8000,점심,\"점심,회사\"\n"
            "2026-11-30,income,salary,50000,,\n"
        )
        self.assertEqual(self.service.import_csv(source), 2)
        found = self.service.search(SearchFilter(tag="회사", type=TxType.EXPENSE))
        self.assertEqual(found[0].tags, ["점심", "회사"])

        out = self.data_dir / "out.csv"
        self.assertEqual(self.service.export_csv(out, SearchFilter(month="2026-12")), 1)
        self.assertIn("2026-12-01,expense,food,8000,점심,\"점심,회사\"", out.read_text(encoding="utf-8"))

    def test_import_is_all_or_nothing(self) -> None:
        source = self.write_csv("date,type,category,amount\n2026-12-01,expense,food,8000\n2026-12-02,expense,nope,1\n")
        with self.assertRaises(ValidationError):
            self.service.import_csv(source)
        self.assertEqual(self.service.recent(10), [])

    def test_missing_required_column(self) -> None:
        with self.assertRaises(ValidationError):
            self.service.import_csv(self.write_csv("date,type,amount\n2026-12-01,expense,1\n"))


class CorruptedFileTest(ServiceTestCase):
    def test_broken_line_reports_line_number(self) -> None:
        (self.data_dir / TRANSACTIONS_FILE).write_text('{"id": "x"\n', encoding="utf-8")
        with self.assertRaises(DataFileError) as ctx:
            self.service.recent(5)
        self.assertIn("1번째 줄", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
