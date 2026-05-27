@echo off
chcp 65001 > nul
cd /d "C:\0.Devel\12.Calude\py_trading_system"

echo [%DATE% %TIME%] PC 기상 후 네트워크 연결 대기 중 (30초)... >> DATA\Log\schedule_run.log
timeout /t 30 /nobreak > nul

echo [%DATE% %TIME%] 모닝 브리핑 자동 실행 시작 >> DATA\Log\schedule_run.log
py run_morning_briefing.py >> DATA\Log\schedule_run.log 2>&1
echo [%DATE% %TIME%] 모닝 브리핑 자동 실행 종료 >> DATA\Log\schedule_run.log