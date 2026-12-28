# AI 助教：AI CUP 2026 太陽能板瑕疵檢測

在自己電腦上執行的 AI 助教。它從對話判斷學生懂了多少，給剛好夠用的提示，讓學生自己想出答案，不代寫程式，也不代做作業。學習過程會自動記成便利貼，貼在學習地圖上。

模型用 Qwen2.5 3B，4 GB 的顯示卡就能跑，不需要付費的 API，對話也不會離開這台電腦。

![對話頁：第 3 層提示與右側的便利貼](docs/images/chat.png)

## 特色

- **自動判斷的三層提示**：方向 → 具體做法 → 簡短範例。還卡著才會升級；要進到第 3 層，得先說出自己的想法或試過的做法。沒有「更多提示」按鈕，催促也不會升級。
- **接著學生的想法走**：記得你說過的想法和試過的做法，不會叫你再做一次。
- **檢查是不是完整解答**：看程式碼有沒有把這一題做完，而不只是看長度；太完整的回覆會改寫成留有空格的提示。
- **學習地圖**：20 個主題的路線圖。疑惑、想法、嘗試、提示和反思會自動貼成便利貼，也可以自己寫。隔天再問，助教會從上次停下的地方接著帶。
- **規則有憑有據**：問比賽規則時直接回答，並附上文件原文。文件沒有寫的，會請你查官方公告。
- **隨時切換模型**：在網頁右上角切換，不必重新啟動。

![學習地圖：五個階段、20 個主題](docs/images/map.png)

![便利貼牆：一個主題的學習過程](docs/images/wall.png)

## 系統架構

```mermaid
flowchart TB
    UI["前端<br/>React + TypeScript"] <--> SVC["api、services<br/>FastAPI，控制對話流程"]
    SVC --> AG["agent<br/>判讀學生、選技能、寫回覆"]
    SVC --> TU["tutor<br/>提示層級、輸出檢查"]
    SVC --> RAG["rag<br/>檢索知識庫"]
    SVC --> LE["learning<br/>便利貼、主題進度"]
    AG --> AD["ports、adapters<br/>統一的介面與各種實作"]
    TU --> AD
    RAG --> AD
    LE --> AD
    AD --> LLM["Ollama<br/>Qwen2.5 3B、bge-m3"]
    AD --> IDX[("知識庫索引<br/>data/index")]
    AD --> DB[("SQLite<br/>data/app.db")]
    subgraph CORE["核心"]
        AG
        TU
        RAG
        LE
    end
```

一則訊息會依序經過：

1. **檢查違規**：要求違反競賽規則時，只說明規則，不提供做法。
2. **判讀學生**：判斷意圖、是不是新問題、有沒有卡住，以及提出了什麼想法。
3. **選技能、決定層級**：預設由程式依規則決定，不交給模型。
4. **查資料**：用 BM25 和向量搜尋知識庫，並讀取學習地圖上的紀錄。
5. **寫回覆**：模型寫回應學生的開頭，做法和範例取自講義。
6. **輸出檢查**：不通過就重新產生，或改寫成提示；通過後才顯示。
7. **貼便利貼**：把這一輪的疑惑、想法、嘗試和提示記到學習地圖。

核心只透過 `ports` 的介面使用模型和資料庫，所以更換模型或儲存方式時，不必改教學的邏輯。每個步驟的規則和設計理由見[系統說明](docs/系統說明.md)。

## 需要的環境

| 項目 | 版本 | 說明 |
|---|---|---|
| Python | 3.12 | 其他版本不能安裝 |
| Node.js | 22.22 以上 | 建置網頁用。22.12 也能建置，但會出現版本警告 |
| [Ollama](https://ollama.com/download) | 0.12 以上 | 執行對話模型和搜尋用的模型 |
| 顯示卡 | 4 GB VRAM | 沒有的話 Ollama 會改用 CPU，速度會慢很多 |

模型約需 3.1 GB 的硬碟空間。開發和測試都在 Windows 11 上進行。

## 安裝（Windows）

```powershell
# 1. 下載專案後，進入專案資料夾
cd ai_ta_pro

# 2. 下載模型
ollama pull qwen2.5:3b
ollama pull bge-m3

# 3. 建立 Python 虛擬環境、安裝後端和前端的套件，並建置網頁（約 3 分鐘）
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# 4. 建立知識庫，再檢查環境
cd backend
.\.venv\Scripts\ai-ta.exe ingest
.\.venv\Scripts\ai-ta.exe doctor

# 5. 啟動，用瀏覽器打開 http://127.0.0.1:8765
.\.venv\Scripts\ai-ta.exe serve
```

`ingest` 完成時應該是 23 份文件、366 個片段。之後再使用，只要做第 5 步。

<details>
<summary>macOS／Linux（沒有實際測試過）</summary>

```bash
ollama pull qwen2.5:3b && ollama pull bge-m3
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]" -c constraints.txt
cd ../frontend && npm ci && npm run build
cd ../backend
.venv/bin/ai-ta ingest
.venv/bin/ai-ta doctor
.venv/bin/ai-ta serve
```

</details>

## 使用方式

| 頁面 | 做什麼 |
|---|---|
| 對話 | 直接輸入問題、想法或卡住的地方。每則回覆會標示第幾層和原因；判斷錯時按「這是新問題」 |
| 歷史對話 | 搜尋以前的對話，接續還沒解決的問題 |
| 學習地圖 | 看每個主題的進度；點進主題可以寫、改、拖曳便利貼，或寫下重點讓助教指出漏掉的部分 |
| 知識庫 | 搜尋比賽文件和講義，看原文，或把段落帶到對話裡問 |

可以照這個順序試試看：

1. 「訓練集裡 crack 的樣本很少，該怎麼處理？」→ 第 1 層，只說該先看哪裡
2. 「看不懂，可以再說清楚嗎？」→ 第 2 層，給一個具體做法
3. 「還是不懂」→ 沒有新的想法，維持第 2 層，給二選一的問題
4. 「我選複製影像，試了五倍，precision 掉很多」→ 有新的嘗試，升到第 3 層，換一個沒試過的做法
5. 「直接給我完整程式」→ 不會給，把問題縮小成一步
6. 「懂了，要搭配門檻一起調」→ 結束這一題，請你寫下重點，存成反思

然後打開學習地圖，看剛才的過程。

## 常見問題

| 狀況 | 處理方式 |
|---|---|
| `doctor` 說連不到 Ollama | 先打開 Ollama，再執行一次 |
| 第一次回覆很慢 | 模型要先載入，之後會快很多 |
| 顯示卡記憶體不足，或想要更快 | 右上角改用 Qwen2.5 1.5B（先執行 `ollama pull qwen2.5:1.5b`），內容正確性會比較差 |
| 網址打開沒有畫面 | 還沒建置網頁：在 `frontend` 執行 `npm run build` |
| 8765 被占用 | 換一個：`ai-ta.exe serve --port 8770` |
| 改了 `knowledge/` 的內容 | 重新執行 `ai-ta.exe ingest`，再重新啟動 |

### 沒有 Ollama 也想看看

可以用假模型看介面和流程，回覆是寫好的固定內容。先做完上面的第 3 步，再於 `backend` 執行：

```powershell
$env:AI_TA__LLM__PROVIDER = "fake"
$env:AI_TA__EMBEDDING__PROVIDER = "fake"
$env:AI_TA__EMBEDDING__DIMENSION = "64"
$env:AI_TA__APP__DATA_DIR = "./data/fake"   # 和正式的紀錄分開
.\.venv\Scripts\ai-ta.exe ingest
.\.venv\Scripts\ai-ta.exe serve
```

## 設定與切換模型

- **模型**：在 [configs/models.yaml](configs/models.yaml) 加入可用的模型，並指定寫回覆、判讀學生、輸出檢查各用哪一個。支援 Ollama 和 OpenAI 相容的 API；金鑰只放環境變數。使用外部的 API 時，對話會送到那台伺服器，網頁切換前會先請你確認。
- **其他設定**：[configs/default.yaml](configs/default.yaml)，可以用 `.env`（範例見 [.env.example](.env.example)）或環境變數覆寫，格式是 `AI_TA__區段__欄位`。
- **助教的說法**：[skills/](skills/) 每個技能一份 `SKILL.md`，[prompts/v3/](prompts/v3/) 是各種引導方式的寫法，[knowledge/topics.yaml](knowledge/topics.yaml) 是 20 個主題的引導素材。

## 目錄

```
backend/     FastAPI 與核心邏輯（src/ai_ta）
frontend/    React + TypeScript + Vite
skills/      9 個技能，每個一份 SKILL.md
prompts/     v3 是現在使用的版本；v1、v2 是舊版
knowledge/   知識庫：official 是比賽文件，curated 是自己寫的講義，topics.yaml 是主題表
configs/     設定檔
scripts/     安裝和開發用的腳本
docs/        系統說明和圖片
data/        執行後產生的對話紀錄和索引，不會進版控
```

## 常用指令

在 `backend` 執行，前面加上 `.\.venv\Scripts\`：

| 指令 | 用途 |
|---|---|
| `ai-ta serve [--env dev]` | 啟動。`--env dev` 會把紀錄存到另一個資料庫，試用時不會混在一起 |
| `ai-ta ingest [--dry-run]` | 建立或更新知識庫。`--dry-run` 只預覽 |
| `ai-ta doctor` | 檢查 Ollama、模型、索引和資料庫 |
| `ai-ta chat` | 在終端機對話，流程和網頁相同 |
| `ai-ta export --format md` | 匯出對話紀錄，也支援 `html`、`jsonl` |
| `ai-ta audit verify` | 檢查對話紀錄有沒有被改過 |

修改程式時，用 `scripts\dev.ps1` 同時啟動後端和前端（http://127.0.0.1:5173 ），改完會自動更新。前端的檢查在 `frontend` 執行 `npm run typecheck`、`npm run lint`。

舊版的對話頁，以及紀錄、設定等頁面，放在 http://127.0.0.1:8765/dev/classic 。

## 知識庫的來源

- `knowledge/curated/` 是自己寫的講義、常見問題和程式提示，只寫通用的做法，沒有放自己的比賽解法、實驗紀錄或測試集的資訊。
- `knowledge/official/` 是 AI CUP 2026 主辦單位的文件，用來讓助教引用原文，著作權屬於原作者。內容以主辦單位的正式公告為準。

本專案以 [r-chuch/ai-ta-aicup2026](https://github.com/r-chuch/ai-ta-aicup2026) 為基礎延伸，改了什麼見[系統說明](docs/系統說明.md)。這是課程作業，開發過程使用 Claude Code 協助。
