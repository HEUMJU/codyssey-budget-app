# 나만의 용돈 기입장 (콘솔 가계부)

Python **표준 라이브러리만** 사용해서 만든 콘솔 가계부입니다.
수입·지출 기록, 검색, 월별 요약, 예산 경고, 카테고리 관리, CSV 가져오기·내보내기를 지원합니다.
데이터는 JSONL 파일 3개에 영구 저장됩니다.

| | |
| --- | --- |
| **과제** | 대전 코디세이 AI 도구 학습 2-1 · 나만의 용돈 기입장 프로그램 만들기 |
| **개발 환경** | Python 3.10 이상 (3.12에서 개발·테스트), 외부 라이브러리 없음 |
| **실행** | `python -m budget_app <명령> [옵션]` |
| **저장 형식** | JSONL (`./data/transactions.jsonl`, `categories.jsonl`, `budgets.jsonl`) |
| **고정한 정책** | update = **옵션 방식(안 A)** · 빈 카테고리 = **기본 카테고리 자동 생성(안 A)** · 사용 중 카테고리 삭제 = **막고, 대체 카테고리 지정 시 이동 후 삭제** |
| **보너스** | 백업(`backup`) · 표 정렬 출력(한글 폭 계산) · 원자적 저장(임시 파일 + `os.replace`) |

## 목차

1. [빠른 시작](#1-빠른-시작)
2. [명령어 한눈에 보기](#2-명령어-한눈에-보기)
3. [명령별 사용 예시](#3-명령별-사용-예시)
4. [저장 파일 위치와 형식](#4-저장-파일-위치와-형식)
5. [CSV 가져오기/내보내기 스키마](#5-csv-가져오기내보내기-스키마)
6. [프로젝트 구조 (계층별 책임)](#6-프로젝트-구조-계층별-책임)
7. [핵심 설계 설명](#7-핵심-설계-설명)
8. [오류 처리와 종료 코드](#8-오류-처리와-종료-코드)
9. [테스트](#9-테스트)
10. [요구사항 체크리스트](#10-요구사항-체크리스트)

---

## 1. 빠른 시작

```bash
git clone https://github.com/HEUMJU/codyssey-budget-app.git
cd codyssey-budget-app

python -m budget_app -help                                          # 전체 명령 보기
python -m budget_app import -from samples/sample_transactions.csv   # 샘플 데이터 10건 넣기
python -m budget_app list                                           # 최근 거래 보기
python -m budget_app summary -month 2026-12                         # 12월 요약
```

- 설치할 패키지가 없습니다. Python 3.10 이상만 있으면 됩니다. (Windows에서 `python`이 안 되면 `py`로 바꿔 실행하세요.)
- 처음 실행하면 `./data` 폴더와 저장 파일 3개가 자동으로 만들어지고, 그 사실을 `[안내]` 메시지로 알려 줍니다.
- 다른 폴더를 쓰려면 아무 명령에나 `-data-dir 경로`를 붙입니다. (예: `python -m budget_app list -data-dir ./test-data`)

## 2. 명령어 한눈에 보기

| 명령 | 입력 방식 | 하는 일 |
| --- | --- | --- |
| `add` | **대화형** | 날짜 → 구분 → 카테고리 → 금액 → 메모 → 태그 순서로 입력받아 저장, 생성된 id 출력 |
| `list [-limit N]` | 옵션 | 최신순 목록 (기본 10건) |
| `search [-from] [-to] [-category] [-type] [-q] [-tag] [-limit]` | 옵션 | 조건 검색, 최신순 |
| `summary [-month YYYY-MM] [-top N]` | 옵션 | 총수입·총지출·잔액, 지출 TOP N, 예산 사용률·초과 경고 |
| `budget set -month YYYY-MM -amount 금액` / `budget show [-month]` | 옵션 | 월 예산 저장 / 조회 |
| `category add 이름` / `list` / `remove 이름 [-replace-with 대체]` | 옵션 | 카테고리 관리 |
| `update -id ID [-date] [-type] [-category] [-amount] [-memo] [-tags]` | **옵션 (안 A로 고정)** | 지정한 항목만 수정 |
| `delete -id ID` | 옵션 | 거래 삭제 |
| `import -from CSV` | 옵션 | CSV 일괄 등록 |
| `export -out CSV (-month YYYY-MM \| -from/-to)` | 옵션 | 조건에 맞는 거래를 CSV로 저장 |
| `backup [-out-dir 폴더]` | 옵션 | 저장 파일 3개를 `backup-날짜-시각.zip`으로 백업 |

**옵션 표기 규칙**
- 과제 규칙에 따라 모든 옵션은 **`-이름`** 으로 씁니다. (예: `-limit 5`, `-from 2026-12-01`)
- 리눅스 관례인 `--이름`도 같은 옵션으로 함께 받습니다. (예: `--limit 5`)
- **모든 명령**에서 `-help`(또는 `--help`, `-h`)로 사용법과 예시를 볼 수 있습니다. 예: `python -m budget_app search -help`

## 3. 명령별 사용 예시

> 아래 출력은 `samples/sample_transactions.csv`를 가져온 뒤 실제로 실행한 결과입니다. (id는 실행할 때마다 달라집니다)

### add (대화형)

잘못 입력하면 프로그램이 끝나지 않고 이유를 알려 준 뒤 **같은 항목을 다시 묻습니다.**
없는 카테고리를 입력하면 그 자리에서 새로 등록할지 물어봅니다.

```text
$ python -m budget_app add
새 거래를 입력합니다. (취소: Ctrl+C)
날짜 (YYYY-MM-DD, Enter=오늘) [2026-12-15]: 2026-02-30
  -> 존재하지 않는 날짜입니다: '2026-02-30'
     월은 01~12, 일은 그 달의 마지막 날 이하로 입력하세요.
날짜 (YYYY-MM-DD, Enter=오늘) [2026-12-15]: 2026-12-03
구분 (income/expense, 수입/지출): 지출
  (사용 가능한 카테고리: food, transport, rent, shopping, allowance, salary, etc)
카테고리: cafe
  -> 'cafe'은(는) 등록되지 않은 카테고리입니다.
     'cafe'을(를) 새 카테고리로 등록할까요? (y/N): y
  -> 카테고리 'cafe'을(를) 등록했습니다.
금액 (양의 정수): 4,500
메모 (선택): 아메리카노 두잔
태그 (선택, 쉼표로 구분): 커피, 회사

[완료] 거래를 저장했습니다. id: b59d99b2
ID        날짜        구분  카테고리      금액  메모             태그
--------  ----------  ----  --------  --------  ---------------  ----------
b59d99b2  2026-12-03  지출  cafe      -4,500원  아메리카노 두잔  커피, 회사
```

- 구분은 `income`/`expense` 외에 `i`/`e`, `수입`/`지출`도 받습니다.
- 금액은 `4,500`, `4500원`처럼 써도 되지만 0, 음수, 소수는 거부합니다.

### list / search

```text
$ python -m budget_app list -limit 5
최근 거래 5건 (최신순, 최대 5건)
ID        날짜        구분  카테고리         금액  메모         태그
--------  ----------  ----  ---------  ----------  -----------  ----------
2ca652b3  2026-12-10  수입  salary     +150,000원  주말 알바비  알바
fb2b288b  2026-12-09  지출  etc          -9,900원  구독료       구독
794c4f42  2026-12-07  지출  transport    -1,500원  버스         출근
0fea2b89  2026-12-05  지출  food        -12,000원  친구랑 저녁  저녁, 친구
106f9da9  2026-12-04  지출  shopping    -32,000원  겨울 장갑

$ python -m budget_app search -type expense -tag 출근
검색 결과 2건 (최신순)
ID        날짜        구분  카테고리       금액  메모  태그
--------  ----------  ----  ---------  --------  ----  ----
794c4f42  2026-12-07  지출  transport  -1,500원  버스  출근
239301ca  2026-12-02  지출  transport  -1,500원  버스  출근
```

| search 옵션 | 의미 | 예 |
| --- | --- | --- |
| `-from`, `-to` | 기간 (양 끝 포함) | `-from 2026-12-01 -to 2026-12-31` |
| `-category` | 카테고리 일치 | `-category food` |
| `-type` | 구분 | `-type expense` |
| `-q` | 메모에 포함된 단어 (대소문자 무시) | `-q 점심` |
| `-tag` | 태그 일치 | `-tag 회사` |
| `-limit` | 최대 개수 (기본: 전부) | `-limit 3` |

조건은 모두 **AND**로 묶입니다. 같은 날짜의 거래는 나중에 추가한 것이 먼저 나옵니다.

### budget / summary

```text
$ python -m budget_app budget set -month 2026-12 -amount 60000
[완료] 2026-12 예산을 60,000원으로 저장했습니다.

$ python -m budget_app summary -month 2026-12 -top 3
===== 2026-12 월별 요약 =====
총 수입 : 450,000원
총 지출 :  64,900원
잔액    : 385,100원
거래 수 :       8건

카테고리별 지출 TOP 3
  1. shopping  32,000원  (49.3%)
  2. food      20,000원  (30.8%)
  3. etc        9,900원  (15.3%)

예산    : 60,000원
사용률  : 108.2% [####################]
[경고] 예산을 4,900원 초과했습니다!

$ python -m budget_app summary -month 2026-01
===== 2026-01 월별 요약 =====
데이터 없음: 이 달에 기록된 거래가 없습니다.

예산: 설정되지 않음 (설정: budget set -month 2026-01 -amount <금액>)
```

- 예산 사용률이 80% 이상이면 `[주의]`, 100%를 넘으면 `[경고]`를 출력합니다.
- `-month`를 생략하면 이번 달, `-top`을 생략하면 5개를 보여 줍니다.

### category

```text
$ python -m budget_app category remove food
[오류] 'food' 카테고리를 사용하는 거래가 3건 있어 삭제할 수 없습니다.
[힌트] 거래를 옮길 대체 카테고리를 지정하세요. 예: category remove food -replace-with etc

$ python -m budget_app category remove food -replace-with etc
[완료] 거래 3건을 'etc'(으)로 옮기고 카테고리 'food'을(를) 삭제했습니다.
```

| 상황 | 동작 |
| --- | --- |
| 카테고리 파일이 비어 있음 (첫 실행) | **(안 A)** 기본 카테고리 `food, transport, rent, shopping, allowance, salary, etc` 자동 생성 |
| 카테고리 이름 | 앞뒤 공백 제거 + 소문자로 통일 (`Food`와 `food`가 따로 생기지 않음) |
| 사용 중인 카테고리 삭제 | 삭제를 **막고**, `-replace-with`로 대체 카테고리를 지정하면 거래를 옮긴 뒤 삭제 |
| 마지막 하나 남은 카테고리 삭제 | 막음 (거래를 추가할 수 없는 상태 방지) |

### update (옵션 방식으로 고정) / delete

```text
$ python -m budget_app update -id 794c4f42 -amount 1400 -memo "" -tags 출근,환승
[완료] 거래 794c4f42을(를) 수정했습니다.
수정 전:
ID        날짜        구분  카테고리       금액  메모  태그
--------  ----------  ----  ---------  --------  ----  ----
794c4f42  2026-12-07  지출  transport  -1,500원  버스  출근
수정 후:
ID        날짜        구분  카테고리       금액  메모  태그
--------  ----------  ----  ---------  --------  ----  ----------
794c4f42  2026-12-07  지출  transport  -1,400원        출근, 환승

$ python -m budget_app delete -id nothere1
[오류] id가 'nothere1'인 거래가 없습니다.
[힌트] 'list' 또는 'search'로 id를 확인하세요.
```

- 지정하지 않은 항목은 그대로 둡니다. `-memo ""`, `-tags ""`처럼 빈 값을 주면 메모·태그를 지웁니다.
- 수정할 항목이 하나도 없거나, 없는 id이거나, 새 값이 규칙에 맞지 않으면 파일을 건드리지 않고 오류를 출력합니다.

### import / export / backup

```text
$ python -m budget_app import -from samples/sample_transactions.csv
[완료] 10건을 가져왔습니다. (samples\sample_transactions.csv)

$ python -m budget_app export -out exports/2026-12.csv -month 2026-12
[완료] 8건을 내보냈습니다 → C:\...\exports\2026-12.csv

$ python -m budget_app export -out exports/q4.csv -from 2026-10-01 -to 2026-12-31

$ python -m budget_app backup
[완료] 백업 파일을 만들었습니다 → C:\...\data\backups\backup-20261215-154039.zip
```

잘못된 행이 있는 CSV는 **한 건도 가져오지 않고** 문제가 있는 행을 모두 알려 줍니다.

```text
[오류] CSV에서 잘못된 행 3개를 찾아 아무것도 가져오지 않았습니다.
  2행: 존재하지 않는 날짜입니다: '2026-13-01'
  3행: 허용되지 않은 구분입니다: 'spend'
  4행: 등록되지 않은 카테고리 'nope'
[힌트] 해당 행을 고친 뒤 다시 실행하세요. 카테고리가 없다면 'category add <이름>'으로 먼저 등록하세요.
```

## 4. 저장 파일 위치와 형식

기본 위치는 **`./data`** (실행한 폴더 기준)이고, 모든 명령에서 `-data-dir`로 바꿀 수 있습니다.
형식은 **JSONL**(한 줄에 JSON 객체 1개, UTF-8)입니다.

| 파일 | 한 줄 예시 | 비고 |
| --- | --- | --- |
| `transactions.jsonl` | `{"id": "c49c443c", "type": "expense", "date": "2026-12-02", "amount": 8000, "category": "food", "memo": "김밥천국 점심", "tags": ["점심", "학교"]}` | 거래 내역. 추가는 append, 수정·삭제는 원자적 재작성 |
| `categories.jsonl` | `{"name": "food"}` | 카테고리 목록 |
| `budgets.jsonl` | `{"month": "2026-12", "amount": 60000}` | 월 예산. 같은 달을 다시 설정하면 덮어씀 |
| `app.log` | `2026-12-15 15:43:16,845 INFO 완료: cmd_update (6.8ms)` | 실행 로그 (데코레이터가 기록) |
| `backups/backup-YYYYMMDD-HHMMSS.zip` | | `backup` 명령으로 생성 |

**거래(Transaction) 필드**

| 필드 | 타입 | 규칙 |
| --- | --- | --- |
| `id` | str | 8자리 16진수, 자동 생성 (기존 id와 겹치지 않게 확인) |
| `type` | str | `income` / `expense` |
| `date` | str | `YYYY-MM-DD`, 실제 존재하는 날짜 |
| `amount` | int | 양의 정수 (원) |
| `category` | str | 등록된 카테고리 (소문자) |
| `memo` | str | 선택, 한 줄 |
| `tags` | list[str] | 선택, 빈 값·중복 제거 |

**왜 JSONL인가?** 한 줄이 곧 한 건이라 파일을 줄 단위로 끊어 읽을 수 있고(→ 제너레이터 스트리밍),
새 거래는 파일 끝에 한 줄만 덧붙이면 됩니다. 태그처럼 목록인 값도 CSV와 달리 그대로 저장됩니다.

> `data/` 폴더는 개인 가계부 데이터라 `.gitignore`로 저장소에서 제외했습니다.

## 5. CSV 가져오기/내보내기 스키마

**공통: UTF-8, 첫 줄은 헤더.** 가져오기와 내보내기가 같은 스키마를 씁니다.

| column | required | 설명 |
| --- | --- | --- |
| `date` | Y | `YYYY-MM-DD` |
| `type` | Y | `income` / `expense` |
| `category` | Y | 등록된 카테고리 |
| `amount` | Y | 양수 정수 |
| `memo` | N | 문자열 |
| `tags` | N | 쉼표(,) 구분 문자열 (쉼표가 들어가므로 `"점심,회사"`처럼 큰따옴표로 감쌈) |

```csv
date,type,category,amount,memo,tags
2026-12-01,income,allowance,300000,12월 용돈,
2026-12-02,expense,food,8000,김밥천국 점심,"점심,학교"
```

- **import**: 필수 컬럼이 없으면 거부합니다. 헤더 대소문자·앞뒤 공백은 무시하고, `id` 같은 추가 컬럼은 무시합니다. 엑셀이 붙이는 BOM도 자동으로 처리합니다. 가져온 거래에는 새 id가 붙습니다.
- **export**: `-month` 또는 `-from`/`-to` 중 **하나 이상이 필수**입니다(`-month`와 `-from`/`-to`는 함께 쓸 수 없음). 날짜 오름차순으로 저장하고, 저장할 폴더가 없으면 만듭니다.
- 샘플: [`samples/sample_transactions.csv`](samples/sample_transactions.csv)

## 6. 프로젝트 구조 (계층별 책임)

```text
codyssey-budget-app/
├── budget_app/
│   ├── __main__.py      진입점: python -m budget_app
│   ├── cli.py           [CLI]    명령어 해석(argparse) → 서비스 호출 → 결과 출력
│   ├── interactive.py   [CLI]    대화형 입력 (잘못 입력하면 다시 묻기)
│   ├── formatting.py    [CLI]    표 정렬 출력, 요약 화면 (한글 폭 계산)
│   ├── services.py      [서비스] 가계부 규칙: CRUD, 검색, 요약, 예산, 카테고리 정책, CSV 입출력 흐름
│   ├── storage.py       [저장소] JSONL 읽기(제너레이터)·추가·원자적 재작성, 백업
│   ├── csv_io.py        [저장소] CSV 스키마 읽기/쓰기
│   ├── models.py        [모델]   Transaction 등 dataclass + 입력값 검증 함수
│   ├── decorators.py    [공통]   @handle_errors, @log_execution
│   └── errors.py        [공통]   원인+힌트를 가진 예외와 종료 코드
├── tests/               unittest 26개 (모델/서비스/CLI)
├── samples/             import용 샘플 CSV
└── README.md
```

```mermaid
flowchart LR
    U["사용자 입력<br/>python -m budget_app search -type expense"] --> C["CLI<br/>cli.py · interactive.py"]
    C -->|"SearchFilter"| S["서비스<br/>services.py"]
    S -->|"for tx in repo"| R["저장소<br/>storage.py · csv_io.py"]
    R -->|"한 줄씩 yield"| F[("data/*.jsonl")]
    S -->|"list[Transaction]"| C
    C --> O["formatting.py<br/>표로 출력"]
    M["모델 models.py<br/>Transaction · 검증"] -.-> C & S & R
```

| 계층 | 아는 것 | 모르는 것 | 장점 |
| --- | --- | --- | --- |
| 모델 | 올바른 거래의 조건 | 파일, 화면 | 대화형 입력·CSV·저장 파일 읽기가 **같은 검증 함수**를 씀 |
| 저장소 | 파일 경로, JSONL 형식 | 예산 초과, 카테고리 정책 같은 규칙 | 저장 형식을 CSV로 바꿔도 이 계층만 고치면 됨 |
| 서비스 | 가계부 규칙 | `print`, `input`, argparse | 테스트 코드나 나중의 웹 서비스(6-x 과제)에서 그대로 재사용 |
| CLI | 옵션, 입력 방식, 출력 모양 | 파일 형식 | 화면 문구를 바꿔도 규칙이 깨지지 않음 |

클래스는 `Transaction`, `SearchFilter`, `MonthlySummary`, `TransactionRepository`, `CategoryStore`, `BudgetStore`, `LedgerService` 7개입니다.

## 7. 핵심 설계 설명

### 7-1. 제너레이터 스트리밍 (yield)

```python
# storage.py: 파일을 한 줄씩 읽어 하나씩 내보낸다
def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        for line_no, line in enumerate(file, start=1):
            ...
            yield json.loads(line)

# services.py: 조건에 맞는 것만 흘려보낸다 (제너레이터 표현식)
matched = (tx for tx in self.transactions if condition.matches(tx))
```

- `readlines()`나 `json.load()`는 파일 전체를 메모리에 올립니다. `yield`는 **요청받을 때마다 한 줄씩** 읽고 멈춰 있다가, 다음 값을 달라고 하면 이어서 읽습니다.
- `파일 → Transaction 변환 → 조건 필터`가 파이프처럼 이어져, 어느 단계에서도 전체 목록을 만들지 않습니다.
- **최신순 + limit**은 `heapq.nlargest(N, 스트림)`으로 처리합니다. 스트림을 끝까지 훑지만 메모리에는 **상위 N개만** 남습니다. (파일은 추가한 순서대로 쌓이므로 날짜순이 아닐 수 있어서, 끝까지 봐야 최신 N개를 알 수 있습니다.)
- `summary`는 거래 목록을 모으지 않고 한 번 훑으면서 **합계만 누적**합니다.
- `get(id)`는 `next(...)`를 써서 **찾는 순간 읽기를 멈춥니다.**
- `import`도 CSV를 두 번 스트리밍합니다(1차 전체 검증 → 2차 저장). CSV 전체를 메모리에 올리지 않으면서도 "반만 들어간" 상태를 막습니다.

### 7-2. 데코레이터로 공통 관심사 분리

```python
@log_execution                       # 시작/완료/실패 + 실행 시간(ms)을 app.log에 기록
def cmd_delete(service, args) -> int:
    deleted = service.delete_transaction(args.tx_id)   # 명령 함수는 "할 일"만 쓴다
    ...

@handle_errors                       # 모든 예외 → "[오류] 원인 / [힌트] 해결 방법" + 종료 코드
def run(argv) -> int: ...
```

- 명령 처리 함수가 14개인데, 함수마다 `try/except`와 시간 측정 코드를 넣으면 같은 코드가 14번 반복되고 하나만 빠뜨려도 스택트레이스가 노출됩니다.
- 데코레이터로 빼면 **명령 함수에는 업무 로직만** 남고, 오류 표시 방식을 바꿀 때 `decorators.py` 한 곳만 고치면 됩니다.
- `functools.wraps`로 원래 함수 이름을 보존해서 로그에 `cmd_delete`처럼 실제 함수 이름이 찍힙니다.

### 7-3. 타입 힌트로 계약 명확히 하기

```python
def parse_amount(value: str | int) -> int: ...                        # 문자열/정수를 받아 "검증된 양의 정수"를 돌려줌
def search(self, condition: SearchFilter, limit: int | None = None) -> list[Transaction]: ...
def update_transaction(self, tx_id: str, changes: dict[str, Any]) -> tuple[Transaction, Transaction]: ...
def handle_errors(func: Callable[P, int]) -> Callable[P, int]: ...    # ParamSpec: 감싼 뒤에도 매개변수 정보 유지
```

- `-> tuple[Transaction, Transaction]`만 봐도 update가 **(수정 전, 수정 후)** 를 돌려준다는 걸 알 수 있어, CLI가 두 표를 출력하는 코드를 바로 쓸 수 있었습니다.
- `int | None`인 `budget`, `usage_rate`는 "없을 수 있다"는 뜻이라, `format_summary`에서 `None`을 먼저 확인하도록 강제됩니다. (확인을 빠뜨리면 VS Code(Pylance)가 경고)
- `Iterator[Transaction]` 반환 타입은 "리스트가 아니라 한 번만 흘러가는 스트림"이라는 약속을 드러냅니다.

### 7-4. 저장 원자성 (보너스)

```python
fd, tmp_name = tempfile.mkstemp(dir=path.parent, ...)   # 같은 폴더에 임시 파일
... 전부 쓰고 flush + fsync ...
os.replace(tmp_path, path)                              # 한 번에 교체
# 실패하면 임시 파일만 지우고 원본은 그대로
```

- 원본을 직접 열어서 고치다가 중간에 오류나 전원 차단이 생기면 파일이 반쯤 지워진 상태로 남습니다.
- 임시 파일에 완성본을 만든 뒤 `os.replace`로 교체하면, 원본은 항상 **수정 전 또는 수정 후** 둘 중 하나입니다.
- update/delete/카테고리 이동/카테고리·예산 저장이 모두 이 방식을 씁니다. (테스트 `test_failed_update_keeps_file_unchanged`로 확인)
- 카테고리를 대체 카테고리로 옮길 때는 **거래를 먼저 옮기고 카테고리를 나중에 삭제**합니다. 중간에 실패해도 "아무도 안 쓰는 카테고리가 남는" 안전한 쪽으로 끝납니다.

## 8. 오류 처리와 종료 코드

오류는 스택트레이스 대신 **원인 + 해결 힌트** 두 줄로 출력합니다(stderr). 예상하지 못한 오류의 상세 기록은 `app.log`에만 남깁니다.

| 종료 코드 | 의미 | 예 |
| --- | --- | --- |
| `0` | 정상 종료 | |
| `1` | 그 밖의 오류 | 예상하지 못한 예외 |
| `2` | 입력값·사용법 오류 | 날짜 형식, 음수 금액, 없는 옵션, export 조건 누락 |
| `3` | 데이터 없음 | 없는 id, 없는 카테고리, 없는 CSV 파일 |
| `4` | 저장 파일 손상 | JSONL 줄이 깨짐 (몇 번째 줄인지 알려 줌) |
| `5` | 파일 접근 실패 | 권한 없음, 다른 프로그램이 파일을 잠금 |
| `130` | 사용자가 취소 | `add` 입력 중 Ctrl+C |

```bash
python -m budget_app delete -id nothere1; echo $?     # bash → 3
python -m budget_app delete -id nothere1; echo $LASTEXITCODE   # PowerShell → 3
```

## 9. 테스트

```bash
python -m unittest discover -s tests -t . -v
```

표준 라이브러리 `unittest`로 26개 테스트를 작성했습니다. 매번 임시 폴더를 써서 실제 `data/`는 건드리지 않습니다.

| 파일 | 확인하는 것 |
| --- | --- |
| `test_models.py` | 날짜·월·금액·구분·태그 검증, dataclass 왕복 변환, 검색 조건, 예산 사용률 계산 |
| `test_services.py` | 최신순·limit·같은 날짜 순서, 수정·삭제, 실패한 수정이 파일을 바꾸지 않는지, 카테고리 대체 삭제, 월별 요약, CSV 왕복·전부 아니면 전무, 손상 파일 감지 |
| `test_cli.py` | 대화형 add 재입력, 오류 시 힌트·종료 코드·스택트레이스 없음, `--옵션` 호환, Ctrl+C 종료 코드 130 |

## 10. 요구사항 체크리스트

| 구분 | 항목 | 확인 |
| --- | --- | --- |
| 기능 | add(대화형) · list · search · summary · budget · category · update · delete · import · export | ✅ |
| 실행 | `python -m budget_app <command>` · 모든 명령 `-help` · 옵션 `-` 표기 | ✅ |
| 모델 | 필수 필드 7개 · dataclass · 클래스 2개 이상 (7개) | ✅ |
| 검증 | 날짜 형식, 0/음수 금액, 허용되지 않은 type, 없는 category → 재입력 또는 오류 메시지 | ✅ |
| 저장 | JSONL · 파일 3개 분리 · 기본 `./data` · `-data-dir`로 변경 | ✅ |
| 초기 실행 | 폴더·파일 자동 생성 + 안내 메시지 · 빈 카테고리 → 기본 카테고리 생성(안 A) | ✅ |
| list/search | 최신순 · `-limit` 기본값 10 · 제너레이터 스트리밍 | ✅ |
| update/delete | update 옵션 방식(안 A)으로 고정 · 없는 id 처리 · 원자적 교체 | ✅ |
| summary | 총수입/총지출/잔액 · TOP N(`-top`) · 데이터 없음 표시 · 예산 사용률/초과 경고 | ✅ |
| category | add/list/remove · 사용 중이면 삭제를 막고 대체 카테고리 요구 | ✅ |
| CSV | 고정 스키마 · UTF-8 · 헤더 · export 기간 조건 필수 · 처리 건수 출력 | ✅ |
| 구조 | 데코레이터 2개 적용 · 타입 힌트 · 모듈 10개 (CLI/서비스/저장소/모델) | ✅ |
| 오류 | 스택트레이스 없음 · 원인 + 힌트 · 정상 0 / 오류 0이 아닌 값 | ✅ |
| 제약 | 표준 라이브러리만 사용 | ✅ |
| 보너스 | 백업 · 테이블 정렬(한글 폭) · 저장 원자성 | ✅ |
| 보너스 | 반복 내역(월급·월세 자동 생성) | ❌ 미구현 |
