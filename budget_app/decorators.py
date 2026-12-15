"""공통 관심사(cross-cutting concern)를 데코레이터로 분리한다.

명령 함수(cmd_add, cmd_list ...)는 "무엇을 할지"만 쓰고,
- 예외를 사용자 메시지로 바꾸기   → @handle_errors
- 실행 로그 + 실행 시간 기록      → @log_execution
는 데코레이터가 감싸서 처리한다. 명령마다 try/except와 시간 측정 코드를 반복하지 않아도 된다.
"""

import functools
import logging
import sys
import time
from collections.abc import Callable
from typing import ParamSpec, TypeVar

from budget_app.errors import AppError

logger = logging.getLogger("budget_app")

P = ParamSpec("P")  # 감싸는 함수의 매개변수 목록을 그대로 보존하기 위한 타입 변수
R = TypeVar("R")

EXIT_UNEXPECTED = 1
EXIT_FILE_ERROR = 5
EXIT_INTERRUPTED = 130  # 관례: Ctrl+C로 중단된 프로그램의 종료 코드


def _print_error(message: str, hint: str = "") -> None:
    print(f"[오류] {message}", file=sys.stderr)
    if hint:
        print(f"[힌트] {hint}", file=sys.stderr)


def handle_errors(func: Callable[P, int]) -> Callable[P, int]:
    """예외를 '원인 + 해결 힌트' 두 줄로 바꾸고 0이 아닌 종료 코드를 돌려준다.

    스택트레이스는 화면에 출력하지 않는다. 예상하지 못한 오류만 로그 파일(app.log)에 남긴다.
    """

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> int:
        try:
            return func(*args, **kwargs)
        except AppError as error:
            _print_error(error.message, error.hint)
            return error.exit_code
        except KeyboardInterrupt:
            print(file=sys.stderr)
            _print_error("사용자가 입력을 취소했습니다. 저장하지 않고 종료합니다.")
            return EXIT_INTERRUPTED
        except EOFError:
            _print_error("입력이 끝나 더 읽을 값이 없습니다.", "대화형 명령(add)은 터미널에서 직접 실행하세요.")
            return EXIT_INTERRUPTED
        except OSError as error:
            logger.exception("파일 처리 오류")
            target = f": {error.filename}" if error.filename else ""
            _print_error(
                f"파일을 읽거나 쓸 수 없습니다{target} ({error.strerror or error})",
                "경로가 맞는지, 다른 프로그램이 파일을 열고 있지 않은지, 쓰기 권한이 있는지 확인하세요.",
            )
            return EXIT_FILE_ERROR
        except Exception as error:  # 마지막 안전망: 어떤 경우에도 스택트레이스를 화면에 보이지 않는다
            logger.exception("예상하지 못한 오류")
            _print_error(
                f"예상하지 못한 오류가 발생했습니다: {type(error).__name__}: {error}",
                "데이터 폴더의 app.log에 자세한 기록이 남았습니다. 같은 문제가 반복되면 로그를 확인하세요.",
            )
            return EXIT_UNEXPECTED

    return wrapper


def log_execution(func: Callable[P, R]) -> Callable[P, R]:
    """함수 시작·종료·실패와 실행 시간(ms)을 로그 파일에 기록한다."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        start = time.perf_counter()
        logger.info("시작: %s", func.__name__)
        try:
            result = func(*args, **kwargs)
        except BaseException as error:
            elapsed = (time.perf_counter() - start) * 1000
            logger.warning("실패: %s (%.1fms) %s: %s", func.__name__, elapsed, type(error).__name__, error)
            raise
        elapsed = (time.perf_counter() - start) * 1000
        logger.info("완료: %s (%.1fms)", func.__name__, elapsed)
        return result

    return wrapper
