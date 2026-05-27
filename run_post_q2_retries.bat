@echo off
echo Waiting for Q2 batch to finish...
:WAIT
tasklist | findstr "python.exe" > /dev/null
if %ERRORLEVEL%==0 (
    timeout /t 60 /nobreak > /dev/null
    goto WAIT
)

echo Q2 batch finished. Running fundamental retry...
py scripts/collect_backtest_data.py --start 2025-04-10 --end 2026-04-10 --stages fundamental --retry > data/logs/fundamental_naver_retry.log 2>&1

echo Running flow retry...  
py scripts/collect_backtest_data.py --start 2025-04-10 --end 2026-04-10 --stages flow --retry >> data/logs/flow_retry2.log 2>&1

echo All retries complete.
