"""Composition root：依設定組裝所有 adapter 與服務。換 LLM 或換向量庫只改設定，不改業務程式。"""

from __future__ import annotations

import contextlib
import copy
import logging
from typing import Any

from ai_ta.adapters.embedding.fake import FakeEmbedding
from ai_ta.adapters.embedding.ollama import OllamaEmbedding
from ai_ta.adapters.llm.registry import ModelRegistry, ModelsFile, Role, load_models_file
from ai_ta.adapters.storage.sqlite.audit_log import SqliteAuditLog
from ai_ta.adapters.storage.sqlite.db import make_engine
from ai_ta.adapters.storage.sqlite.learning import SqliteLearningRepository
from ai_ta.adapters.storage.sqlite.repositories import (
    SqliteBenchRepository,
    SqliteReflectionRepository,
    SqliteSessionRepository,
    SqliteThreadRepository,
    SqliteTurnRepository,
)
from ai_ta.adapters.vector_store.memory import NumpyVectorStore
from ai_ta.assembly import AgentAssembly, SharedParts
from ai_ta.audit.verify import verify_events
from ai_ta.config import Settings
from ai_ta.ports.audit import AuditEventType
from ai_ta.ports.clock import Clock, SystemClock
from ai_ta.ports.embedding import EmbeddingProvider
from ai_ta.ports.llm import GenerationOptions, LLMError, LLMProvider
from ai_ta.ports.vector_store import VectorStore
from ai_ta.rag.chunking import ChunkParams
from ai_ta.rag.indexer import Indexer, KnowledgeIndex
from ai_ta.rag.retriever import HybridRetriever, RetrievalParams
from ai_ta.rag.tokenizer import Tokenizer
from ai_ta.services.audit_service import AuditService
from ai_ta.services.bench import BenchService
from ai_ta.services.chat import ChatService
from ai_ta.services.dashboard import DashboardService
from ai_ta.services.kb import KBService
from ai_ta.services.reflection import ReflectionService
from ai_ta.tutor.context import TutorDeps, TutorParams
from ai_ta.tutor.output_check import CheckRules, get_checker
from ai_ta.tutor.pipeline import TutorPipeline
from ai_ta.tutor.prompt_registry import PromptRegistry
from ai_ta.tutor.tier_policy import get_tier_policy
from ai_ta.tutor.token_budget import TokenBudget

log = logging.getLogger("ai_ta")

# 設定頁可以在執行期修改的欄位（每次變更寫入稽核紀錄 config_changed）
RUNTIME_KEYS: dict[str, type] = {
    "llm.model": str,
    "llm.options.temperature": float,
    "llm.options.max_tokens": int,
    "rag.retrieval.top_k": int,
    "rag.retrieval.mode": str,
    "tutor.require_thinking": bool,
    "tutor.prompt_version": str,
    "output_check.max_retries": int,
}


def build_embedder(s: Settings) -> EmbeddingProvider | None:
    e = s.embedding
    if e.provider == "none":
        return None
    if e.provider == "fake":
        return FakeEmbedding(dimension=e.dimension)
    return OllamaEmbedding(base_url=e.base_url or s.llm.base_url, model=e.model, batch_size=e.batch_size,
                           options=e.options, timeout_s=e.timeout_s, keep_alive=s.llm.extra.get("keep_alive"))


def build_vector_store(s: Settings) -> VectorStore:
    if s.rag.vector_store == "memory":
        return NumpyVectorStore(None)
    if s.rag.vector_store == "chroma":
        from ai_ta.adapters.vector_store.chroma import ChromaVectorStore

        return ChromaVectorStore(s.index_dir)
    return NumpyVectorStore(s.index_dir)


class Container:
    def __init__(
        self,
        settings: Settings,
        *,
        llm: LLMProvider | None = None,
        embedder: EmbeddingProvider | str | None = "auto",
        clock: Clock | None = None,
    ) -> None:
        self.settings = settings
        s = settings
        self.clock = clock or SystemClock(s.app.timezone)

        # 儲存
        self.engine = make_engine(s.db_url)
        self.sessions = SqliteSessionRepository(self.engine)
        self.threads = SqliteThreadRepository(self.engine)
        self.turns = SqliteTurnRepository(self.engine)
        self.reflection_repo = SqliteReflectionRepository(self.engine)
        self.bench_repo = SqliteBenchRepository(self.engine)
        self.audit = SqliteAuditLog(self.engine, self.clock)

        # LLM
        models = load_models_file(s.resolve(s.agent.models_file)) if llm is None else ModelsFile()
        self.registry = ModelRegistry(s.llm, models, resolve=s.resolve, fixed=llm)

        # RAG
        self.embedder: EmbeddingProvider | None = (
            build_embedder(s) if isinstance(embedder, str) else embedder
        )
        self.tokenizer = Tokenizer(s.resolve(s.rag.user_dict))
        store = build_vector_store(s) if self.embedder is not None else None
        index_dir = None if s.rag.vector_store == "memory" else s.index_dir
        self.index = KnowledgeIndex(index_dir, store, self.tokenizer)
        self.indexer = Indexer(
            sources_file=s.resolve(s.rag.sources_file), corpus_root=s.corpus_root, index=self.index,
            embedder=self.embedder, params=ChunkParams(**s.rag.chunk.model_dump()), clock=self.clock,
        )
        self.retriever = HybridRetriever(self.index, self.embedder,
                                         RetrievalParams(**s.rag.retrieval.model_dump()))

        # Tutor
        self.prompts = PromptRegistry(s.resolve(s.tutor.prompts_dir))
        self.tier_policy = get_tier_policy(s.tutor.tier_policy)
        self._rebuild_checker()

        # Services
        self.chat = ChatService(
            sessions=self.sessions, threads=self.threads, turns=self.turns, audit=self.audit, clock=self.clock,
            pipeline_factory=self.make_pipeline, user_id=s.app.user_id,
            is_busy=lambda: self.registry.busy,
        )
        self.kb = KBService(index=self.index, indexer=self.indexer, retriever=self.retriever)
        self.audit_service = AuditService(audit=self.audit, threads=self.threads, turns=self.turns, clock=self.clock,
                                          env=s.app.env, exports_dir=s.exports_dir)
        self.reflections = ReflectionService(repo=self.reflection_repo, turns=self.turns, audit=self.audit,
                                             clock=self.clock, min_words=s.reflection.min_words,
                                             max_words=s.reflection.max_words)
        self.bench = BenchService(repo=self.bench_repo, chat=self.chat, turns=self.turns, audit=self.audit,
                                  clock=self.clock, questions_file=s.resolve(s.benchmark.questions_file),
                                  config_snapshot=self.config_snapshot, out_dir=s.bench_out_dir)
        self.dashboard = DashboardService(sessions=self.sessions, threads=self.threads, turns=self.turns,
                                          reflections=self.reflections, bench=self.bench_repo, audit=self.audit)

        # 新版對話流程、學習地圖、歷史對話
        self.learning = SqliteLearningRepository(self.engine)
        self.agent = AgentAssembly(SharedParts(
            sessions=self.sessions, threads=self.threads, turns=self.turns, audit=self.audit, clock=self.clock,
            chat=self.chat, kb=self.kb, embedder=self.embedder, registry=self.registry,
            settings=lambda: self.settings, tutor_deps=self.tutor_deps), self.learning)
        self.agent_chat = self.agent.chat
        self.learning_map = self.agent.map
        self.history = self.agent.history

    @property
    def llm(self) -> LLMProvider:
        """寫回覆的模型；切換後會換成新的。"""
        return self.registry.get("tutor")

    # ---- tutor ----

    def _rebuild_checker(self) -> None:
        oc = self.settings.output_check
        self.checker = get_checker(oc.checker, CheckRules(
            max_code_lines=oc.max_code_lines, per_tier_code_lines=dict(oc.per_tier_code_lines),
            block_definitions=oc.block_definitions, max_reply_chars=oc.max_reply_chars,
            block_repetition=oc.block_repetition, block_ungrounded_numbers=oc.block_ungrounded_numbers,
            ungrounded_integers=oc.ungrounded_integers,
            block_same_as_before=oc.block_same_as_before, same_as_before_ratio=oc.same_as_before_ratio,
            min_reply_chars=oc.min_reply_chars, fix_simplified=oc.fix_simplified,
            block_copied_context=oc.block_copied_context, copy_max_ratio=oc.copy_max_ratio,
            copy_max_run=oc.copy_max_run, block_echo=oc.block_echo, block_meta_voice=oc.block_meta_voice,
            block_example_leak=oc.block_example_leak))

    def tutor_params(self) -> TutorParams:
        s = self.settings
        o = s.llm.options
        return TutorParams(
            prompt_version=s.tutor.prompt_version,
            require_thinking=s.tutor.require_thinking,
            examples_in_prompt=s.tutor.examples_in_prompt,
            history_turns=s.tutor.history_turns,
            history_mode=s.tutor.history_mode,
            context_placement=s.tutor.context_placement,
            integrity_gate=s.tutor.integrity_gate,
            code_hints=s.tutor.code_hints,
            code_hint_min_confidence=s.tutor.code_hint_min_confidence,
            generation=GenerationOptions(temperature=o.temperature, top_p=o.top_p, max_tokens=o.max_tokens,
                                         context_window=o.context_window),
            max_retries=s.output_check.max_retries,
            retry_mode=s.output_check.retry_mode,
            retry_temperature=s.output_check.retry_temperature,
            early_abort=s.output_check.early_abort,
            fallback=s.output_check.fallback,
            max_reply_chars=s.output_check.max_reply_chars,
            append_closing=s.output_check.append_closing,
            budget=TokenBudget(**s.tutor.token_budget.model_dump(), context_window=o.context_window or 6144,
                               reply=o.max_tokens),
        )

    def tutor_deps(self) -> TutorDeps:
        return TutorDeps(llm=self.llm, retriever=self.retriever, prompts=self.prompts, tier_policy=self.tier_policy,
                         checker=self.checker, threads=self.threads, turns=self.turns, audit=self.audit,
                         clock=self.clock, params=self.tutor_params())

    def make_pipeline(self) -> TutorPipeline:
        return TutorPipeline(self.tutor_deps())

    def config_snapshot(self) -> dict[str, Any]:
        snap = self.settings.public_snapshot()
        try:
            snap["tutor"]["prompt_version_resolved"] = self.prompts.get(self.settings.tutor.prompt_version).version
        except FileNotFoundError:
            snap["tutor"]["prompt_version_resolved"] = None
        snap["llm"]["model"] = self.llm.model
        return snap

    # ---- 執行期設定 ----

    def runtime_settings(self) -> dict[str, Any]:
        snap = self.settings.model_dump(mode="json")
        out = {}
        for key in RUNTIME_KEYS:
            cur: Any = snap
            for part in key.split("."):
                cur = cur[part]
            out[key] = cur
        out["llm.provider"] = self.settings.llm.provider
        out["prompt_versions"] = self.prompts.list_versions()
        return out

    def update_runtime(self, changes: dict[str, Any]) -> dict[str, Any]:
        unknown = [k for k in changes if k not in RUNTIME_KEYS]
        if unknown:
            raise ValueError(f"這些設定不能在執行期修改：{unknown}")
        data = self.settings.model_dump()
        diff: dict[str, list[Any]] = {}
        for key, value in changes.items():
            value = RUNTIME_KEYS[key](value)
            parts = key.split(".")
            cur = data
            for p in parts[:-1]:
                cur = cur[p]
            if cur[parts[-1]] != value:
                diff[key] = [cur[parts[-1]], value]
                cur[parts[-1]] = value
        if not diff:
            return {}
        if "tutor.prompt_version" in diff:
            self.prompts.get(str(diff["tutor.prompt_version"][1]))  # 不存在就丟錯，不套用
        new = Settings.model_validate(copy.deepcopy(data))
        self.settings = new
        if "llm.model" in diff:
            self.registry.use_settings(new.llm)
        self.retriever.params = RetrievalParams(**new.rag.retrieval.model_dump())
        self._rebuild_checker()
        self.audit.append(AuditEventType.CONFIG_CHANGED, {"changes": diff})
        return diff

    async def switch_models(self, changes: dict[Role, str]) -> dict[str, list[str]]:
        """切換各工作使用的模型。新模型不能用時丟出錯誤，維持原設定；重新啟動後回到設定檔的選擇。"""
        diff = {role: [old, new] for role, (old, new) in (await self.registry.switch(changes)).items()}
        if diff:
            p = self.registry.profile("tutor")
            llm = self.settings.llm.model_copy(update={
                "provider": p.provider, "model": p.model, "api_key_env": p.api_key_env,
                "base_url": p.base_url or self.settings.llm.base_url})
            self.settings = self.settings.model_copy(update={"llm": llm})
            self.audit.append(AuditEventType.MODEL_SWITCHED, {
                "roles": diff, "models": {role: self.registry.profile(role).model for role in changes}})
        return {str(k): v for k, v in diff.items()}

    # ---- 系統檢查 ----

    async def health(self, *, deep: bool = True) -> dict[str, Any]:
        s = self.settings
        checks: list[dict[str, Any]] = []
        llm = await self.llm.health()
        fix = ""
        if not llm.ok and s.llm.provider == "ollama":
            fix = f"ollama pull {s.llm.model}" if "pull" in llm.detail else "ollama serve"
        checks.append({"name": "llm", "label": f"LLM（{s.llm.provider}：{self.llm.model}）", "ok": llm.ok,
                       "detail": llm.detail, "fix": fix})
        if self.embedder is None:
            checks.append({"name": "embedding", "label": "嵌入模型", "ok": True,
                           "detail": "未啟用（只用 BM25）", "fix": ""})
        elif s.embedding.provider == "ollama" and s.llm.provider == "ollama":
            try:
                names = {m.name for m in await self.llm.list_models()}
                ok = s.embedding.model in names or f"{s.embedding.model}:latest" in names
                checks.append({"name": "embedding", "label": f"嵌入模型（{s.embedding.model}）", "ok": ok,
                               "detail": "已下載" if ok else "尚未下載", "fix": "" if ok else
                               f"ollama pull {s.embedding.model}"})
            except LLMError as e:
                checks.append({"name": "embedding", "label": "嵌入模型", "ok": False, "detail": str(e),
                               "fix": "ollama serve"})
        else:
            checks.append({"name": "embedding", "label": f"嵌入模型（{s.embedding.provider}）", "ok": True,
                           "detail": self.embedder.model, "fix": ""})
        man = self.index.manifest
        idx_ok = self.index.ready
        mismatch = idx_ok and self.embedder is not None and man.embedding_model != self.embedder.model
        checks.append({
            "name": "index", "label": "知識庫索引", "ok": idx_ok and not mismatch,
            "detail": (
                f"{len(man.docs)} 份文件、{len(self.index.chunks)} 個片段，模式 {self.retriever.effective_mode()}"
                if idx_ok else "尚未建立索引"
            ) + ("；嵌入模型與索引不一致，需要重建" if mismatch else ""),
            "fix": "" if idx_ok and not mismatch else "ai-ta ingest" + (" --full" if mismatch else ""),
        })
        try:
            n = self.audit.count()
            checks.append({"name": "db", "label": "資料庫", "ok": True,
                           "detail": f"{s.db_url.split('///')[-1]}（{n} 筆稽核事件）", "fix": ""})
        except Exception as e:  # pragma: no cover
            checks.append({"name": "db", "label": "資料庫", "ok": False, "detail": str(e),
                           "fix": "檢查 data/ 是否可寫"})
        if deep:
            rep = verify_events(self.audit.iter_events())
            checks.append({"name": "audit", "label": "對話紀錄", "ok": rep.ok,
                           "detail": f"{rep.count} 筆，檢查過沒有被修改" if rep.ok
                           else "；".join(rep.problems[:3]),
                           "fix": "" if rep.ok else "ai-ta audit verify"})
        return {"ok": all(c["ok"] for c in checks), "env": s.app.env, "checks": checks}

    async def aclose(self) -> None:
        for obj in (self.registry, self.embedder):
            close = getattr(obj, "aclose", None)
            if close is not None:
                with contextlib.suppress(Exception):
                    await close()
        self.engine.dispose()
