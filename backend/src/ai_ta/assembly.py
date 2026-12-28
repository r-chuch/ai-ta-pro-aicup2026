"""組裝新版對話流程（agent、學習地圖、歷史對話）。由 bootstrap.Container 建立一次。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from ai_ta.adapters.llm.registry import ModelRegistry
from ai_ta.adapters.storage.sqlite.learning import SqliteLearningRepository
from ai_ta.agent.planner import Planner, RoutedPlanner, ToolCallingPlanner
from ai_ta.agent.reply import StyleBook
from ai_ta.agent.signals.analyzer import AnalyzerParams, StudentAnalyzer
from ai_ta.agent.signals.faq import FaqTitles
from ai_ta.agent.signals.topic_matcher import TopicMatcher
from ai_ta.agent.skills import load_skills
from ai_ta.agent.steps import ReplyTools
from ai_ta.agent.tools import TOOL_NAMES, build_toolbox
from ai_ta.config import Settings
from ai_ta.learning.brief import LearningReader
from ai_ta.learning.catalog import load_topics
from ai_ta.learning.notebook import Notebook
from ai_ta.learning.recorder import LearningRecorder
from ai_ta.ports.audit import AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.embedding import EmbeddingProvider
from ai_ta.ports.llm import GenerationOptions
from ai_ta.ports.repositories import SessionRepository, ThreadRepository, TurnRepository
from ai_ta.services.agent_chat import AgentChatService, AgentParams, Runtime
from ai_ta.services.chat import ChatService
from ai_ta.services.history import HistoryService
from ai_ta.services.kb import KBService
from ai_ta.services.learning_map import LearningMapService
from ai_ta.tutor.context import TutorDeps
from ai_ta.tutor.integrity import SemanticIntegrity
from ai_ta.tutor.output_check import ModelJudge, SolutionJudge


@dataclass(frozen=True)
class SharedParts:
    """新舊流程共用的元件。"""

    sessions: SessionRepository
    threads: ThreadRepository
    turns: TurnRepository
    audit: AuditLog
    clock: Clock
    chat: ChatService
    kb: KBService
    embedder: EmbeddingProvider | None
    registry: ModelRegistry
    settings: Callable[[], Settings]
    tutor_deps: Callable[[], TutorDeps]


class AgentAssembly:
    def __init__(self, parts: SharedParts, learning: SqliteLearningRepository) -> None:
        s = parts.settings()
        a = s.agent
        user = s.app.user_id
        self.parts = parts
        self.catalog = load_topics(s.resolve(a.topics_file))
        # 測試環境不在專案資料夾留下快取
        cache = None if s.app.env == "test" else s.data_dir / "cache" / "topics.npz"
        self.matcher = TopicMatcher(self.catalog, parts.embedder, cache)
        self.faq = FaqTitles(lambda: (c.section_path for c in parts.kb.chunks.values()), self.matcher.embed)
        self.notebook = Notebook(learning, parts.audit, parts.clock, self.catalog, user)
        self.reader = LearningReader(learning, parts.threads, self.catalog, user)
        self.recorder = LearningRecorder(self.notebook, self.matcher.embed,
                                         related_min_similarity=a.related_min_similarity)
        self.toolbox = build_toolbox(kb=parts.kb, reader=self.reader, notebook=self.notebook, turns=parts.turns)
        self.skills = load_skills(s.resolve(a.skills_dir), TOOL_NAMES)
        self.styles = StyleBook(s.resolve(s.tutor.prompts_dir) / a.prompt_version / "styles.yaml")
        self.solution_judge = SolutionJudge(self.catalog.solutions)
        prompts = parts.tutor_deps().prompts.get(a.prompt_version)
        self.integrity = SemanticIntegrity(
            prompts.integrity, parts.embedder if a.integrity.semantic else None,
            min_similarity=a.integrity.min_similarity, margin=a.integrity.margin)

        self.chat = AgentChatService(
            chat=parts.chat, sessions=parts.sessions, threads=parts.threads, turns=parts.turns, learning=learning,
            audit=parts.audit, clock=parts.clock, catalog=self.catalog, toolbox=self.toolbox, reader=self.reader,
            recorder=self.recorder, runtime=self.runtime, is_busy=lambda: parts.registry.busy)
        self.map = LearningMapService(repo=learning, threads=parts.threads, catalog=self.catalog, reader=self.reader,
                                      notebook=self.notebook, matcher=self.matcher, user_id=user)
        self.history = HistoryService(sessions=parts.sessions, threads=parts.threads, turns=parts.turns,
                                      learning=learning, catalog=self.catalog)

    def runtime(self) -> Runtime:
        """依目前的設定與模型組出這一輪要用的元件。"""
        s = self.parts.settings()
        a, registry = s.agent, self.parts.registry
        window = s.llm.options.context_window or 6144
        return Runtime(analyzer=self.analyzer(), planner=self._planner(s, window),
                       reply=ReplyTools(
                           skills=self.skills, styles=self.styles, judge=self.solution_judge,
                           model_judge=(ModelJudge(registry.get("judge"), self.skills["guard-reply"].body,
                                                   context_window=window) if a.judge_second_opinion else None),
                           embed=self.matcher.embed, faq=self.faq),
                       deps=self._deps(s), integrity=self.integrity,
                       params=AgentParams(max_tool_calls=a.max_tool_calls, use_map=a.use_map))

    def analyzer(self) -> StudentAnalyzer:
        s = self.parts.settings()
        a = s.agent
        params = AnalyzerParams(**a.topics.model_dump(), llm_second_opinion=a.effort_second_opinion,
                                context_window=s.llm.options.context_window or 6144)
        return StudentAnalyzer(self.catalog, self.matcher, self.parts.registry.get("analyzer"), params,
                               instruction=self.skills["analyze-student"].body, faq=self.faq)

    def _planner(self, s: Settings, window: int) -> Planner:
        routed = RoutedPlanner(self.skills, self.matcher.embed)
        kind = s.agent.planner
        if kind == "auto":
            kind = "tool_calling" if self.parts.registry.profile("tutor").supports_tools else "routed"
        if kind == "routed":
            return routed
        return ToolCallingPlanner(routed, self.toolbox, self.parts.registry.get("tutor"), context_window=window)

    def _deps(self, s: Settings) -> TutorDeps:
        a = s.agent
        base = self.parts.tutor_deps()
        params = replace(
            base.params, prompt_version=a.prompt_version, max_retries=a.max_retries,
            generation=GenerationOptions(temperature=a.temperature, top_p=s.llm.options.top_p, max_tokens=a.max_tokens,
                                         context_window=s.llm.options.context_window))
        return replace(base, params=params)
