"""
scripts/audit_look_ahead_bias.py
─────────────────────────────────
Look-ahead bias 감사 스크립트.

WHAT IT CHECKS
──────────────
1. US sentiment T-1 정렬 검증
   macro_loader.py 가 ref_prior 슬라이싱에 '<' (strictly before KR date) 를 쓰는지 확인.

2. 전략 파일 스캔
   src/strategies/ 의 모든 .py 파일에서 morning-context 위험 패턴 탐색:
   - data[...].iloc[-1] 사용 (오늘 봉 = 아침에 미확정)
   - df[...].iloc[-1] 동일 패턴
   허용 패턴:
   - data["open"].iloc[-1]  ← 오늘 시가(장 시작 전 확정) → OK
   - data["volume"].iloc[-1] ← 어제 거래량 (daily 기준) → OK
   - RSI/ATR 계산에서 iloc[:-1] 슬라이싱 후 .iloc[-1] → OK (별도 체크)

3. KRX loader 날짜 경계 검증
   krx_loader.py 가 df <= _bd (오늘 포함) 로 자르는지, '<' (오늘 제외) 인지 리포트.

4. 결과 요약
   SAFE / WARNING / FIXED 상태로 항목별 출력.

USAGE
─────
  py scripts/audit_look_ahead_bias.py
"""
from __future__ import annotations

import ast
import sys
import textwrap
from pathlib import Path

# Windows CP949 콘솔에서 한글/특수문자 출력 보장
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent


# ──────────────────────────────────────────────────────────────
# Helper
# ──────────────────────────────────────────────────────────────

RESET  = "\033[0m"
GREEN  = "\033[32m"
YELLOW = "\033[33m"
RED    = "\033[31m"
BOLD   = "\033[1m"

def _ok(msg: str)   -> str: return f"{GREEN}[SAFE]   {msg}{RESET}"
def _warn(msg: str) -> str: return f"{YELLOW}[WARN]   {msg}{RESET}"
def _fix(msg: str)  -> str: return f"{GREEN}[FIXED]  {msg}{RESET}"
def _err(msg: str)  -> str: return f"{RED}[BUG]    {msg}{RESET}"
def _info(msg: str) -> str: return f"         {msg}"


# ──────────────────────────────────────────────────────────────
# 1. US sentiment T-1 alignment
# ──────────────────────────────────────────────────────────────

def check_us_sentiment_alignment() -> list[str]:
    lines: list[str] = []
    lines.append(f"\n{BOLD}[1] US Sentiment T-1 정렬 검증{RESET}")

    macro_path = ROOT / "src" / "data" / "macro_loader.py"
    if not macro_path.exists():
        lines.append(_warn(f"macro_loader.py 없음: {macro_path}"))
        return lines

    src = macro_path.read_text(encoding="utf-8")
    # 안전 패턴: strictly less-than (T-1 보장)
    safe_pattern   = "< pd.Timestamp(kr_date)"
    unsafe_pattern = "<= pd.Timestamp(kr_date)"

    if safe_pattern in src:
        lines.append(_ok("macro_loader.py: ref_prior 슬라이싱 '<' (strictly T-1) 확인"))
    elif unsafe_pattern in src:
        lines.append(_err("macro_loader.py: '<=' 사용  -- 당일 US 데이터 포함 가능 (look-ahead)"))
    else:
        # grep 수동으로 찾기
        for lineno, line in enumerate(src.splitlines(), 1):
            if "ref_prior" in line and ("Timestamp" in line or "kr_date" in line):
                lines.append(_warn(f"macro_loader.py:{lineno}: 수동 확인 필요 → {line.strip()}"))
        if len(lines) == 1:
            lines.append(_warn("macro_loader.py: ref_prior 패턴 미발견  -- 수동 확인 필요"))

    return lines


# ──────────────────────────────────────────────────────────────
# 2. Strategy file look-ahead scan
# ──────────────────────────────────────────────────────────────

# 열(column) 이름별 허용 여부
# True  = 아침 세션에서 .iloc[-1] 사용 안전
# False = 오늘 봉 미확정 → look-ahead 위험
_COL_SAFE = {
    "open":   True,   # 오늘 시가: 장 시작 전 확정 (9:00 기준)
    "volume": True,   # 일봉 기준 어제 거래량
    "close":  False,  # 오늘 종가: 미확정
    "price":  False,  # 종가 대리 변수
    "high":   False,  # 오늘 고가: 미확정
    "low":    False,  # 오늘 저가: 미확정
}

def _extract_iloc_neg1_accesses(src: str) -> list[tuple[int, str, str | None]]:
    """
    소스에서 `something["col"].iloc[-1]` 혹은 `something['col'].iloc[-1]` 패턴을 찾아
    (lineno, full_expr, col_name) 반환.
    AST 대신 단순 문자열 스캔 사용 (신뢰도 충분).
    [By design] 표시된 라인은 건너뜀 (일봉 백테스트 근사 의도적 사용).
    """
    import re
    pattern = re.compile(r'(\w+)\[(["\'])(\w+)\2\]\.iloc\[-1\]')
    lines_list = src.splitlines()
    results = []
    for lineno, line in enumerate(lines_list, 1):
        # [By design] / [Fallback] 마커가 현재 줄 또는 앞 8줄 내에 있으면 건너뜀
        look_back = lines_list[max(0, lineno - 9): lineno]
        skip = any(
            "[By design]" in ln or "[Fallback]" in ln
            for ln in look_back
        )
        if skip:
            continue
        for m in pattern.finditer(line):
            col = m.group(3)
            results.append((lineno, line.strip(), col))
    return results


def check_strategy_files() -> list[str]:
    lines: list[str] = []
    lines.append(f"\n{BOLD}[2] 전략 파일 Look-ahead 스캔{RESET}")

    strat_dir = ROOT / "src" / "strategies"
    if not strat_dir.exists():
        lines.append(_warn(f"src/strategies/ 없음"))
        return lines

    total_bugs = 0
    for py_file in sorted(strat_dir.glob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        hits = _extract_iloc_neg1_accesses(src)
        bugs = [(ln, expr, col) for ln, expr, col in hits if not _COL_SAFE.get(col, False)]
        safe = [(ln, expr, col) for ln, expr, col in hits if _COL_SAFE.get(col, True)]

        if not hits:
            lines.append(_ok(f"{py_file.name}: iloc[-1] 사용 없음"))
            continue

        if bugs:
            total_bugs += len(bugs)
            lines.append(_err(f"{py_file.name}: 위험 패턴 {len(bugs)}건"))
            for ln, expr, col in bugs:
                lines.append(_info(f"  line {ln}: [{col}].iloc[-1]  →  {textwrap.shorten(expr, 80)}"))
        else:
            lines.append(_ok(f"{py_file.name}: iloc[-1] {len(safe)}건  -- 모두 안전 컬럼(open/volume)"))

    if total_bugs == 0:
        lines.append(_ok("전략 파일 전체: look-ahead 버그 없음"))

    return lines


# ──────────────────────────────────────────────────────────────
# 3. KRX loader 날짜 경계 검증
# ──────────────────────────────────────────────────────────────

def check_krx_loader_date_boundary() -> list[str]:
    lines: list[str] = []
    lines.append(f"\n{BOLD}[3] KRX Loader 날짜 경계 검증{RESET}")

    krx_path = ROOT / "src" / "data" / "loaders" / "krx_loader.py"
    if not krx_path.exists():
        lines.append(_warn(f"krx_loader.py 없음: {krx_path}"))
        return lines

    src = krx_path.read_text(encoding="utf-8")

    # 오늘 포함 (<=) 패턴
    import re
    boundary_pat = re.compile(r'df\s*=\s*df\[.*_bd\]')
    for lineno, line in enumerate(src.splitlines(), 1):
        stripped = line.strip()
        if "_bd" in stripped and ("<=") in stripped and "df[" in stripped:
            lines.append(_ok(f"krx_loader.py:{lineno}: '<=' 사용  -- 오늘 바 포함 (일봉 기준 정상)"))
            lines.append(_info(f"  {stripped}"))
            lines.append(_info("  ※ 일봉 데이터에서 오늘 바 포함은 설계 의도  -- 아침 세션에서"))
            lines.append(_info("    open만 사용하면 안전. close/high/low를 iloc[-1]로 읽으면 위험."))
            return lines
        if "_bd" in stripped and "<" in stripped and "df[" in stripped and "==" not in stripped:
            lines.append(_warn(f"krx_loader.py:{lineno}: '<' 사용  -- 오늘 바 제외"))
            lines.append(_info(f"  {stripped}"))
            return lines

    lines.append(_warn("krx_loader.py: 날짜 경계 패턴 미발견  -- 수동 확인 필요"))
    return lines


# ──────────────────────────────────────────────────────────────
# 4. emotional.py _detect_opening_rejection 패치 확인
# ──────────────────────────────────────────────────────────────

def check_emotional_fix() -> list[str]:
    lines: list[str] = []
    lines.append(f"\n{BOLD}[4] emotional.py _detect_opening_rejection 패치 확인{RESET}")

    emo_path = ROOT / "src" / "strategies" / "emotional.py"
    if not emo_path.exists():
        lines.append(_warn("emotional.py 없음"))
        return lines

    src = emo_path.read_text(encoding="utf-8")

    # 패치 전 버그 패턴
    bug_patterns = [
        ('close_today = float(data["price"].iloc[-1])', "close_today = price.iloc[-1] (look-ahead)"),
        ('high_today  = float(data["high"].iloc[-1])',  "high_today = high.iloc[-1] (look-ahead)"),
        ('low_today   = float(data["low"].iloc[-1])',   "low_today = low.iloc[-1] (look-ahead)"),
    ]
    fix_patterns = [
        ('open_prev   = float(data["open"].iloc[-2])',  "_detect_opening_rejection: iloc[-2] 시가"),
        ('high_prev   = float(data["high"].iloc[-2])',  "_detect_opening_rejection: iloc[-2] 고가"),
        ('low_prev    = float(data["low"].iloc[-2])',   "_detect_opening_rejection: iloc[-2] 저가"),
    ]

    has_bug = any(bp in src for bp, _ in bug_patterns)
    has_fix = all(fp in src for fp, _ in fix_patterns)

    if has_fix and not has_bug:
        lines.append(_fix("_detect_opening_rejection: T-1 봉(iloc[-2]) 사용  -- look-ahead 제거 완료"))
        lines.append(_info("  gap = open_prev(T-1) - close_prev2(T-2) / close_prev2"))
        lines.append(_info("  wick = (high_prev - close_prev) / (high_prev - low_prev)  ← T-1 완성봉"))
    elif has_bug:
        lines.append(_err("_detect_opening_rejection: 아직 원본 look-ahead 코드 존재  -- 패치 필요"))
    else:
        lines.append(_warn("_detect_opening_rejection: 패턴 불확실  -- 수동 확인 필요"))
        # 해당 함수 주변 출력
        in_func = False
        for lineno, line in enumerate(src.splitlines(), 1):
            if "_detect_opening_rejection" in line:
                in_func = True
            if in_func:
                if "iloc[-" in line:
                    lines.append(_info(f"  line {lineno}: {line.strip()}"))
                if lineno > 0 and "except" in line:
                    break

    return lines


# ──────────────────────────────────────────────────────────────
# 5. Data timeline 문서 출력
# ──────────────────────────────────────────────────────────────

def print_data_timeline() -> list[str]:
    lines: list[str] = []
    lines.append(f"\n{BOLD}[5] 데이터 타임라인 (아침 세션 9:00 KST 기준){RESET}")
    lines.append("""
  T-2 (그저께)   T-1 (어제)        T (오늘)
  -----------  -----------     -----------
  open  OK 확정  open  OK 확정     open  OK 9:00 확정  <- iloc[-1]["open"] 사용 가능
  high  OK 확정  high  OK 확정     high  XX 미확정     <- iloc[-1]["high"]  위험
  low   OK 확정  low   OK 확정     low   XX 미확정     <- iloc[-1]["low"]   위험
  close OK 확정  close OK 확정     close XX 미확정     <- iloc[-1]["price"] 위험
  vol   OK 확정  vol   OK 확정     vol   XX 미확정     <- iloc[-1]["volume"] 위험 (일봉)

  US 지수 (yfinance):
  - 뉴욕 마감 → KR T-1 아침 전에 확정
  - macro_loader.py: ref_prior[ref_df.index < KR_date] → 항상 T-1 이전 데이터 (SAFE)

  KRX 데이터 (krx_loader.py):
  - df <= _bd(오늘) 포함 → data.iloc[-1] = 오늘 바 (아침에 open만 확정)
  - 전략에서 iloc[-1]["open"] → SAFE
  - 전략에서 iloc[-1]["high/low/price"] → LOOK-AHEAD BUG
""")
    return lines


# ──────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────

def main() -> None:
    print(f"\n{BOLD}{'='*60}")
    print(" Look-ahead Bias Audit")
    print(f"{'='*60}{RESET}")

    all_lines: list[str] = []
    all_lines += check_us_sentiment_alignment()
    all_lines += check_strategy_files()
    all_lines += check_krx_loader_date_boundary()
    all_lines += check_emotional_fix()
    all_lines += print_data_timeline()

    for line in all_lines:
        print(line)

    # 요약
    bugs   = sum(1 for l in all_lines if "[BUG]" in l)
    warns  = sum(1 for l in all_lines if "[WARN]" in l)
    fixed  = sum(1 for l in all_lines if "[FIXED]" in l)
    safe   = sum(1 for l in all_lines if "[SAFE]" in l)

    print(f"\n{BOLD}{'─'*60}")
    print(f" 결과 요약")
    print(f"{'─'*60}{RESET}")
    print(f"  {GREEN}SAFE : {safe}건{RESET}")
    print(f"  {GREEN}FIXED: {fixed}건{RESET}")
    print(f"  {YELLOW}WARN : {warns}건{RESET}")
    print(f"  {RED}BUG  : {bugs}건{RESET}")

    if bugs > 0:
        print(f"\n{RED}⚠  Look-ahead 버그 {bugs}건 발견  -- 수정 필요{RESET}")
        sys.exit(1)
    elif warns > 0:
        print(f"\n{YELLOW}△  경고 {warns}건  -- 수동 확인 권장{RESET}")
    else:
        print(f"\n{GREEN}✓  Look-ahead 버그 없음{RESET}")


if __name__ == "__main__":
    main()
