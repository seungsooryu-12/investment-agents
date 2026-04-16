@echo off
:: investment_agents 실행 스크립트
:: 이 파일을 investment_agents 폴더에 두고 더블클릭 또는 명령 프롬프트에서 실행

cd /d "%~dp0"

echo ==========================================
echo   Investment Agents Runner
echo   현재 경로: %CD%
echo ==========================================
echo.
echo 실행할 에이전트를 선택하세요:
echo   [1] 미국시장 (us_market) - daily
echo   [2] 미국시장 (us_market) - weekly
echo   [3] 미국시장 (us_market) - monthly
echo   [4] 환율 (fx) - daily
echo   [5] 원자재 (commodities) - daily
echo   [6] 반도체 (semiconductor) - daily
echo   [7] 지정학 (geopolitics) - daily
echo   [8] 전체 에이전트 - daily  (run_daily.py)
echo   [9] 직접 입력
echo.
set /p choice="번호 입력 (기본: 1): "

if "%choice%"=="1" (
    python layer1_agents/us_market/agent.py --type daily --no-tg
) else if "%choice%"=="2" (
    python layer1_agents/us_market/agent.py --type weekly --no-tg
) else if "%choice%"=="3" (
    python layer1_agents/us_market/agent.py --type monthly --no-tg
) else if "%choice%"=="4" (
    python layer1_agents/fx/agent.py --type daily --no-tg
) else if "%choice%"=="5" (
    python layer1_agents/commodities/agent.py --type daily --no-tg
) else if "%choice%"=="6" (
    python layer1_agents/semiconductor/agent.py --type daily --no-tg
) else if "%choice%"=="7" (
    python layer1_agents/geopolitics/agent.py --type daily --no-tg
) else if "%choice%"=="8" (
    python run_daily.py --no-tg
) else if "%choice%"=="9" (
    set /p cmd="실행할 명령: python "
    python %cmd%
) else (
    python layer1_agents/us_market/agent.py --type daily --no-tg
)

echo.
pause
