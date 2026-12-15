"""출력 포맷 담당 (외부 라이브러리 없이 문자열로 표를 정렬한다).

한글은 터미널에서 영문보다 2칸을 차지한다. len()으로 맞추면 표가 어긋나므로
unicodedata.east_asian_width로 '화면에 보이는 폭'을 계산해서 맞춘다.
"""

import unicodedata
from collections.abc import Sequence
from typing import Literal

from budget_app.models import MonthlySummary, Transaction, TxType

Align = Literal["left", "right"]
MEMO_WIDTH = 24
TAGS_WIDTH = 16
BAR_WIDTH = 20
WARNING_RATE = 80.0  # 예산의 80% 이상 쓰면 주의 문구


def display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in text)


def truncate(text: str, width: int) -> str:
    """화면 폭 width를 넘으면 잘라서 '..'을 붙인다."""
    if display_width(text) <= width:
        return text
    result = ""
    for char in text:
        if display_width(result + char) > width - 2:
            break
        result += char
    return result + ".."


def pad(text: str, width: int, align: Align = "left") -> str:
    space = " " * max(width - display_width(text), 0)
    return text + space if align == "left" else space + text


def format_table(headers: Sequence[str], rows: Sequence[Sequence[str]], aligns: Sequence[Align]) -> str:
    widths = [display_width(h) for h in headers]
    for row in rows:
        widths = [max(w, display_width(cell)) for w, cell in zip(widths, row)]

    def line(cells: Sequence[str]) -> str:
        return "  ".join(pad(cell, w, a) for cell, w, a in zip(cells, widths, aligns)).rstrip()

    separator = "  ".join("-" * w for w in widths)
    return "\n".join([line(headers), separator, *(line(row) for row in rows)])


def won(amount: int) -> str:
    return f"{amount:,}원"


def format_transactions(transactions: Sequence[Transaction]) -> str:
    headers = ("ID", "날짜", "구분", "카테고리", "금액", "메모", "태그")
    aligns: tuple[Align, ...] = ("left", "left", "left", "left", "right", "left", "left")
    rows = [
        (
            tx.id,
            tx.date,
            tx.type.label,
            tx.category,
            ("+" if tx.type is TxType.INCOME else "-") + won(tx.amount),
            truncate(tx.memo, MEMO_WIDTH),
            truncate(", ".join(tx.tags), TAGS_WIDTH),
        )
        for tx in transactions
    ]
    return format_table(headers, rows, aligns)


def usage_bar(rate: float) -> str:
    filled = min(round(rate / 100 * BAR_WIDTH), BAR_WIDTH)
    return "[" + "#" * filled + "-" * (BAR_WIDTH - filled) + "]"


def format_summary(summary: MonthlySummary, top: int) -> str:
    lines = [f"===== {summary.month} 월별 요약 ====="]
    if summary.count == 0:
        lines.append("데이터 없음: 이 달에 기록된 거래가 없습니다.")
    else:
        label_rows = [
            ("총 수입", won(summary.income)),
            ("총 지출", won(summary.expense)),
            ("잔액", won(summary.balance)),
            ("거래 수", f"{summary.count}건"),
        ]
        value_width = max(display_width(v) for _, v in label_rows)
        lines += [f"{pad(label, 8)}: {pad(value, value_width, 'right')}" for label, value in label_rows]

        lines.append("")
        lines.append(f"카테고리별 지출 TOP {top}")
        if not summary.top_expenses:
            lines.append("  (지출 내역 없음)")
        else:
            name_width = max(display_width(name) for name, _ in summary.top_expenses)
            amount_width = max(display_width(won(a)) for _, a in summary.top_expenses)
            for rank, (name, amount) in enumerate(summary.top_expenses, start=1):
                share = amount / summary.expense * 100
                lines.append(f"  {rank}. {pad(name, name_width)}  {pad(won(amount), amount_width, 'right')}  ({share:.1f}%)")

    lines.append("")
    rate = summary.usage_rate
    if summary.budget is None or rate is None:
        lines.append(f"예산: 설정되지 않음 (설정: budget set -month {summary.month} -amount <금액>)")
    else:
        lines.append(f"예산    : {won(summary.budget)}")
        lines.append(f"사용률  : {rate:.1f}% {usage_bar(rate)}")
        if summary.over_budget > 0:
            lines.append(f"[경고] 예산을 {won(summary.over_budget)} 초과했습니다!")
        elif rate >= WARNING_RATE:
            lines.append(f"[주의] 예산의 {WARNING_RATE:.0f}% 이상을 사용했습니다. 남은 예산: {won(summary.budget - summary.expense)}")
        else:
            lines.append(f"남은 예산: {won(summary.budget - summary.expense)}")
    return "\n".join(lines)
