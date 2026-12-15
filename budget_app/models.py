"""모델 계층: 데이터 구조와 입력값 검증.

이 모듈은 파일도 화면도 모른다. "올바른 거래란 무엇인가"만 정의한다.
그래서 CLI(대화형 입력), CSV 가져오기, 저장 파일 읽기가 모두 같은 검증 함수를 재사용한다.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from budget_app.errors import ValidationError

_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_MONTH_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}")
_INTEGER_PATTERN = re.compile(r"-?[0-9]+")
MAX_CATEGORY_LENGTH = 20


class TxType(str, Enum):
    """거래 구분. str을 상속해서 JSON에 그대로 "income"/"expense" 문자열로 저장된다."""

    INCOME = "income"
    EXPENSE = "expense"

    @property
    def label(self) -> str:
        return "수입" if self is TxType.INCOME else "지출"


_TYPE_ALIASES: dict[str, TxType] = {
    "income": TxType.INCOME,
    "i": TxType.INCOME,
    "수입": TxType.INCOME,
    "expense": TxType.EXPENSE,
    "e": TxType.EXPENSE,
    "지출": TxType.EXPENSE,
}


# ---------------------------------------------------------------------------
# 검증 함수: 문자열을 받아 "검증된 값"을 돌려주거나 ValidationError를 던진다.
# ---------------------------------------------------------------------------
def parse_date(value: str) -> str:
    """'YYYY-MM-DD' 문자열을 검증해 그대로 돌려준다. (예: 2026-02-30은 거부)"""
    text = str(value).strip()
    if not _DATE_PATTERN.fullmatch(text):
        raise ValidationError(
            f"날짜 형식이 올바르지 않습니다: '{value}'",
            hint="YYYY-MM-DD 형식으로 입력하세요. 예: 2026-12-15",
        )
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValidationError(
            f"존재하지 않는 날짜입니다: '{value}'",
            hint="월은 01~12, 일은 그 달의 마지막 날 이하로 입력하세요.",
        ) from None
    return text


def parse_month(value: str) -> str:
    """'YYYY-MM' 문자열을 검증해 그대로 돌려준다."""
    text = str(value).strip()
    if not _MONTH_PATTERN.fullmatch(text):
        raise ValidationError(
            f"월 형식이 올바르지 않습니다: '{value}'",
            hint="YYYY-MM 형식으로 입력하세요. 예: 2026-12",
        )
    try:
        datetime.strptime(text, "%Y-%m")
    except ValueError:
        raise ValidationError(f"존재하지 않는 월입니다: '{value}'", hint="월은 01~12 사이여야 합니다.") from None
    return text


def parse_amount(value: str | int) -> int:
    """금액을 양의 정수로 바꾼다. '12,000'이나 '12000원'처럼 입력해도 받아 준다."""
    if isinstance(value, bool):  # bool은 int의 하위 클래스라서 따로 막는다.
        raise ValidationError(f"금액이 숫자가 아닙니다: {value!r}", hint="양의 정수로 입력하세요. 예: 12000")
    if isinstance(value, int):
        number = value
    else:
        text = str(value).strip().replace(",", "").removesuffix("원").strip()
        if not _INTEGER_PATTERN.fullmatch(text):
            raise ValidationError(
                f"금액은 정수여야 합니다: '{value}'",
                hint="소수점이나 문자 없이 숫자만 입력하세요. 예: 12000",
            )
        number = int(text)
    if number <= 0:
        raise ValidationError(f"금액은 0보다 커야 합니다: {number}", hint="수입·지출 구분은 type으로 하고, 금액은 양수로 입력하세요.")
    return number


def parse_type(value: str | TxType) -> TxType:
    """'income'/'expense'(또는 i/e, 수입/지출)를 TxType으로 바꾼다."""
    if isinstance(value, TxType):
        return value
    tx_type = _TYPE_ALIASES.get(str(value).strip().lower())
    if tx_type is None:
        raise ValidationError(
            f"허용되지 않은 구분입니다: '{value}'",
            hint="income(수입) 또는 expense(지출) 중 하나를 입력하세요.",
        )
    return tx_type


def parse_category(value: str) -> str:
    """카테고리 이름을 정리한다. 'Food'와 'food'가 따로 생기지 않도록 소문자로 통일한다."""
    name = str(value).strip().lower()
    if not name:
        raise ValidationError("카테고리가 비어 있습니다.", hint="카테고리 이름을 입력하세요. 예: food")
    if len(name) > MAX_CATEGORY_LENGTH or "," in name:
        raise ValidationError(
            f"사용할 수 없는 카테고리 이름입니다: '{value}'",
            hint=f"쉼표 없이 {MAX_CATEGORY_LENGTH}자 이내로 입력하세요.",
        )
    return name


def parse_memo(value: str | None) -> str:
    """메모는 선택값. 한 줄로 저장되도록 줄바꿈을 공백으로 바꾼다."""
    return " ".join(str(value or "").split())


def parse_tags(value: str | list[str] | None) -> list[str]:
    """'점심, 회사 ,점심' → ['점심', '회사'] (공백 제거, 빈 값·중복 제거, 순서 유지)"""
    if value is None:
        return []
    parts = value.split(",") if isinstance(value, str) else value
    tags: list[str] = []
    for part in parts:
        tag = str(part).strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def new_transaction_id() -> str:
    """짧은 무작위 id (예: 'a1b2c3d4'). 중복 여부는 서비스 계층에서 확인한다."""
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# 데이터 클래스
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class Transaction:
    """거래 1건. 생성되는 순간 __post_init__에서 모든 필드를 검증한다.

    그래서 Transaction 객체가 존재한다면 "검증을 통과한 데이터"라고 믿고 쓸 수 있다.
    """

    id: str
    type: TxType
    date: str  # YYYY-MM-DD
    amount: int  # 양의 정수 (원)
    category: str
    memo: str = ""
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not str(self.id).strip():
            raise ValidationError("거래 id가 비어 있습니다.")
        self.id = str(self.id).strip()
        self.type = parse_type(self.type)
        self.date = parse_date(self.date)
        self.amount = parse_amount(self.amount)
        self.category = parse_category(self.category)
        self.memo = parse_memo(self.memo)
        self.tags = parse_tags(self.tags)

    @property
    def month(self) -> str:
        return self.date[:7]

    def to_dict(self) -> dict[str, Any]:
        """JSONL 한 줄로 저장할 딕셔너리."""
        return {
            "id": self.id,
            "type": self.type.value,
            "date": self.date,
            "amount": self.amount,
            "category": self.category,
            "memo": self.memo,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transaction":
        """저장 파일에서 읽은 딕셔너리 → Transaction. 필수 키가 없으면 KeyError."""
        return cls(
            id=data["id"],
            type=data["type"],
            date=data["date"],
            amount=data["amount"],
            category=data["category"],
            memo=data.get("memo", ""),
            tags=data.get("tags", []),
        )


@dataclass(slots=True, frozen=True)
class SearchFilter:
    """search / export 조건. 값이 None인 조건은 검사하지 않는다(= 전체 허용)."""

    date_from: str | None = None
    date_to: str | None = None
    month: str | None = None
    category: str | None = None
    type: TxType | None = None
    keyword: str | None = None
    tag: str | None = None

    def __post_init__(self) -> None:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValidationError(
                f"시작일({self.date_from})이 종료일({self.date_to})보다 늦습니다.",
                hint="-from 날짜를 -to 날짜보다 같거나 이르게 입력하세요.",
            )

    def matches(self, tx: Transaction) -> bool:
        # 날짜는 YYYY-MM-DD 고정 형식이라 문자열 비교만으로 앞뒤를 판단할 수 있다.
        if self.date_from and tx.date < self.date_from:
            return False
        if self.date_to and tx.date > self.date_to:
            return False
        if self.month and tx.month != self.month:
            return False
        if self.category and tx.category != self.category:
            return False
        if self.type and tx.type is not self.type:
            return False
        if self.keyword and self.keyword.casefold() not in tx.memo.casefold():
            return False
        if self.tag and self.tag.casefold() not in (t.casefold() for t in tx.tags):
            return False
        return True


@dataclass(slots=True, frozen=True)
class MonthlySummary:
    """summary 명령의 계산 결과. 출력 형식은 formatting 모듈이 담당한다."""

    month: str
    income: int
    expense: int
    count: int
    top_expenses: list[tuple[str, int]]  # [(카테고리, 지출 합계), ...] 큰 순서
    budget: int | None = None

    @property
    def balance(self) -> int:
        return self.income - self.expense

    @property
    def usage_rate(self) -> float | None:
        """예산 대비 지출 비율(%). 예산이 없으면 None."""
        if not self.budget:
            return None
        return self.expense / self.budget * 100

    @property
    def over_budget(self) -> int:
        """예산을 초과한 금액. 초과하지 않았거나 예산이 없으면 0."""
        if not self.budget:
            return 0
        return max(self.expense - self.budget, 0)
