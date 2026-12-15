"""서비스 계층: 가계부의 '규칙'을 담당한다.

- 저장소(storage)에게 읽기·쓰기를 시키고, 화면 출력은 하지 않는다.
- 결과는 Transaction / MonthlySummary 같은 객체로 돌려주고, 보여 주는 방법은 CLI가 정한다.
- 그래서 같은 서비스를 나중에 웹(6-x 과제)이나 테스트 코드에서도 그대로 쓸 수 있다.
"""

import heapq
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from budget_app.csv_io import read_csv_rows, write_csv
from budget_app.errors import NotFoundError, ValidationError
from budget_app.models import (
    MonthlySummary,
    SearchFilter,
    Transaction,
    TxType,
    new_transaction_id,
    parse_category,
)
from budget_app.storage import (
    BUDGETS_FILE,
    CATEGORIES_FILE,
    TRANSACTIONS_FILE,
    BudgetStore,
    CategoryStore,
    TransactionRepository,
    create_backup,
)

UPDATABLE_FIELDS = ("date", "type", "category", "amount", "memo", "tags")
MAX_IMPORT_ERRORS_SHOWN = 10


def newest_first(transactions: Iterable[Transaction], limit: int | None = None) -> list[Transaction]:
    """거래 스트림을 최신순(날짜 내림차순)으로 정렬해 돌려준다.

    limit이 있으면 heapq.nlargest로 '상위 N개만' 들고 있으면서 스트림을 끝까지 훑는다.
    → 파일에 거래가 100만 건 있어도 메모리에는 N개만 남는다.
    같은 날짜끼리는 파일에 나중에 기록된(=나중에 추가한) 거래가 먼저 오도록 순번을 함께 비교한다.
    """
    indexed = enumerate(transactions)

    def sort_key(pair: tuple[int, Transaction]) -> tuple[str, int]:
        order, tx = pair
        return tx.date, order

    if limit is None:
        picked = sorted(indexed, key=sort_key, reverse=True)
    else:
        picked = heapq.nlargest(limit, indexed, key=sort_key)
    return [tx for _, tx in picked]


class LedgerService:
    """가계부 기능 전체를 제공하는 서비스."""

    def __init__(self, transactions: TransactionRepository, categories: CategoryStore, budgets: BudgetStore) -> None:
        self.transactions = transactions
        self.categories = categories
        self.budgets = budgets

    @classmethod
    def from_data_dir(cls, data_dir: Path) -> "LedgerService":
        return cls(
            TransactionRepository(data_dir / TRANSACTIONS_FILE),
            CategoryStore(data_dir / CATEGORIES_FILE),
            BudgetStore(data_dir / BUDGETS_FILE),
        )

    # ------------------------------------------------------------------
    # 카테고리
    # ------------------------------------------------------------------
    def list_categories(self) -> list[str]:
        return self.categories.load()

    def ensure_category(self, name: str) -> str:
        """등록된 카테고리인지 확인하고, 정리된 이름을 돌려준다."""
        category = parse_category(name)
        registered = self.list_categories()
        if category not in registered:
            raise ValidationError(
                f"등록되지 않은 카테고리입니다: '{category}'",
                hint=f"사용 가능: {', '.join(registered)} / 새로 만들려면 'category add {category}'를 먼저 실행하세요.",
            )
        return category

    def add_category(self, name: str) -> str:
        category = parse_category(name)
        if category in self.list_categories():
            raise ValidationError(f"이미 있는 카테고리입니다: '{category}'", hint="'category list'로 목록을 확인하세요.")
        self.categories.add(category)
        return category

    def count_category_usage(self, name: str) -> int:
        return sum(1 for tx in self.transactions if tx.category == name)

    def remove_category(self, name: str, replace_with: str | None = None) -> int:
        """카테고리를 삭제한다. 대체 카테고리로 옮긴 거래 수를 돌려준다.

        사용 중인 카테고리는 replace_with 없이는 삭제를 막는다.
        """
        category = parse_category(name)
        registered = self.list_categories()
        if category not in registered:
            raise NotFoundError(f"없는 카테고리입니다: '{category}'", hint="'category list'로 목록을 확인하세요.")
        if len(registered) == 1:
            raise ValidationError("마지막 남은 카테고리는 삭제할 수 없습니다.", hint="다른 카테고리를 먼저 추가하세요.")

        target: str | None = None
        if replace_with is not None:
            target = parse_category(replace_with)
            if target == category:
                raise ValidationError("삭제할 카테고리와 대체 카테고리가 같습니다.", hint="다른 카테고리를 지정하세요.")
            if target not in registered:
                raise NotFoundError(
                    f"대체 카테고리가 없습니다: '{target}'",
                    hint=f"'category add {target}'로 먼저 만들거나 기존 카테고리를 지정하세요.",
                )

        used = self.count_category_usage(category)
        if used and target is None:
            raise ValidationError(
                f"'{category}' 카테고리를 사용하는 거래가 {used}건 있어 삭제할 수 없습니다.",
                hint=f"거래를 옮길 대체 카테고리를 지정하세요. 예: category remove {category} -replace-with etc",
            )
        if used and target is not None:
            # 거래를 먼저 옮기고 나서 카테고리를 지운다.
            # 중간에 실패해도 "아무도 안 쓰는 카테고리가 남는" 안전한 상태가 된다.
            self.transactions.rewrite(lambda tx: replace(tx, category=target) if tx.category == category else tx)
        self.categories.remove(category)
        return used

    # ------------------------------------------------------------------
    # 거래 CRUD
    # ------------------------------------------------------------------
    @staticmethod
    def _unique_id(taken: set[str]) -> str:
        while True:
            tx_id = new_transaction_id()
            if tx_id not in taken:
                taken.add(tx_id)
                return tx_id

    def add_transaction(
        self,
        *,
        date: str,
        type: str | TxType,
        category: str,
        amount: str | int,
        memo: str = "",
        tags: str | list[str] | None = None,
    ) -> Transaction:
        tx = Transaction(
            id=self._unique_id(self.transactions.ids()),
            type=type,
            date=date,
            amount=amount,
            category=self.ensure_category(category),
            memo=memo,
            tags=tags or [],
        )
        self.transactions.add(tx)
        return tx

    def get_transaction(self, tx_id: str) -> Transaction:
        tx = self.transactions.get(tx_id.strip())
        if tx is None:
            raise NotFoundError(f"id가 '{tx_id}'인 거래가 없습니다.", hint="'list' 또는 'search'로 id를 확인하세요.")
        return tx

    def recent(self, limit: int) -> list[Transaction]:
        return newest_first(self.transactions, limit)

    def search(self, condition: SearchFilter, limit: int | None = None) -> list[Transaction]:
        # 제너레이터 표현식: 파일을 한 줄씩 읽으면서 조건에 맞는 거래만 흘려보낸다.
        matched = (tx for tx in self.transactions if condition.matches(tx))
        return newest_first(matched, limit)

    def update_transaction(self, tx_id: str, changes: dict[str, Any]) -> tuple[Transaction, Transaction]:
        """(옵션 방식) 지정한 필드만 바꾼다. (수정 전, 수정 후)를 돌려준다."""
        unknown = set(changes) - set(UPDATABLE_FIELDS)
        if unknown:
            raise ValidationError(f"수정할 수 없는 항목입니다: {', '.join(sorted(unknown))}")
        if not changes:
            raise ValidationError(
                "수정할 항목이 없습니다.",
                hint="-date, -type, -category, -amount, -memo, -tags 중 하나 이상을 지정하세요.",
            )
        before = self.get_transaction(tx_id)
        if "category" in changes:
            changes = {**changes, "category": self.ensure_category(changes["category"])}
        after = replace(before, **changes)  # replace도 __post_init__을 거치므로 새 값이 검증된다
        self.transactions.rewrite(lambda tx: after if tx.id == before.id else tx)
        return before, after

    def delete_transaction(self, tx_id: str) -> Transaction:
        target = self.get_transaction(tx_id)
        self.transactions.rewrite(lambda tx: None if tx.id == target.id else tx)
        return target

    # ------------------------------------------------------------------
    # 요약 · 예산
    # ------------------------------------------------------------------
    def monthly_summary(self, month: str, top: int) -> MonthlySummary:
        income = expense = count = 0
        spent_by_category: dict[str, int] = defaultdict(int)
        for tx in self.transactions:  # 한 번 훑으면서 합계만 누적 (거래 목록을 모아 두지 않음)
            if tx.month != month:
                continue
            count += 1
            if tx.type is TxType.INCOME:
                income += tx.amount
            else:
                expense += tx.amount
                spent_by_category[tx.category] += tx.amount
        top_expenses = sorted(spent_by_category.items(), key=lambda item: (-item[1], item[0]))[:top]
        return MonthlySummary(
            month=month,
            income=income,
            expense=expense,
            count=count,
            top_expenses=top_expenses,
            budget=self.budgets.get(month),
        )

    def set_budget(self, month: str, amount: int) -> None:
        self.budgets.set(month, amount)

    def get_budget(self, month: str) -> int | None:
        return self.budgets.get(month)

    def list_budgets(self) -> dict[str, int]:
        return self.budgets.load()

    # ------------------------------------------------------------------
    # 가져오기 · 내보내기 · 백업
    # ------------------------------------------------------------------
    def _row_to_transaction(self, row: dict[str, str], categories: set[str], tx_id: str) -> Transaction:
        category = parse_category(row.get("category", ""))
        if category not in categories:
            raise ValidationError(f"등록되지 않은 카테고리 '{category}'")
        return Transaction(
            id=tx_id,
            type=row.get("type", ""),
            date=row.get("date", ""),
            amount=row.get("amount", ""),
            category=category,
            memo=row.get("memo", ""),
            tags=row.get("tags", ""),
        )

    def import_csv(self, path: Path) -> int:
        """CSV 거래를 일괄 등록한다. 가져온 건수를 돌려준다.

        1차: CSV를 스트리밍하며 모든 행을 검증만 한다. 잘못된 행이 하나라도 있으면 아무것도 저장하지 않는다.
        2차: 다시 스트리밍하며 한 행씩 저장 파일에 덧붙인다.
        → 반쯤만 들어간 어중간한 상태가 생기지 않고, CSV 전체를 메모리에 올리지도 않는다.
        """
        categories = set(self.list_categories())
        errors: list[str] = []
        for line_no, row in read_csv_rows(path):
            try:
                self._row_to_transaction(row, categories, tx_id="validate-only")
            except ValidationError as error:
                errors.append(f"{line_no}행: {error.message}")
        if errors:
            shown = "\n  ".join(errors[:MAX_IMPORT_ERRORS_SHOWN])
            more = f"\n  ... 외 {len(errors) - MAX_IMPORT_ERRORS_SHOWN}개" if len(errors) > MAX_IMPORT_ERRORS_SHOWN else ""
            raise ValidationError(
                f"CSV에서 잘못된 행 {len(errors)}개를 찾아 아무것도 가져오지 않았습니다.\n  {shown}{more}",
                hint="해당 행을 고친 뒤 다시 실행하세요. 카테고리가 없다면 'category add <이름>'으로 먼저 등록하세요.",
            )

        taken = self.transactions.ids()

        def validated() -> Iterator[Transaction]:
            for _, row in read_csv_rows(path):
                yield self._row_to_transaction(row, categories, self._unique_id(taken))

        return self.transactions.add_many(validated())

    def export_csv(self, path: Path, condition: SearchFilter) -> int:
        """조건에 맞는 거래를 날짜 오름차순으로 CSV에 쓴다. 쓴 건수를 돌려준다."""
        matched = (tx for tx in self.transactions if condition.matches(tx))
        return write_csv(path, sorted(matched, key=lambda tx: tx.date))

    def backup(self, backup_dir: Path) -> Path:
        files = [self.transactions.path, self.categories.path, self.budgets.path]
        return create_backup(files, backup_dir)
