"""저장소 계층: JSONL 파일 입출력만 담당한다.

- 저장 형식: JSONL (한 줄 = JSON 객체 1개)
  줄 단위로 끊어 읽을 수 있어서 제너레이터로 '한 줄씩' 스트리밍하기 좋다.
- 추가(add)는 파일 끝에 한 줄을 덧붙인다(append).
- 수정·삭제처럼 기존 내용을 바꾸는 작업은 임시 파일에 전부 새로 쓴 다음
  os.replace()로 원본과 한 번에 교체한다(원자적 교체).
  중간에 프로그램이 죽어도 원본은 "바뀌기 전" 또는 "바뀐 후" 둘 중 하나로만 남는다.
"""

import json
import os
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from budget_app.errors import DataFileError, NotFoundError, ValidationError
from budget_app.models import Transaction, parse_amount, parse_category, parse_month

TRANSACTIONS_FILE = "transactions.jsonl"
CATEGORIES_FILE = "categories.jsonl"
BUDGETS_FILE = "budgets.jsonl"
DEFAULT_CATEGORIES = ("food", "transport", "rent", "shopping", "allowance", "salary", "etc")

_CORRUPTED_HINT = "파일이 손상되었을 수 있습니다. 해당 줄을 고치거나 data/backups의 백업 파일로 복구하세요."


# ---------------------------------------------------------------------------
# JSONL 공통 함수
# ---------------------------------------------------------------------------
def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """파일을 한 줄씩 읽어 딕셔너리를 하나씩 내보낸다(yield).

    readlines()처럼 전체를 리스트로 만들지 않으므로, 파일이 아무리 커도
    메모리에는 '지금 읽는 한 줄'만 올라간다.
    """
    if not path.exists():
        return
    with path.open(encoding="utf-8") as file:
        for line_no, line in enumerate(file, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                raise DataFileError(f"{path.name}의 {line_no}번째 줄을 읽을 수 없습니다.", hint=_CORRUPTED_HINT) from None
            if not isinstance(record, dict):
                raise DataFileError(f"{path.name}의 {line_no}번째 줄이 JSON 객체가 아닙니다.", hint=_CORRUPTED_HINT)
            yield record


def _to_line(record: dict[str, Any]) -> str:
    # ensure_ascii=False: 한글 메모를 \uXXXX가 아닌 사람이 읽을 수 있는 글자로 저장
    return json.dumps(record, ensure_ascii=False) + "\n"


def append_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> int:
    """파일 끝에 레코드를 덧붙인다. 덧붙인 줄 수를 돌려준다."""
    count = 0
    with path.open("a", encoding="utf-8", newline="\n") as file:
        for record in records:
            file.write(_to_line(record))
            count += 1
        file.flush()
        os.fsync(file.fileno())  # 운영체제 버퍼에만 두지 말고 디스크까지 기록
    return count


def atomic_write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> int:
    """임시 파일에 전부 쓴 뒤 원본과 교체한다. 쓴 줄 수를 돌려준다.

    records로 '같은 파일을 읽는 제너레이터'를 넘겨도 안전하다.
    원본을 끝까지 읽고 파일을 닫은 다음에야 교체가 일어나기 때문이다.
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        count = 0
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            for record in records:
                file.write(_to_line(record))
                count += 1
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, path)  # 같은 폴더 안의 rename은 원자적으로 동작한다
    except BaseException:
        tmp_path.unlink(missing_ok=True)  # 실패하면 임시 파일만 지우고 원본은 그대로 둔다
        raise
    return count


# ---------------------------------------------------------------------------
# 거래 저장소
# ---------------------------------------------------------------------------
class TransactionRepository:
    """transactions.jsonl 담당. 거래를 '스트림'으로 다룬다."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def __iter__(self) -> Iterator[Transaction]:
        """저장된 거래를 파일 순서대로 하나씩 내보내는 제너레이터."""
        for record in iter_jsonl(self.path):
            try:
                yield Transaction.from_dict(record)
            except (KeyError, TypeError, ValidationError) as error:
                detail = error.message if isinstance(error, ValidationError) else f"필드 누락/형식 오류({error})"
                raise DataFileError(
                    f"{self.path.name}에 잘못된 거래가 있습니다 (id={record.get('id')!r}): {detail}",
                    hint=_CORRUPTED_HINT,
                ) from None

    def ids(self) -> set[str]:
        """id 중복 검사용. 거래 전체가 아니라 id 문자열만 모은다."""
        return {tx.id for tx in self}

    def get(self, tx_id: str) -> Transaction | None:
        # next(): 찾는 순간 읽기를 멈춘다. 나머지 줄은 읽지 않는다.
        return next((tx for tx in self if tx.id == tx_id), None)

    def add(self, transaction: Transaction) -> None:
        append_jsonl(self.path, [transaction.to_dict()])

    def add_many(self, transactions: Iterable[Transaction]) -> int:
        return append_jsonl(self.path, (tx.to_dict() for tx in transactions))

    def rewrite(self, transform: Callable[[Transaction], Transaction | None]) -> int:
        """모든 거래에 transform을 적용해 파일을 원자적으로 다시 쓴다.

        transform이 None을 돌려주면 그 거래는 삭제된다. update/delete/카테고리 이동이 이 함수를 공유한다.
        """

        def transformed() -> Iterator[dict[str, Any]]:
            for tx in self:
                result = transform(tx)
                if result is not None:
                    yield result.to_dict()

        return atomic_write_jsonl(self.path, transformed())


# ---------------------------------------------------------------------------
# 카테고리·예산 저장소 (데이터가 작아서 통째로 읽고 통째로 쓴다)
# ---------------------------------------------------------------------------
class CategoryStore:
    """categories.jsonl 담당. 한 줄 = {"name": "food"}"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[str]:
        return [parse_category(record["name"]) for record in iter_jsonl(self.path) if "name" in record]

    def save(self, names: Iterable[str]) -> None:
        atomic_write_jsonl(self.path, ({"name": name} for name in names))

    def ensure_defaults(self) -> bool:
        """(정책 A) 카테고리가 하나도 없으면 기본 카테고리를 만든다. 만들었으면 True."""
        if self.load():
            return False
        self.save(DEFAULT_CATEGORIES)
        return True

    def add(self, name: str) -> None:
        names = self.load()
        names.append(name)
        self.save(names)

    def remove(self, name: str) -> None:
        self.save(n for n in self.load() if n != name)


class BudgetStore:
    """budgets.jsonl 담당. 한 줄 = {"month": "2026-12", "amount": 300000}"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, int]:
        budgets: dict[str, int] = {}
        for record in iter_jsonl(self.path):
            try:
                budgets[parse_month(record["month"])] = parse_amount(record["amount"])
            except (KeyError, ValidationError):
                raise DataFileError(f"{self.path.name}에 잘못된 예산 데이터가 있습니다: {record}", hint=_CORRUPTED_HINT) from None
        return budgets

    def get(self, month: str) -> int | None:
        return self.load().get(month)

    def set(self, month: str, amount: int) -> None:
        budgets = self.load()
        budgets[month] = amount  # 같은 달이 있으면 덮어쓴다(upsert)
        atomic_write_jsonl(self.path, ({"month": m, "amount": a} for m, a in sorted(budgets.items())))


# ---------------------------------------------------------------------------
# 데이터 폴더 준비 / 백업
# ---------------------------------------------------------------------------
def prepare_data_dir(data_dir: Path) -> list[str]:
    """데이터 폴더와 저장 파일이 없으면 만든다. 사용자에게 보여 줄 안내 문구 목록을 돌려준다."""
    notices: list[str] = []
    if not data_dir.exists():
        data_dir.mkdir(parents=True)
        notices.append(f"데이터 폴더를 새로 만들었습니다: {data_dir.resolve()}")
    elif not data_dir.is_dir():
        raise NotFoundError(f"데이터 경로가 폴더가 아닙니다: {data_dir}", hint="-data-dir에 폴더 경로를 지정하세요.")

    for name in (TRANSACTIONS_FILE, BUDGETS_FILE):
        path = data_dir / name
        if not path.exists():
            path.touch()
            notices.append(f"빈 저장 파일을 만들었습니다: {name}")

    if CategoryStore(data_dir / CATEGORIES_FILE).ensure_defaults():
        notices.append(f"기본 카테고리를 만들었습니다: {', '.join(DEFAULT_CATEGORIES)}")
    return notices


def create_backup(files: Iterable[Path], backup_dir: Path) -> Path:
    """저장 파일들을 타임스탬프가 붙은 zip 하나로 묶는다. (예: backup-20261215-213000.zip)"""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"backup-{stamp}.zip"
    suffix = 1
    while target.exists():  # 같은 초에 두 번 실행해도 이전 백업을 덮어쓰지 않도록
        target = backup_dir / f"backup-{stamp}-{suffix}.zip"
        suffix += 1
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            if path.exists():
                archive.write(path, arcname=path.name)
    return target
