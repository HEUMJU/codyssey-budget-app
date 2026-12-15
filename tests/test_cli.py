import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from budget_app.cli import main


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = str(Path(self._tmp.name) / "data")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *argv: str, inputs: list[str] | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), patch("builtins.input", side_effect=inputs or []):
            code = main([*argv, "-data-dir", self.data_dir])
        return code, out.getvalue(), err.getvalue()

    def test_interactive_add_reprompts_invalid_values(self) -> None:
        inputs = ["2026-02-30", "2026-12-01", "spend", "expense", "food", "-5", "8000", "점심", "회사"]
        code, out, _ = self.run_cli("add", inputs=inputs)
        self.assertEqual(code, 0)
        self.assertIn("존재하지 않는 날짜", out)
        self.assertIn("[완료] 거래를 저장했습니다. id:", out)

        code, out, _ = self.run_cli("list", "-limit", "5")
        self.assertEqual(code, 0)
        self.assertIn("점심", out)

    def test_errors_have_hint_and_nonzero_exit_without_traceback(self) -> None:
        cases = [
            (("delete", "-id", "nothere"), 3),
            (("summary", "-month", "2026-13"), 2),
            (("export", "-out", "x.csv"), 2),
            (("list", "-unknown"), 2),
        ]
        for argv, expected in cases:
            with self.subTest(argv=argv):
                code, _, err = self.run_cli(*argv)
                self.assertEqual(code, expected)
                self.assertIn("[오류]", err)
                self.assertIn("[힌트]", err)
                self.assertNotIn("Traceback", err)

    def test_double_dash_options_also_work(self) -> None:
        code, out, _ = self.run_cli("budget", "set", "--month", "2026-12", "--amount", "300000")
        self.assertEqual(code, 0)
        self.assertIn("300,000원", out)

    def test_ctrl_c_during_add_exits_130(self) -> None:
        code, _, err = self.run_cli("add", inputs=[KeyboardInterrupt()])  # type: ignore[list-item]
        self.assertEqual(code, 130)
        self.assertIn("취소", err)


if __name__ == "__main__":
    unittest.main()
