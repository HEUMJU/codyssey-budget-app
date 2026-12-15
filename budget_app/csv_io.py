"""CSV 가져오기/내보내기 형식 담당.

고정 스키마 (UTF-8, 헤더 포함)
| column   | required | 설명                   |
| -------- | -------- | ---------------------- |
| date     | Y        | YYYY-MM-DD             |
| type     | Y        | income / expense       |
| category | Y        | 등록된 카테고리        |
| amount   | Y        | 양수 정수              |
| memo     | N        | 문자열                 |
| tags     | N        | 쉼표(,) 구분 문자열    |
"""

import csv
from collections.abc import Iterable, Iterator
from pathlib import Path

from budget_app.errors import NotFoundError, ValidationError
from budget_app.models import Transaction

CSV_COLUMNS: tuple[str, ...] = ("date", "type", "category", "amount", "memo", "tags")
REQUIRED_COLUMNS: tuple[str, ...] = ("date", "type", "category", "amount")


def read_csv_rows(path: Path) -> Iterator[tuple[int, dict[str, str]]]:
    """CSV를 한 행씩 (줄 번호, {컬럼: 값}) 으로 내보내는 제너레이터."""
    if not path.is_file():
        raise NotFoundError(f"가져올 CSV 파일이 없습니다: {path}", hint="파일 경로와 이름을 확인하세요.")
    try:
        # utf-8-sig: 엑셀이 파일 맨 앞에 붙이는 BOM 문자도 자동으로 제거해 준다.
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames is None:  # 완전히 빈 파일
                return
            reader.fieldnames = [name.strip().lower() for name in reader.fieldnames]
            missing = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
            if missing:
                raise ValidationError(
                    f"CSV에 필수 컬럼이 없습니다: {', '.join(missing)}",
                    hint=f"첫 줄(헤더)에 {', '.join(CSV_COLUMNS)} 컬럼을 넣으세요.",
                )
            for row in reader:
                # 값이 더 많은 행은 키가 None인 항목이 생기므로 제외
                yield reader.line_num, {key: (value or "").strip() for key, value in row.items() if key}
    except UnicodeDecodeError:
        raise ValidationError(
            f"CSV 파일을 UTF-8로 읽을 수 없습니다: {path}",
            hint="엑셀이라면 '다른 이름으로 저장 → CSV UTF-8(쉼표로 분리)'로 다시 저장하세요.",
        ) from None


def write_csv(path: Path, transactions: Iterable[Transaction]) -> int:
    """거래를 고정 스키마 CSV로 쓴다. 쓴 행 수를 돌려준다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for tx in transactions:
            writer.writerow(
                {
                    "date": tx.date,
                    "type": tx.type.value,
                    "category": tx.category,
                    "amount": tx.amount,
                    "memo": tx.memo,
                    "tags": ",".join(tx.tags),
                }
            )
            count += 1
    return count
