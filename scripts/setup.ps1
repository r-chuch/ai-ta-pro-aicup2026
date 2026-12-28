# AI TA 一次安裝：後端 venv 與套件、前端套件與網頁建置。
# 用法（在專案資料夾）：powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

function Assert-LastExit([string]$what) {
    if ($LASTEXITCODE -ne 0) { throw "$what 失敗（結束代碼 $LASTEXITCODE）" }
}

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "找不到 npm，請先安裝 Node.js 22 以上：https://nodejs.org" }

Write-Host "== 後端：建立 .venv（Python 3.12）" -ForegroundColor Cyan
Push-Location $backend
try {
    if (-not (Test-Path ".venv\Scripts\python.exe")) {
        if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "找不到 py，請先安裝 Python 3.12：https://www.python.org" }
        py -3.12 -m venv .venv
        Assert-LastExit "建立 venv（請確認 py -3.12 --version 有回應）"
    }
    .\.venv\Scripts\python.exe -m pip install -e ".[dev]" -c constraints.txt
    Assert-LastExit "pip install"
} finally { Pop-Location }

Write-Host "== 前端：安裝套件並建置網頁" -ForegroundColor Cyan
Push-Location $frontend
try {
    npm ci
    Assert-LastExit "npm ci"
    npm run build
    Assert-LastExit "npm run build"
} finally { Pop-Location }

Write-Host "== 檢查 Ollama" -ForegroundColor Cyan
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    ollama list
} else {
    Write-Host "在 PATH 找不到 ollama。還沒安裝的話，請到 https://ollama.com/download 下載。" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "安裝完成。下一步：" -ForegroundColor Green
Write-Host "  ollama pull qwen2.5:3b"
Write-Host "  ollama pull bge-m3"
Write-Host "  cd backend"
Write-Host "  .\.venv\Scripts\ai-ta.exe ingest"
Write-Host "  .\.venv\Scripts\ai-ta.exe doctor"
Write-Host "  .\.venv\Scripts\ai-ta.exe serve"
