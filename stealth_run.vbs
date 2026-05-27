Set WinScriptHost = CreateObject("WScript.Shell")
' 0 옵션이 CMD 창을 완전히 숨긴 상태로 백그라운드 실행하게 만듭니다.
WinScriptHost.Run Chr(34) & "C:\0.Devel\12.Calude\py_trading_system\run_briefing.bat" & Chr(34), 0
Set WinScriptHost = Nothing