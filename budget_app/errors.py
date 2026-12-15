"""애플리케이션 예외 정의.

모든 예외는 '원인(message)'과 '해결 힌트(hint)'를 함께 가진다.
CLI는 스택트레이스 대신 이 두 줄만 보여 주고, exit_code로 종료한다.

| 예외              | exit code | 언제                                   |
| ----------------- | --------- | -------------------------------------- |
| AppError          | 1         | 그 밖의 처리 실패                      |
| ValidationError   | 2         | 사용자가 입력한 값·옵션이 잘못됨       |
| NotFoundError     | 3         | 없는 id·카테고리·파일                  |
| DataFileError     | 4         | 저장 파일이 손상되어 읽을 수 없음      |
"""


class AppError(Exception):
    """사용자에게 보여 줄 수 있는 모든 오류의 부모 클래스."""

    exit_code: int = 1

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class ValidationError(AppError):
    """입력값(날짜, 금액, 옵션 등)이 규칙에 맞지 않을 때."""

    exit_code = 2


class NotFoundError(AppError):
    """찾는 데이터(거래 id, 카테고리, 파일)가 없을 때."""

    exit_code = 3


class DataFileError(AppError):
    """저장 파일 내용이 깨져서 읽을 수 없을 때."""

    exit_code = 4
