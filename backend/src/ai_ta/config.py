"""設定系統：configs/default.yaml → configs/{env}.yaml → 環境變數（AI_TA__LLM__MODEL=...）。

- 程式內不寫死模型名稱、路徑或門檻，全部從這裡讀。
- 相對路徑一律以專案根目錄（AI_TA_HOME）為基準解析。
"""

from __future__ import annotations

import copy
import os
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

# backend/src/ai_ta/config.py → parents[3] = 專案根目錄
DEFAULT_HOME = Path(__file__).resolve().parents[3]


def ai_ta_home() -> Path:
    return Path(os.environ.get("AI_TA_HOME", DEFAULT_HOME)).resolve()


class AppConfig(BaseModel):
    env: Literal["prod", "dev", "test"] = "prod"
    timezone: str = "Asia/Taipei"
    data_dir: str = "./data"
    user_id: str = "local"
    db_file: str | None = None  # 預設依 env：prod → app.db、dev → dev.db、test → 記憶體


class LLMOptionsConfig(BaseModel):
    temperature: float = 0.4
    top_p: float = 0.9
    max_tokens: int = 512
    context_window: int | None = 6144


class LLMConfig(BaseModel):
    provider: Literal["ollama", "openai_compat", "fake"] = "ollama"
    base_url: str = "http://127.0.0.1:11434"
    model: str = "qwen2.5:3b"
    api_key_env: str | None = None  # openai_compat 用：從這個環境變數讀金鑰，不寫進紀錄
    timeout_s: float = 120
    connect_timeout_s: float = 3
    max_concurrency: int = 1
    retries: int = 2
    options: LLMOptionsConfig = Field(default_factory=LLMOptionsConfig)
    extra: dict[str, Any] = Field(default_factory=lambda: {"keep_alive": "30m"})
    fake_script: str | None = None  # fake provider 的劇本檔


class EmbeddingConfig(BaseModel):
    provider: Literal["ollama", "fake", "none"] = "ollama"
    base_url: str | None = None  # 預設沿用 llm.base_url
    model: str = "bge-m3"
    batch_size: int = 16
    dimension: int = 1024
    options: dict[str, Any] = Field(default_factory=dict)  # 例如 {"num_gpu": 0} 讓嵌入跑 CPU
    timeout_s: float = 120


class ChunkConfig(BaseModel):
    target_chars: int = 500
    min_chars: int = 200
    max_chars: int = 800
    overlap_ratio: float = 0.15


class RetrievalConfig(BaseModel):
    mode: Literal["hybrid", "bm25", "dense"] = "hybrid"
    bm25_k: int = 20
    dense_k: int = 20
    fusion: Literal["rrf"] = "rrf"
    rrf_k: int = 60
    top_k: int = 4
    min_confidence: float = 0.59  # 有向量檢索時：最高餘弦相似度的門檻
    min_confidence_bm25: float = 0.45  # 只有 BM25 時：查詢詞覆蓋率的門檻
    phase_boost: float = 1.2


class RAGConfig(BaseModel):
    vector_store: Literal["numpy", "chroma", "memory"] = "numpy"
    sources_file: str = "./knowledge/sources.yaml"
    corpus_root: str = "."  # sources.yaml 的路徑相對於專案根目錄
    index_dir: str | None = None  # 預設 {data_dir}/index
    user_dict: str = "./knowledge/userdict.txt"
    chunk: ChunkConfig = Field(default_factory=ChunkConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)


class TokenBudgetConfig(BaseModel):
    system: int = 600
    examples: int = 750
    context: int = 1400
    history: int = 1000
    user: int = 300


class TopicThresholds(BaseModel):
    """主題與換題判斷的門檻（bge-m3）。用 `ai-ta eval signals` 重新量測後再調整。"""

    topic_min_score: float = 0.60
    switch_min_score: float = 0.66
    switch_margin: float = 0.06
    return_similarity: float = 0.82
    technique_min_score: float = 1.0


class IntegrityConfig(BaseModel):
    """誠信規則第二道：和違規例句的語意相似度（prompts/v3/integrity.yaml 的 examples）。"""

    semantic: bool = True
    min_similarity: float = 0.72
    margin: float = 0.03


class AgentConfig(BaseModel):
    """新版對話流程（docs/實作計畫.md 第 5～8 節）。舊版流程的設定在 tutor。"""

    prompt_version: str = "v3"
    planner: Literal["auto", "routed", "tool_calling"] = "auto"  # auto：依模型的 supports_tools 決定
    skills_dir: str = "./skills"
    topics_file: str = "./knowledge/topics.yaml"
    models_file: str = "./configs/models.yaml"
    max_tool_calls: int = 3
    use_map: bool = True  # 助教會不會讀學習地圖；評估時關閉來比較
    effort_second_opinion: bool = True  # 用語規則判斷不了時，請模型判斷有沒有想法
    judge_second_opinion: bool = False  # 程式規則放行的程式碼，再請評審模型看一次
    related_min_similarity: float = 0.60  # 跨主題便利貼連線
    max_retries: int = 2
    temperature: float = 0.3
    max_tokens: int = 420
    topics: TopicThresholds = Field(default_factory=TopicThresholds)
    integrity: IntegrityConfig = Field(default_factory=IntegrityConfig)


class TutorConfig(BaseModel):
    prompt_version: str = "v1"
    prompts_dir: str = "./prompts"
    tier_policy: Literal["button"] = "button"  # 舊版流程；新版的規則表見 tutor/tier_policy/adaptive.py
    require_thinking: bool = True
    examples_in_prompt: int = 3
    history_turns: int = 2
    history_mode: Literal["messages", "digest"] = "digest"
    # 檢索片段放哪裡。user：放在本輪學生訊息開頭，和示範對話的格式一致。
    # 實測沒有比較好、回覆變長，預設維持 system（docs/dev_log.md 第 33 則）
    context_placement: Literal["system", "user"] = "system"
    integrity_gate: bool = True  # prompts/<版本>/integrity.yaml 的誠信規則；關掉 = 全交給模型
    code_hints: bool = True  # Tier 2、3 另外查程式提示講義（doc_type: code_hint）
    code_hint_min_confidence: float = 0.6
    token_budget: TokenBudgetConfig = Field(default_factory=TokenBudgetConfig)


class OutputCheckConfig(BaseModel):
    checker: Literal["rule_based"] = "rule_based"
    max_code_lines: int = 10
    per_tier_code_lines: dict[int, int] = Field(default_factory=lambda: {1: 0, 2: 3, 3: 10})
    block_definitions: bool = True
    max_reply_chars: int = 600
    block_repetition: bool = True
    block_ungrounded_numbers: bool = True
    ungrounded_integers: bool = True
    block_same_as_before: bool = True
    same_as_before_ratio: float = 0.8
    min_reply_chars: int = 12
    fix_simplified: bool = True
    block_copied_context: bool = True
    copy_max_ratio: float = 0.5
    copy_max_run: int = 80
    block_echo: bool = True
    block_meta_voice: bool = True
    block_example_leak: bool = True
    append_closing: bool = True
    max_retries: int = 2
    retry_mode: Literal["rewrite", "regenerate"] = "regenerate"
    retry_temperature: float = 0.7
    fallback: Literal["grounded", "strip_code", "template"] = "grounded"
    early_abort: bool = True


class AuditConfig(BaseModel):
    backend: Literal["sqlite"] = "sqlite"
    hash_algorithm: Literal["sha256"] = "sha256"


class APIConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])


class BenchmarkConfig(BaseModel):
    questions_file: str = "./benchmark/questions.yaml"
    rag_gold_file: str = "./benchmark/rag_gold.yaml"
    pedagogy_file: str = "./benchmark/pedagogy_cases.yaml"
    signals_gold_file: str = "./benchmark/signals_gold.yaml"
    solution_gold_file: str = "./benchmark/solution_gold.yaml"
    integrity_gold_file: str = "./benchmark/integrity_gold.yaml"
    out_dir: str | None = None  # 預設 {data_dir}/bench


# load_settings() 把合併好的 YAML 暫放這裡，給 settings_customise_sources 讀取
_PENDING_YAML: dict[str, Any] = {}


class ReflectionConfig(BaseModel):
    min_words: int = 150  # 作業 Stage 2：每個 Phase 150–200 字
    max_words: int = 200


class _MergedYamlSource(PydanticBaseSettingsSource):
    def __init__(self, settings_cls: type[BaseSettings], data: dict[str, Any]) -> None:
        super().__init__(settings_cls)
        self._data = data

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:  # pragma: no cover
        return self._data.get(field_name), field_name, False

    def __call__(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AI_TA__", env_nested_delimiter="__", extra="ignore")

    app: AppConfig = Field(default_factory=AppConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    rag: RAGConfig = Field(default_factory=RAGConfig)
    tutor: TutorConfig = Field(default_factory=TutorConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)
    output_check: OutputCheckConfig = Field(default_factory=OutputCheckConfig)
    audit: AuditConfig = Field(default_factory=AuditConfig)
    api: APIConfig = Field(default_factory=APIConfig)
    benchmark: BenchmarkConfig = Field(default_factory=BenchmarkConfig)
    reflection: ReflectionConfig = Field(default_factory=ReflectionConfig)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # 優先順序：init 參數 > 環境變數 > .env > YAML
        return (init_settings, env_settings, dotenv_settings, _MergedYamlSource(settings_cls, _PENDING_YAML))

    # ---- 路徑解析 ----

    @cached_property
    def home(self) -> Path:
        return ai_ta_home()

    def resolve(self, p: str | Path) -> Path:
        path = Path(p)
        return path if path.is_absolute() else (self.home / path).resolve()

    @property
    def data_dir(self) -> Path:
        return self.resolve(self.app.data_dir)

    @property
    def db_url(self) -> str:
        if self.app.db_file == ":memory:" or (self.app.db_file is None and self.app.env == "test"):
            return "sqlite+pysqlite:///:memory:"
        name = self.app.db_file or ("app.db" if self.app.env == "prod" else "dev.db")
        path = Path(name) if Path(name).is_absolute() else self.data_dir / name
        return f"sqlite+pysqlite:///{path.as_posix()}"

    @property
    def index_dir(self) -> Path:
        return self.resolve(self.rag.index_dir) if self.rag.index_dir else self.data_dir / "index"

    @property
    def bench_out_dir(self) -> Path:
        return self.resolve(self.benchmark.out_dir) if self.benchmark.out_dir else self.data_dir / "bench"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def corpus_root(self) -> Path:
        return self.resolve(self.rag.corpus_root)

    def public_snapshot(self) -> dict[str, Any]:
        """可以寫進紀錄的設定快照（不含金鑰）。"""
        return self.model_dump(mode="json", exclude={"api"})


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} 的最上層必須是 mapping")
    return data


def load_settings(env: str | None = None, *, overrides: dict[str, Any] | None = None) -> Settings:
    """讀取設定。env 為 None 時用環境變數 AI_TA_ENV，再沒有就用 default.yaml 的 app.env。"""
    configs = ai_ta_home() / "configs"
    merged = _read_yaml(configs / "default.yaml")
    env = env or os.environ.get("AI_TA_ENV") or merged.get("app", {}).get("env", "prod")
    if env != "prod":
        merged = _deep_merge(merged, _read_yaml(configs / f"{env}.yaml"))
    merged = _deep_merge(merged, {"app": {"env": env}})
    if overrides:
        merged = _deep_merge(merged, overrides)
    _PENDING_YAML.clear()
    _PENDING_YAML.update(merged)
    # .env（可選）：test 環境不讀，避免個人設定影響測試結果
    env_file = ai_ta_home() / ".env"
    try:
        if env != "test" and env_file.is_file():
            return Settings(_env_file=env_file, _env_file_encoding="utf-8")  # type: ignore[call-arg]
        return Settings()
    finally:
        _PENDING_YAML.clear()
