# 開發模式：後端（uvicorn --reload，:8765）與前端（vite，:5173）同時啟動。
# 用法：powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 [-AppEnv dev] [-Fake]
#   -Fake：用假 LLM 與假嵌入模型（沒有 Ollama 時開發介面用）
# 關閉：在這個視窗按 Ctrl+C，會一併結束後端。

param(
    [string]$AppEnv = "dev",
    [switch]$Fake
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$aiTa = Join-Path $backend ".venv\Scripts\ai-ta.exe"

if (-not (Test-Path $aiTa)) { throw "找不到 $aiTa，請先執行 scripts\setup.ps1" }

if ($Fake) {
    $env:AI_TA__LLM__PROVIDER = "fake"
    $env:AI_TA__LLM__MODEL = "fake-tutor"
    $env:AI_TA__EMBEDDING__PROVIDER = "fake"
    $env:AI_TA__EMBEDDING__DIMENSION = "64"
    Write-Host "使用假模型（fake）" -ForegroundColor Yellow
}

Write-Host "== 啟動後端：http://127.0.0.1:8765（env=$AppEnv）" -ForegroundColor Cyan
$backendProc = Start-Process -FilePath $aiTa -ArgumentList @("serve", "--env", $AppEnv, "--reload") `
    -WorkingDirectory $backend -PassThru -NoNewWindow

try {
    if (Test-Path (Join-Path $frontend "package.json")) {
        Write-Host "== 啟動前端：http://127.0.0.1:5173" -ForegroundColor Cyan
        Push-Location $frontend
        try { npm run dev } finally { Pop-Location }
    } else {
        Write-Host "沒有前端專案，只啟動後端。按 Ctrl+C 結束。"
        Wait-Process -Id $backendProc.Id
    }
} finally {
    if (-not $backendProc.HasExited) {
        Write-Host "== 結束後端（PID $($backendProc.Id)）" -ForegroundColor Cyan
        # --reload 會再開子行程，連同子行程一起結束
        taskkill /T /F /PID $backendProc.Id | Out-Null
    }
}
