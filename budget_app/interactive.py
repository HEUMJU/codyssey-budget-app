"""대화형 입력 도우미.

잘못 입력하면 프로그램을 끝내지 않고 이유를 알려 준 뒤 같은 항목을 다시 묻는다.
검증 규칙은 models의 parse_* 함수를 그대로 재사용한다(규칙은 한 곳에만 있다).
"""

from collections.abc import Callable
from typing import TypeVar

from budget_app.errors import ValidationError

T = TypeVar("T")


def ask(label: str, parse: Callable[[str], T], default: str | None = None) -> T:
    """값을 입력받아 parse로 검증한다. 통과할 때까지 반복한다.

    default가 있으면 그냥 Enter를 눌렀을 때 default 값을 쓴다.
    """
    suffix = f" [{default}]" if default else ""
    while True:
        raw = input(f"{label}{suffix}: ").strip()
        if not raw and default is not None:
            raw = default
        try:
            return parse(raw)
        except ValidationError as error:
            print(f"  -> {error.message}")
            if error.hint:
                print(f"     {error.hint}")


def confirm(question: str) -> bool:
    """y/n 질문. Enter만 누르면 '아니요'."""
    while True:
        answer = input(f"{question} (y/N): ").strip().lower()
        if answer in ("y", "yes", "예", "ㅛ"):
            return True
        if answer in ("", "n", "no", "아니요", "ㅜ"):
            return False
        print("  -> y 또는 n으로 답해 주세요.")
