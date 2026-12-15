"""CLI 계층: 명령어 해석(argparse) → 서비스 호출 → 결과 출력.

옵션 표기
- 과제 규칙에 맞춰 모든 옵션은 '-이름' 형태로 쓴다. (예: -limit 5, -from 2026-12-01)
- 리눅스 관례의 '--이름'도 같은 옵션으로 함께 받는다. (예: --limit 5)
- 도움말은 모든 명령에서 -help / --help / -h 로 볼 수 있다.
"""

import argparse
import logging
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from budget_app import __version__
from budget_app.decorators import handle_errors, log_execution, logger
from budget_app.errors import ValidationError
from budget_app.formatting import format_summary, format_table, format_transactions, won
from budget_app.interactive import ask, confirm
from budget_app.models import (
    SearchFilter,
    parse_amount,
    parse_category,
    parse_date,
    parse_memo,
    parse_month,
    parse_tags,
    parse_type,
)
from budget_app.services import LedgerService
from budget_app.storage import prepare_data_dir

PROG = "python -m budget_app"
DEFAULT_DATA_DIR = "./data"
DEFAULT_LIST_LIMIT = 10
DEFAULT_TOP = 5
LOG_FILE = "app.log"

Handler = Callable[[LedgerService, argparse.Namespace], int]


# ---------------------------------------------------------------------------
# argparse 설정
# ---------------------------------------------------------------------------
class UsageError(ValidationError):
    """명령어 형식이 틀렸을 때 (argparse 오류를 우리 형식으로 바꾼 것)."""


class KoreanArgumentParser(argparse.ArgumentParser):
    """-help 옵션을 추가하고, 사용법 오류를 '원인 + 힌트' 예외로 바꾸는 파서."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("add_help", False)
        kwargs.setdefault("allow_abbrev", False)  # -lim 처럼 줄여 쓴 옵션을 추측하지 않는다
        kwargs.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        super().__init__(*args, **kwargs)
        self.add_argument("-h", "-help", "--help", action="help", help="이 도움말을 보여 주고 종료합니다.")

    def error(self, message: str) -> None:  # type: ignore[override]
        raise UsageError(f"명령어 사용법이 잘못되었습니다: {message}", hint=f"'{self.prog} -help'로 사용법을 확인하세요.")


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number <= 0:
        raise ValidationError(f"1 이상의 정수가 필요합니다: '{value}'", hint="예: -limit 5")
    return number


def add_option(parser: argparse.ArgumentParser, name: str, *aliases: str, **kwargs: Any) -> None:
    """'-name'과 '--name'을 같은 옵션으로 등록한다."""
    parser.add_argument(f"-{name}", f"--{name}", *aliases, **kwargs)


def add_filter_options(parser: argparse.ArgumentParser) -> None:
    add_option(parser, "from", dest="date_from", type=parse_date, metavar="YYYY-MM-DD", help="이 날짜부터(포함)")
    add_option(parser, "to", dest="date_to", type=parse_date, metavar="YYYY-MM-DD", help="이 날짜까지(포함)")


def build_parser() -> KoreanArgumentParser:
    # 모든 하위 명령이 공유하는 옵션 (명령 앞·뒤 어디에 써도 된다)
    # (일반 ArgumentParser를 쓰는 이유: 하위 명령이 이미 -help를 갖고 있어 공통 파서에도 있으면 충돌한다)
    common = argparse.ArgumentParser(add_help=False)
    add_option(common, "data-dir", default=argparse.SUPPRESS, metavar="PATH", help=f"데이터 폴더 (기본값: {DEFAULT_DATA_DIR})")

    parser = KoreanArgumentParser(
        prog=PROG,
        description="콘솔 용돈 기입장: 수입·지출을 기록하고 검색·요약·예산 관리를 합니다.",
        epilog="각 명령의 자세한 사용법: python -m budget_app <명령> -help",
    )
    parser.add_argument("-version", "--version", action="version", version=f"budget_app {__version__}", help="버전을 보여 주고 종료합니다.")
    add_option(parser, "data-dir", default=DEFAULT_DATA_DIR, metavar="PATH", help=f"데이터 폴더 (기본값: {DEFAULT_DATA_DIR})")
    commands = parser.add_subparsers(dest="command", title="명령", metavar="<명령>")

    def command(name: str, handler: Handler, help_text: str, epilog: str = "") -> KoreanArgumentParser:
        sub = commands.add_parser(name, parents=[common], help=help_text, description=help_text, epilog=epilog)
        sub.set_defaults(handler=handler)
        return sub

    command("add", cmd_add, "거래 추가 (대화형 입력)", "예) python -m budget_app add")

    sub = command("list", cmd_list, "최근 거래 목록 (최신순)", "예) python -m budget_app list -limit 5")
    add_option(sub, "limit", type=positive_int, default=DEFAULT_LIST_LIMIT, help=f"보여 줄 개수 (기본값: {DEFAULT_LIST_LIMIT})")

    sub = command(
        "search",
        cmd_search,
        "조건으로 거래 검색 (최신순)",
        "예) python -m budget_app search -from 2026-12-01 -to 2026-12-31 -type expense -q 점심",
    )
    add_filter_options(sub)
    add_option(sub, "category", type=parse_category, help="카테고리")
    add_option(sub, "type", type=parse_type, metavar="income|expense", help="구분")
    sub.add_argument("-q", "--q", "--query", dest="keyword", metavar="KEYWORD", help="메모에 포함된 단어 (대소문자 무시)")
    add_option(sub, "tag", help="태그")
    add_option(sub, "limit", type=positive_int, help="최대 개수 (기본값: 전부)")

    sub = command("summary", cmd_summary, "월별 요약 + 예산 사용률", "예) python -m budget_app summary -month 2026-12 -top 3")
    add_option(sub, "month", type=parse_month, metavar="YYYY-MM", help="요약할 달 (기본값: 이번 달)")
    add_option(sub, "top", type=positive_int, default=DEFAULT_TOP, help=f"지출 TOP N (기본값: {DEFAULT_TOP})")

    budget = command("budget", cmd_budget_help, "월 예산 설정/조회")
    budget_cmds = budget.add_subparsers(dest="budget_command", title="budget 명령", metavar="<set|show>")
    sub = budget_cmds.add_parser(
        "set", parents=[common], help="월 예산 저장", epilog="예) python -m budget_app budget set -month 2026-12 -amount 300000"
    )
    sub.set_defaults(handler=cmd_budget_set)
    add_option(sub, "month", type=parse_month, required=True, metavar="YYYY-MM", help="예산을 정할 달")
    add_option(sub, "amount", type=parse_amount, required=True, help="예산 금액 (양의 정수)")
    sub = budget_cmds.add_parser("show", parents=[common], help="예산 조회 (-month 생략 시 전체)")
    sub.set_defaults(handler=cmd_budget_show)
    add_option(sub, "month", type=parse_month, metavar="YYYY-MM", help="조회할 달")

    category = command("category", cmd_category_help, "카테고리 관리 (add / list / remove)")
    category_cmds = category.add_subparsers(dest="category_command", title="category 명령", metavar="<add|list|remove>")
    sub = category_cmds.add_parser("add", parents=[common], help="카테고리 추가", epilog="예) python -m budget_app category add cafe")
    sub.set_defaults(handler=cmd_category_add)
    sub.add_argument("name", help="추가할 카테고리 이름")
    sub = category_cmds.add_parser("list", parents=[common], help="카테고리 목록 (사용 건수 포함)")
    sub.set_defaults(handler=cmd_category_list)
    sub = category_cmds.add_parser(
        "remove",
        parents=[common],
        help="카테고리 삭제",
        description="카테고리 삭제. 사용 중인 카테고리는 -replace-with로 대체 카테고리를 지정해야 삭제됩니다.",
        epilog="예) python -m budget_app category remove cafe -replace-with food",
    )
    sub.set_defaults(handler=cmd_category_remove)
    sub.add_argument("name", help="삭제할 카테고리 이름")
    add_option(sub, "replace-with", metavar="CATEGORY", help="사용 중인 거래를 옮길 대체 카테고리")

    sub = command(
        "update",
        cmd_update,
        "거래 수정 (옵션 방식: 바꿀 항목만 지정)",
        "예) python -m budget_app update -id a1b2c3d4 -amount 15000 -memo \"저녁 회식\"\n"
        "    -memo \"\" 또는 -tags \"\"처럼 빈 값을 주면 메모·태그를 지웁니다.",
    )
    add_option(sub, "id", dest="tx_id", required=True, help="수정할 거래 id")
    add_option(sub, "date", type=parse_date, metavar="YYYY-MM-DD", help="새 날짜")
    add_option(sub, "type", type=parse_type, metavar="income|expense", help="새 구분")
    add_option(sub, "category", help="새 카테고리 (등록된 것만)")
    add_option(sub, "amount", type=parse_amount, help="새 금액")
    add_option(sub, "memo", help="새 메모")
    add_option(sub, "tags", help="새 태그 (쉼표 구분)")

    sub = command("delete", cmd_delete, "거래 삭제", "예) python -m budget_app delete -id a1b2c3d4")
    add_option(sub, "id", dest="tx_id", required=True, help="삭제할 거래 id")

    sub = command("import", cmd_import, "CSV에서 거래 일괄 등록", "예) python -m budget_app import -from samples/sample_transactions.csv")
    add_option(sub, "from", dest="source", type=Path, required=True, metavar="CSV", help="가져올 CSV 파일")

    sub = command(
        "export",
        cmd_export,
        "조건에 맞는 거래를 CSV로 저장 (-month 또는 -from/-to 중 하나 이상 필수)",
        "예) python -m budget_app export -out exports/2026-12.csv -month 2026-12",
    )
    add_option(sub, "out", type=Path, required=True, metavar="CSV", help="저장할 CSV 파일")
    add_option(sub, "month", type=parse_month, metavar="YYYY-MM", help="내보낼 달")
    add_filter_options(sub)

    sub = command("backup", cmd_backup, "저장 파일 3개를 타임스탬프가 붙은 zip으로 백업", "예) python -m budget_app backup")
    add_option(sub, "out-dir", type=Path, metavar="PATH", help="백업 폴더 (기본값: <데이터 폴더>/backups)")

    return parser


# ---------------------------------------------------------------------------
# 명령 처리 함수: 서비스 호출 + 출력만 한다. 공통 처리(로그/시간)는 데코레이터 담당.
# ---------------------------------------------------------------------------
def _ask_category(service: LedgerService) -> str:
    categories = service.list_categories()
    print(f"  (사용 가능한 카테고리: {', '.join(categories)})")
    while True:
        name = ask("카테고리", parse_category)
        if name in categories:
            return name
        print(f"  -> '{name}'은(는) 등록되지 않은 카테고리입니다.")
        if confirm(f"     '{name}'을(를) 새 카테고리로 등록할까요?"):
            service.add_category(name)
            print(f"  -> 카테고리 '{name}'을(를) 등록했습니다.")
            return name


@log_execution
def cmd_add(service: LedgerService, args: argparse.Namespace) -> int:
    print("새 거래를 입력합니다. (취소: Ctrl+C)")
    tx_date = ask("날짜 (YYYY-MM-DD, Enter=오늘)", parse_date, default=date.today().isoformat())
    tx_type = ask("구분 (income/expense, 수입/지출)", parse_type)
    category = _ask_category(service)
    amount = ask("금액 (양의 정수)", parse_amount)
    memo = ask("메모 (선택)", parse_memo, default="")
    tags = ask("태그 (선택, 쉼표로 구분)", parse_tags, default="")

    tx = service.add_transaction(date=tx_date, type=tx_type, category=category, amount=amount, memo=memo, tags=tags)
    print(f"\n[완료] 거래를 저장했습니다. id: {tx.id}")
    print(format_transactions([tx]))
    return 0


@log_execution
def cmd_list(service: LedgerService, args: argparse.Namespace) -> int:
    transactions = service.recent(args.limit)
    if not transactions:
        print("아직 기록된 거래가 없습니다. 'add' 명령으로 첫 거래를 추가해 보세요.")
        return 0
    print(f"최근 거래 {len(transactions)}건 (최신순, 최대 {args.limit}건)")
    print(format_transactions(transactions))
    return 0


@log_execution
def cmd_search(service: LedgerService, args: argparse.Namespace) -> int:
    condition = SearchFilter(
        date_from=args.date_from,
        date_to=args.date_to,
        category=args.category,
        type=args.type,
        keyword=args.keyword,
        tag=args.tag,
    )
    transactions = service.search(condition, args.limit)
    if not transactions:
        print("조건에 맞는 거래가 없습니다.")
        return 0
    print(f"검색 결과 {len(transactions)}건 (최신순)")
    print(format_transactions(transactions))
    return 0


@log_execution
def cmd_summary(service: LedgerService, args: argparse.Namespace) -> int:
    month = args.month or date.today().strftime("%Y-%m")
    print(format_summary(service.monthly_summary(month, args.top), args.top))
    return 0


def cmd_budget_help(service: LedgerService, args: argparse.Namespace) -> int:
    raise UsageError("budget 뒤에 set 또는 show를 입력하세요.", hint=f"'{PROG} budget -help'로 사용법을 확인하세요.")


@log_execution
def cmd_budget_set(service: LedgerService, args: argparse.Namespace) -> int:
    service.set_budget(args.month, args.amount)
    print(f"[완료] {args.month} 예산을 {won(args.amount)}으로 저장했습니다.")
    print(f"       'summary -month {args.month}'에서 사용률을 확인할 수 있습니다.")
    return 0


@log_execution
def cmd_budget_show(service: LedgerService, args: argparse.Namespace) -> int:
    if args.month:
        amount = service.get_budget(args.month)
        print(f"{args.month} 예산: {won(amount)}" if amount is not None else f"{args.month} 예산이 설정되지 않았습니다.")
        return 0
    budgets = service.list_budgets()
    if not budgets:
        print("설정된 예산이 없습니다. 예) budget set -month 2026-12 -amount 300000")
        return 0
    print(format_table(("월", "예산"), [(m, won(a)) for m, a in budgets.items()], ("left", "right")))
    return 0


def cmd_category_help(service: LedgerService, args: argparse.Namespace) -> int:
    raise UsageError("category 뒤에 add, list, remove 중 하나를 입력하세요.", hint=f"'{PROG} category -help'로 사용법을 확인하세요.")


@log_execution
def cmd_category_add(service: LedgerService, args: argparse.Namespace) -> int:
    name = service.add_category(args.name)
    print(f"[완료] 카테고리 '{name}'을(를) 추가했습니다.")
    return 0


@log_execution
def cmd_category_list(service: LedgerService, args: argparse.Namespace) -> int:
    categories = service.list_categories()
    usage: dict[str, int] = {}
    for tx in service.transactions:  # 거래 파일을 한 번만 훑어 카테고리별 건수를 센다
        usage[tx.category] = usage.get(tx.category, 0) + 1
    rows = [(name, f"{usage.get(name, 0)}건") for name in categories]
    print(f"카테고리 {len(categories)}개")
    print(format_table(("카테고리", "사용 거래"), rows, ("left", "right")))
    return 0


@log_execution
def cmd_category_remove(service: LedgerService, args: argparse.Namespace) -> int:
    moved = service.remove_category(args.name, args.replace_with)
    name = parse_category(args.name)
    if moved:
        print(f"[완료] 거래 {moved}건을 '{parse_category(args.replace_with)}'(으)로 옮기고 카테고리 '{name}'을(를) 삭제했습니다.")
    else:
        print(f"[완료] 카테고리 '{name}'을(를) 삭제했습니다.")
    return 0


@log_execution
def cmd_update(service: LedgerService, args: argparse.Namespace) -> int:
    fields = ("date", "type", "category", "amount", "memo", "tags")
    changes = {name: getattr(args, name) for name in fields if getattr(args, name) is not None}
    before, after = service.update_transaction(args.tx_id, changes)
    print(f"[완료] 거래 {after.id}을(를) 수정했습니다.")
    print("수정 전:")
    print(format_transactions([before]))
    print("수정 후:")
    print(format_transactions([after]))
    return 0


@log_execution
def cmd_delete(service: LedgerService, args: argparse.Namespace) -> int:
    deleted = service.delete_transaction(args.tx_id)
    print(f"[완료] 거래 {deleted.id}을(를) 삭제했습니다.")
    print(format_transactions([deleted]))
    return 0


@log_execution
def cmd_import(service: LedgerService, args: argparse.Namespace) -> int:
    count = service.import_csv(args.source)
    if count == 0:
        print(f"가져올 거래가 없습니다. (헤더만 있거나 빈 파일: {args.source})")
    else:
        print(f"[완료] {count}건을 가져왔습니다. ({args.source})")
    return 0


@log_execution
def cmd_export(service: LedgerService, args: argparse.Namespace) -> int:
    if not (args.month or args.date_from or args.date_to):
        raise UsageError("내보낼 기간 조건이 없습니다.", hint="-month YYYY-MM 또는 -from/-to YYYY-MM-DD 중 하나 이상을 지정하세요.")
    if args.month and (args.date_from or args.date_to):
        raise UsageError("-month와 -from/-to는 함께 쓸 수 없습니다.", hint="둘 중 한 가지 방식만 사용하세요.")
    condition = SearchFilter(date_from=args.date_from, date_to=args.date_to, month=args.month)
    count = service.export_csv(args.out, condition)
    print(f"[완료] {count}건을 내보냈습니다 → {args.out.resolve()}")
    return 0


@log_execution
def cmd_backup(service: LedgerService, args: argparse.Namespace) -> int:
    backup_dir = args.out_dir or Path(args.data_dir) / "backups"
    target = service.backup(backup_dir)
    print(f"[완료] 백업 파일을 만들었습니다 → {target.resolve()}")
    print("       복구하려면 zip 안의 파일 3개를 데이터 폴더에 덮어쓰세요.")
    return 0


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------
def setup_logging(data_dir: Path) -> None:
    close_logging()
    handler = logging.FileHandler(data_dir / LOG_FILE, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def close_logging() -> None:
    for handler in list(logger.handlers):
        if isinstance(handler, logging.FileHandler):
            logger.removeHandler(handler)
            handler.close()


@handle_errors
def run(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0

    data_dir = Path(args.data_dir)
    for notice in prepare_data_dir(data_dir):
        print(f"[안내] {notice}")
    setup_logging(data_dir)
    logger.info("명령: %s", " ".join(argv) if argv is not None else args.command)

    service = LedgerService.from_data_dir(data_dir)
    handler: Handler = args.handler
    return handler(service, args)


def main(argv: Sequence[str] | None = None) -> int:
    """프로그램 진입점. 종료 코드를 돌려준다 (0 = 정상, 그 외 = 오류)."""
    try:
        return run(argv)
    finally:
        close_logging()  # 로그 파일을 닫아야 다른 프로그램이 데이터 폴더를 지우거나 옮길 수 있다
