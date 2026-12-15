"""콘솔 용돈 기입장(가계부) 애플리케이션."""

import logging

__version__ = "1.0.0"

# 로그 설정 전에 오류가 나더라도 파이썬 기본 처리기가 화면에 스택트레이스를 찍지 않도록
# 아무 일도 하지 않는 핸들러를 먼저 달아 둔다. (실제 파일 로그는 cli.setup_logging에서 연결)
logging.getLogger(__name__).addHandler(logging.NullHandler())
