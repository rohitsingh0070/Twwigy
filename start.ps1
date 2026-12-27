# Single-command launcher for Twiggy Genie (Backend + MCP + Frontend)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"

Write-Host "Starting Twiggy Genie Backend + MCP (http://127.0.0.1:8000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$Backend'; `$Host.UI.RawUI.WindowTitle = 'Twiggy Backend (8000)'; python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
)

Write-Host "Starting Twiggy Genie Frontend (http://127.0.0.1:5173)..." -ForegroundColor Magenta
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$Frontend'; `$Host.UI.RawUI.WindowTitle = 'Twiggy Frontend (5173)'; npx vite --host 127.0.0.1 --port 5173"
)

Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:5173"
Write-Host "Both servers started! Close the two opened windows to stop them." -ForegroundColor Green
