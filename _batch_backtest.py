"""
날짜 범위 배치 백테스트 실행기.
각 날짜를 순차 실행하고 결과를 날짜 폴더에 저장.

사용: py _batch_backtest.py 2026-03-01 2026-03-08
     py _batch_backtest.py 2026-01-01 2026-03-31 --skip-weekends
     py _batch_backtest.py 2024-01-04 2024-12-31 --skip-weekends --resume --run-date 20260422
     py _batch_backtest.py 2025-01-20 2025-02-28 --skip-weekends --db-path temp/clean.db

옵션:
  --skip-weekends     주말 날짜 건너뜀
  --resume            DB에 trade_pairs 기록이 있는 날짜 건너뜀 + DB 초기화 생략.
                      전략 수정 후 클린 재실행 시에는 --resume 없이 실행 (DB 자동 초기화).
  --run-date YYYYMMDD 출력 디렉토리를 오늘 날짜 대신 지정값으로 고정.
                      멀티데이 배치 중단 후 이어받기 시 첫 실행 날짜 지정.
                      예: 4/22 시작 → 4/23 이어받기: --resume --run-date 20260422
  --db-path PATH      격리된 DB 경로 지정 (PORTFOLIO_DB_PATH 환경변수로 전달)
  --llm               배치 완료 후 LLM 대본 생성 활성화 (기본 OFF)
                      라이브 모드: LIVE_MODE=1 환경변수로도 활성화 가능
  ACTIVE_AIS=X        활성화할 AI 지정 (예: ACTIVE_AIS=SwingAI). 미설정 시 전체 활성화.

산출물 경로:
  log/{RUN_DATE}/backtest/backtest_logs/bt_{DATE}.txt  — 날짜별 실행 로그
  log/{RUN_DATE}/backtest/batch_summary/               — 종합 결과 JSON
  log/{RUN_DATE}/backtest/progress.json                — 실시간 진행상황
"""
import subprocess
import sys
import datetime
import json
import re
from pathlib import Path
from dotenv import load_dotenv

# .env 파일에서 LLM API 키 등을 글로벌로 로드
load_dotenv(override=True)

if len(sys.argv) < 3:
    print("사용: py _batch_backtest.py YYYY-MM-DD YYYY-MM-DD [--skip-weekends] [--resume] [--db-path PATH]")
    sys.exit(1)

start_date    = datetime.date.fromisoformat(sys.argv[1])
end_date      = datetime.date.fromisoformat(sys.argv[2])
skip_weekends = "--skip-weekends" in sys.argv
resume_mode   = "--resume" in sys.argv
# LLM 대본 생성: 백테스트 기본 OFF. --llm 플래그 또는 LIVE_MODE=1 환경변수로 활성화.
import os as _os_llm
_llm_enabled  = "--llm" in sys.argv or _os_llm.environ.get("LIVE_MODE", "0") == "1"

# --run-date: 출력 디렉토리를 오늘 날짜 대신 지정값으로 고정 (멀티데이 배치 이어받기)
_run_date_idx = next((i for i, a in enumerate(sys.argv) if a == "--run-date"), None)
_forced_run_date = sys.argv[_run_date_idx + 1] if _run_date_idx and _run_date_idx + 1 < len(sys.argv) else None

# --db-path: 격리된 DB 경로 지정 (오염 방지용). 미지정 시 기본 portfolio_persist.db 사용.
import os as _os
_db_path_idx = next((i for i, a in enumerate(sys.argv) if a == "--db-path"), None)
if _db_path_idx and _db_path_idx + 1 < len(sys.argv):
    _os.environ["PORTFOLIO_DB_PATH"] = sys.argv[_db_path_idx + 1]
    print(f"[BatchBacktest] DB 경로: {sys.argv[_db_path_idx + 1]}", flush=True)
del _os

# ── 출력 디렉토리: log/{오늘 날짜}/backtest/ ───────────────────────────────────
# --run-date 지정 시 해당 날짜 폴더 사용 (멀티데이 배치 이어받기용)
_run_date_str = _forced_run_date if _forced_run_date else datetime.date.today().strftime("%Y%m%d")
out_dir       = Path("log") / _run_date_str / "backtest"
out_dir.mkdir(parents=True, exist_ok=True)

# 로그 폴더 체계화
logs_dir    = out_dir / "backtest_logs"
reports_dir = out_dir / "daily_reports"
summary_dir = out_dir / "batch_summary"
logs_dir.mkdir(parents=True, exist_ok=True)
reports_dir.mkdir(parents=True, exist_ok=True)
summary_dir.mkdir(parents=True, exist_ok=True)

# ── 배치 시작 전 DB 1회 초기화 ────────────────────────────────────────────────
# 포트폴리오 상태가 배치 기간 전체에 걸쳐 누적되도록 깨끗한 상태로 시작.
# 각 날짜 subprocess는 DB에서 전날 EOD 상태를 읽어 연속성을 유지한다.
# --resume 모드: 이미 완료된 날짜 건너뜀 + DB 초기화 생략
import sys as _sys
_sys.path.insert(0, str(Path(__file__).parent))
if resume_mode:
    print(f"[BatchBacktest] --resume mode: DB 초기화 생략, DB 기반으로 완료된 날짜 건너뜀", flush=True)
else:
    from src.data.database_manager import db_manager as _db
    _db.reset_all(preserve_trade_pairs=True)
    print(f"[BatchBacktest] DB 초기화 완료 — {start_date} ~ {end_date} 누적 백테스트 시작 (trade_pairs ML 데이터 보존)", flush=True)
    del _db
del _sys
# ─────────────────────────────────────────────────────────────────────────────

results = []
_progress_file = out_dir / "progress.json"

def _write_progress(date_str, stage, done_count, total_count, status="running"):
    """현재 처리 중인 날짜와 단계를 실시간으로 기록 — 외부에서 파악 가능."""
    _progress_file.write_text(json.dumps({
        "current_date": date_str,
        "stage": stage,
        "status": status,
        "done": done_count,
        "total_count": total_count,
        "start_date": sys.argv[1],
        "end_date": sys.argv[2],
        "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

# 전체 거래일 수 사전 계산 (진행률 표시용)
_total_days = sum(
    1 for _i in range((end_date - start_date).days + 1)
    if not (skip_weekends and (start_date + datetime.timedelta(days=_i)).weekday() >= 5)
)

d = start_date
done_count = 0
while d <= end_date:
    date_str = d.isoformat()

    # 주말 스킵 옵션
    if skip_weekends and d.weekday() >= 5:
        print(f"  [{date_str}] {d.strftime('%A')} — 주말 스킵", flush=True)
        d += datetime.timedelta(days=1)
        continue

    # 날짜별 로그 파일 경로 (정리된 폴더로)
    log_file = logs_dir / f"bt_{date_str}.txt"

    # --resume 모드: DB에 해당 날짜 trade_pairs 기록이 있으면 건너뜀
    # 로그 파일 기반이 아닌 DB 기반으로 확인 — 날짜가 바뀌어도 정확히 동작,
    # 전략 수정 후 클린 재실행 시에는 --resume 없이 실행하면 DB 초기화됨.
    if resume_mode:
        from src.data.database_manager import db_manager as _db_r
        _already_done = _db_r.has_trades_today(date_str)
        del _db_r
        if _already_done:
            done_count += 1
            print(f"  [{date_str}] --resume: DB 기록 존재 — 건너뜀 ({done_count}/{_total_days})", flush=True)
            d += datetime.timedelta(days=1)
            continue

    print(f"\n{'='*60}", flush=True)
    print(f"  백테스트 실행: {date_str} ({d.strftime('%A')})  [{done_count+1}/{_total_days}]", flush=True)
    print(f"{'='*60}", flush=True)
    _write_progress(date_str, "subprocess 시작", done_count, _total_days)

    try:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "_run_date.py", date_str],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=Path(__file__).parent,
            timeout=None,  # 무제한 — 날짜별 처리 시간 제한 없음
        )
        out = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired as _te:  # timeout=None이므로 발생 안 함 (안전망 유지)
        print(f"  [TIMEOUT] {date_str} — 타임아웃. 스킵 후 계속 진행.", flush=True)
        log_file.write_text(f"[TIMEOUT] {date_str} subprocess timed out.\n", encoding="utf-8")
        _write_progress(date_str, "TIMEOUT", done_count, _total_days, status="timeout")
        results.append({
            "date": date_str, "weekday": d.strftime("%A"),
            "booted": False, "completed": False, "return_code": -1,
            "orders": 0, "fills": 0, "positions": 0, "skipped_orders": 0,
            "final_cash_krw": None, "loader_summary": "TIMEOUT",
            "bad_ticker_hits": 0, "yf_fail_count": 0, "drama_count": 0,
            "errors": ["TimeoutExpired"], "order_details": [],
            "fill_details": [], "position_details": [], "log_file": str(log_file),
        })
        done_count += 1
        d += datetime.timedelta(days=1)
        continue
    except Exception as _exc:
        print(f"  [ERROR] {date_str} — 예외 발생: {_exc}", flush=True)
        log_file.write_text(f"[ERROR] {_exc}\n", encoding="utf-8")
        _write_progress(date_str, f"ERROR: {_exc}", done_count, _total_days, status="error")
        results.append({
            "date": date_str, "weekday": d.strftime("%A"),
            "booted": False, "completed": False, "return_code": -2,
            "orders": 0, "fills": 0, "positions": 0, "skipped_orders": 0,
            "final_cash_krw": None, "loader_summary": "ERROR",
            "bad_ticker_hits": 0, "yf_fail_count": 0, "drama_count": 0,
            "errors": [str(_exc)], "order_details": [],
            "fill_details": [], "position_details": [], "log_file": str(log_file),
        })
        done_count += 1
        d += datetime.timedelta(days=1)
        continue

    # 날짜별 로그 저장 — 추적에 필요한 핵심 라인만 저장
    _KEEP = re.compile(
        r"SYSTEM BOOTING|ORDER CREATED|EXECUTION FILLED|POSITION OPENED"
        r"|SKIPPED|Remaining Cash|DramaNarrator"
        r"|\[DataLoader\]|\[EOD\]|\[IntraDayMgmt\]|\[SwingDx\]"
        r"|bad-ticker|fetch 실패|실패 \d+건"
        r"|run_trading_day|완료|AFTERNOON session"
        r"|ERROR|Traceback|Exception"
    )
    filtered_lines = [l for l in out.splitlines() if _KEEP.search(l)]
    log_file.write_text("\n".join(filtered_lines), encoding="utf-8")

    # 핵심 지표 파싱
    def _find(pattern, text, default="N/A"):
        m = re.search(pattern, text)
        return m.group(1).strip() if m else default

    booted    = "SYSTEM BOOTING" in out
    completed = "run_trading_day" in out or "완료" in out or "AFTERNOON" in out
    error_lines = [l for l in out.splitlines() if "ERROR" in l or "Traceback" in l or "Exception" in l]

    fills      = re.findall(r"EXECUTION FILLED.*", out)
    positions  = re.findall(r"POSITION OPENED.*", out)
    orders     = re.findall(r"ORDER CREATED.*", out)
    skipped    = re.findall(r"SKIPPED.*", out)

    cash_lines = re.findall(r"Remaining Cash:\s*([\d,]+)\s*KRW", out)
    final_cash = cash_lines[-1].replace(",", "") if cash_lines else None

    loader_line    = _find(r"\[DataLoader\]\s*(.+종목 로드.+)", out)
    bad_ticker_hits = len(re.findall(r"bad-ticker 스킵|bad-ticker cache", out))
    yf_fails       = len(re.findall(r"fetch 실패|실패 \d+건", out))
    drama_events   = re.findall(r"DramaNarrator:.*", out)

    rec = {
        "date":             date_str,
        "weekday":          d.strftime("%A"),
        "booted":           booted,
        "completed":        completed,
        "return_code":      proc.returncode,
        "orders":           len(orders),
        "fills":            len(fills),
        "positions":        len(positions),
        "skipped_orders":   len(skipped),
        "final_cash_krw":   int(final_cash) if final_cash else None,
        "loader_summary":   loader_line,
        "bad_ticker_hits":  bad_ticker_hits,
        "yf_fail_count":    yf_fails,
        "drama_count":      len(drama_events),
        "errors":           error_lines[:5],
        "order_details":    orders[:10],
        "fill_details":     fills[:10],
        "position_details": positions[:10],
        "log_file":         str(log_file),
    }
    results.append(rec)

    done_count += 1
    status = "OK" if completed else ("BOOT_FAIL" if not booted else "INCOMPLETE")
    print(f"  상태: {status} | 주문:{len(orders)} 체결:{len(fills)} 포지션:{len(positions)} [{done_count}/{_total_days}]", flush=True)
    print(f"  로그: {log_file}", flush=True)
    if error_lines:
        print(f"  오류: {error_lines[0][:100]}", flush=True)
    if loader_line:
        print(f"  데이터: {loader_line}", flush=True)
    _write_progress(date_str, f"완료({status})", done_count, _total_days,
                    status="ok" if completed else "incomplete")

    d += datetime.timedelta(days=1)
    
    # ── 하위 리포트 자동 생성물 정리 (정리된 폴더로 이동 - WinError 32 방어)
    import shutil
    import time
    for _ext in ["json", "txt"]:
        _src = out_dir / f"report_{date_str}.{_ext}"
        if _src.exists():
            for _retry in range(5):
                try:
                    shutil.move(str(_src), str(reports_dir / _src.name))
                    break
                except Exception:
                    time.sleep(1)
            else:
                print(f"  [WARNING] {_src.name} 파일 이동 실패 (WinError 32). 스킵합니다.", flush=True)

# ── 종합 결과 JSON 저장 ───────────────────────────────────────────────────────
report_path = summary_dir / "backtest_batch_report.json"
report_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n결과 저장: {report_path}", flush=True)
_write_progress("(완료)", "배치 전체 완료", done_count, _total_days, status="finished")

# ── 최종 요약 출력 ─────────────────────────────────────────────────────────────
print(f"\n{'='*60}")
print(f"  배치 백테스트 결과 요약 ({sys.argv[1]} ~ {sys.argv[2]})")
print(f"  산출물 폴더: log/{_run_date_str}/backtest/")
print(f"{'='*60}")
print(f"  {'날짜':<12} {'요일':<10} {'상태':<12} {'주문':>4} {'체결':>4} {'포지션':>6} {'오류수':>5}")
print(f"  {'-'*58}")
for r in results:
    status  = "완료" if r["completed"] else ("부팅실패" if not r["booted"] else "미완료")
    err_cnt = len(r["errors"])
    print(f"  {r['date']:<12} {r['weekday']:<10} {status:<12} "
          f"{r['orders']:>4} {r['fills']:>4} {r['positions']:>6} {err_cnt:>5}")
print(f"{'='*60}")
print(f"  분석: py backtest_reporter.py --date {_run_date_str}")

# ── 주별/월별 종합 리포트 생성 ──────────────────────────────────────────────────
print(f"\n[종합 리포트] 주별/월별 요약 생성 중...")
try:
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).parent))
    from src.engine.backtest_report_writer import backtest_summary_writer
    created = backtest_summary_writer.write_summaries(summary_dir, daily_dir=reports_dir)
    if created:
        print(f"  생성된 파일 ({len(created)}개):")
        for p in created:
            print(f"    {p}")
    else:
        print("  [SKIP] 집계 가능한 일별 리포트 없음 (report_*.json 필요)")
except Exception as _e:
    print(f"  [ERROR] 종합 리포트 생성 실패: {_e}")

# ── 데이터 오류 집계 (배치 완료 후 1회 보고용) ─────────────────────────────────
_errors_dir = out_dir / "errors"
_missing_bar_errors: dict = {}   # {date: set(tickers)}  — CRITICAL 분봉·일봉 모두 없음
_proxy_warnings: dict = {}       # {date: set(tickers)}  — WARNING 옵션 B 프록시 적용

if _errors_dir.exists():
    import re as _re
    for _elog in sorted(_errors_dir.glob("*_missing_bars.log")):
        try:
            for _line in _elog.read_text(encoding="utf-8", errors="replace").splitlines():
                _m_crit = _re.search(r"\[CRITICAL\] (\d{4}-\d{2}-\d{2}) (\w+) ", _line)
                _m_warn = _re.search(r"\[WARNING\] (\d{4}-\d{2}-\d{2}) (\w+) ", _line)
                if _m_crit:
                    _d, _t = _m_crit.group(1), _m_crit.group(2)
                    _missing_bar_errors.setdefault(_d, set()).add(_t)
                elif _m_warn:
                    _d, _t = _m_warn.group(1), _m_warn.group(2)
                    _proxy_warnings.setdefault(_d, set()).add(_t)
        except Exception:
            pass

_error_summary_lines = []
if _missing_bar_errors:
    _error_summary_lines.append(f"⚠️ CRITICAL 데이터 오류 ({len(_missing_bar_errors)}일):")
    for _ed in sorted(_missing_bar_errors):
        _tlist = sorted(_missing_bar_errors[_ed])
        _error_summary_lines.append(f"  {_ed}: {len(_tlist)}종목 — {', '.join(_tlist[:8])}{'…' if len(_tlist)>8 else ''}")
    _error_summary_lines.append(f"  재수집: py scripts/collect_backtest_data.py --stages daily_bars ohlcv --force --start {min(_missing_bar_errors)} --end {max(_missing_bar_errors)}")

if _proxy_warnings:
    _total_proxy = sum(len(v) for v in _proxy_warnings.values())
    _error_summary_lines.append(f"ℹ️ 옵션B 프록시 적용: {len(_proxy_warnings)}일 {_total_proxy}건 (일봉 O+H+L+C/4 대체)")

if _error_summary_lines:
    print("\n[데이터 오류 집계]")
    for _el in _error_summary_lines:
        print(f"  {_el}", flush=True)

# ── Telegram 자동 보고 (비활성화 — 배치 중 불필요 알림 방지) ──────────────────
# send_backtest_report() 호출 제거 (2026-04-24)

# ── 종합 결산 1분 쇼츠 및 블로그 대본 생성 (LIVE_MODE 또는 --llm 플래그 시에만) ──
if _llm_enabled:
    print(f"\n[LLMScriptEngine] 배치 결산 요약 대본(분기 통합 1회) 생성 중...")
    try:
        from src.engine.llm_script_engine import LLMScriptEngine
        engine = LLMScriptEngine()
        배치보고 = f"기간: {sys.argv[1]} ~ {sys.argv[2]}\n총 데이터: {json.dumps(results, ensure_ascii=False)}"
        script_output = engine.generate_batch_summary_script(combined_briefing=배치보고)
        print("  [SUCCESS] 배치 결산 대본이 성공적으로 생성되었습니다.")
    except Exception as _e:
        print(f"  [ERROR] 결산 대본 생성 실패: {_e}")
else:
    print("\n[LLMScriptEngine] 백테스트 모드 — 대본 생성 스킵 (활성화: --llm 또는 LIVE_MODE=1)")
