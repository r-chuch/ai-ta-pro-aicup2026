"""ai-ta 指令列工具：serve / ingest / chat / doctor / audit / export / bench / eval / prompts。"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections.abc import Coroutine
from pathlib import Path
from typing import Annotated, Any

import typer

from ai_ta.config import Settings, load_settings

app = typer.Typer(help="AI CUP 2026 太陽能板瑕疵檢測與根因分析：引導式 AI 助教", no_args_is_help=True,
                  pretty_exceptions_enable=False)
audit_app = typer.Typer(help="稽核紀錄：驗證雜湊鏈", no_args_is_help=True)
bench_app = typer.Typer(help="Stage 2 基準測試：題目集、執行、報告", no_args_is_help=True)
eval_app = typer.Typer(help="評估：檢索（RAG）與教學", no_args_is_help=True)
prompts_app = typer.Typer(help="Prompt 版本", no_args_is_help=True)
app.add_typer(audit_app, name="audit")
app.add_typer(bench_app, name="bench")
app.add_typer(eval_app, name="eval")
app.add_typer(prompts_app, name="prompts")

EnvOpt = Annotated[str | None, typer.Option("--env", "-e", help="prod（data/app.db）、dev（data/dev.db）或 test")]


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def _settings(env: str | None) -> Settings:
    _utf8()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    return load_settings(env)


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def _container(env: str | None):  # type: ignore[no-untyped-def]
    from ai_ta.bootstrap import Container

    return Container(_settings(env))


# ---- serve ----------------------------------------------------------------------


@app.command()
def serve(
    env: EnvOpt = None,
    host: Annotated[str | None, typer.Option(help="預設取設定 api.host")] = None,
    port: Annotated[int | None, typer.Option(help="預設取設定 api.port")] = None,
    reload: Annotated[bool, typer.Option(help="開發用：程式改動時自動重啟")] = False,
) -> None:
    """啟動 API 伺服器（若 frontend/dist 存在，也提供網頁）。"""
    import os

    import uvicorn

    s = _settings(env)
    os.environ["AI_TA_ENV"] = s.app.env
    logging.getLogger("ai_ta").setLevel(logging.INFO)
    url = f"http://{host or s.api.host}:{port or s.api.port}"
    typer.echo(f"AI TA（env={s.app.env}，LLM={s.llm.provider}:{s.llm.model}）→ {url}")
    uvicorn.run("ai_ta.api.app:create_app", factory=True, host=host or s.api.host, port=port or s.api.port,
                reload=reload, log_level="info")


# ---- ingest ---------------------------------------------------------------------


@app.command()
def ingest(
    env: EnvOpt = None,
    full: Annotated[bool, typer.Option("--full", help="整份重建（忽略增量）")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="只載入與切塊，列出統計，不嵌入")] = False,
) -> None:
    """建立或更新知識庫索引（依 knowledge/sources.yaml 白名單）。"""
    c = _container(env)
    if dry_run:
        total = 0
        for rs, chunks in c.indexer.preview():
            lens = [len(x.text) for x in chunks] or [0]
            total += len(chunks)
            avg = sum(lens) // len(lens)
            typer.echo(f"{rs.doc_id:42s} {len(chunks):4d} 塊  字數 {min(lens):4d}–{max(lens):4d}  平均 {avg:4d}")
        typer.echo(f"合計 {total} 塊")
        return

    async def go() -> None:
        try:
            rep = await c.kb.reindex(full=full)
        finally:
            await c.aclose()
        typer.echo(f"完成：{rep.n_docs} 份文件、{rep.n_chunks} 個片段（嵌入 {rep.n_embedded} 個，{rep.elapsed_s} 秒）")
        for label, items in (("新增", rep.added), ("更新", rep.updated), ("移除", rep.removed)):
            if items:
                typer.echo(f"  {label}：{', '.join(items)}")
        if rep.full_rebuild:
            typer.echo("  （整份重建：切塊參數或嵌入模型有變，或指定了 --full）")

    _run(go())


# ---- doctor ---------------------------------------------------------------------


@app.command()
def doctor(env: EnvOpt = None) -> None:
    """系統檢查：Ollama、模型、索引、資料庫、雜湊鏈。失敗時顯示修正指令。"""
    c = _container(env)

    async def go() -> dict[str, Any]:
        try:
            health: dict[str, Any] = await c.health()
            return health
        finally:
            await c.aclose()

    h = _run(go())
    for ck in h["checks"]:
        mark = "✔" if ck["ok"] else "✘"
        typer.echo(f" {mark} {ck['label']}：{ck['detail']}")
        if not ck["ok"] and ck["fix"]:
            typer.echo(f"     修正：{ck['fix']}")
    raise typer.Exit(0 if h["ok"] else 1)


# ---- chat（終端機版）--------------------------------------------------------------


@app.command()
def chat(env: EnvOpt = None) -> None:
    """在終端機和助教對話（和網頁相同的流程，也會記到學習地圖）。指令：:new 新的對話、:wrong 這是新問題、:quit 離開。"""
    from ai_ta.services.errors import to_user_error

    c = _container(env)

    async def go() -> None:
        session = last = None
        typer.echo("直接輸入問題、想法或卡住的地方；:quit 離開。")
        while True:
            try:
                line = input("\n你 › ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if line == ":quit":
                break
            if line == ":new":
                session = last = None
                typer.echo("已開始新的對話。")
                continue
            if not line or (line == ":wrong" and last is None):
                continue
            try:
                res = (await c.agent_chat.as_new_question(last) if line == ":wrong" and last
                       else await c.agent_chat.send(line, session_id=session))
            except Exception as e:  # 顯示原因後可以繼續對話
                err = to_user_error(e)
                typer.echo(f"⚠ {err.message} {err.hint}")
                continue
            session, last = res.session.id, res.turn.id
            typer.echo(f"\n助教（第 {int(res.turn.tier)} 層・{res.signals.reason}）：\n{res.turn.assistant_text}")
        await c.aclose()

    _run(go())


# ---- audit / export -------------------------------------------------------------


@audit_app.command("verify")
def audit_verify(
    env: EnvOpt = None,
    file: Annotated[Path | None, typer.Option("--file", help="驗證匯出的 JSONL 檔（不需要資料庫）")] = None,
) -> None:
    """重新計算整條雜湊鏈；同時核對 turns 表與稽核事件是否一致。"""
    _utf8()
    if file is not None:
        from ai_ta.audit.verify import verify_jsonl

        rep = verify_jsonl(file)
    else:
        c = _container(env)
        rep = c.audit_service.verify()
    typer.echo(("✔ 驗證通過" if rep.ok else "✘ 驗證失敗") + f"：{rep.count} 筆事件，head seq {rep.head_seq}")
    typer.echo(f"  head hash：{rep.head_hash}")
    for p in rep.problems:
        typer.echo(f"  - {p}")
    raise typer.Exit(0 if rep.ok else 1)


@app.command()
def export(
    env: EnvOpt = None,
    format: Annotated[str, typer.Option("--format", "-f", help="jsonl／md／html")] = "md",
    phase: Annotated[str | None, typer.Option(help="只匯出某個 Phase（md／html）")] = None,
) -> None:
    """匯出對話紀錄到 data/exports/，附雜湊鏈最後一個雜湊值。"""
    from ai_ta.domain import Phase

    c = _container(env)
    res = c.audit_service.export(format, phase=Phase(phase) if phase else None)
    typer.echo(f"已匯出：{res.path}")
    typer.echo(f"head hash（seq {res.head_seq}）：{res.head_hash}")
    if format == "jsonl":
        typer.echo(f"驗證：ai-ta audit verify --file \"{res.path}\"")


# ---- bench ----------------------------------------------------------------------


@bench_app.command("sync")
def bench_sync(env: EnvOpt = None) -> None:
    """從 benchmark/questions.yaml 匯入題目集。"""
    c = _container(env)
    r = c.bench.sync_questions()
    typer.echo(f"同步 {r['synced']} 題；各 Phase：{r['coverage']}")
    if r["changed"]:
        typer.echo(f"問法有改動（舊回覆將標為失效）：{', '.join(r['changed'])}")


IMPORT_HELP = "JSON 陣列，每筆：question_id、source、model_label、question_text、reply_text"


@bench_app.command("import")
def bench_import(
    file: Annotated[Path, typer.Argument(help=IMPORT_HELP)],
    env: EnvOpt = None,
) -> None:
    """匯入 GPT／Claude 端的回覆（在官方介面用同一個問法提問後整理成 JSON）。問法必須一字不差。"""
    from ai_ta.services.errors import to_user_error

    c = _container(env)
    try:
        replies = c.bench.import_file(file)
    except Exception as e:
        ue = to_user_error(e)
        typer.echo(f"✘ {ue.message}" + (f"\n  → {ue.hint}" if ue.hint else ""), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"已匯入 {len(replies)} 筆回覆")


@bench_app.command("run")
def bench_run(
    env: EnvOpt = None,
    label: Annotated[str, typer.Option(help="這次執行的標籤，例如「v1 qwen2.5:1.5b」")] = "",
    only: Annotated[list[str] | None, typer.Option("--only", help="只跑指定題目 id（可重複）")] = None,
) -> None:
    """TA 端自動跑完三層提示，並存下設定快照。"""
    c = _container(env)
    c.bench.sync_questions()

    async def go() -> None:
        run = c.bench.create_run(label)
        typer.echo(f"執行 {run.id[:8]}（{label or '未命名'}）…")
        try:
            replies = await c.bench.run_ta(run.id, only)
        finally:
            await c.aclose()
        typer.echo(f"完成：{len(replies)} 筆 TA 回覆")

    _run(go())


@bench_app.command("report")
def bench_report(env: EnvOpt = None, run: Annotated[str | None, typer.Option(help="只看某次執行")] = None) -> None:
    """產生比較分析報告（Markdown）。"""
    c = _container(env)
    _, path = c.bench.report(run_id=run)
    typer.echo(f"報告：{path}")


# ---- eval -----------------------------------------------------------------------


@eval_app.command("rag")
def eval_rag(
    env: EnvOpt = None,
    ablation: Annotated[bool, typer.Option(help="消融：BM25／向量／混合、有無 Phase 加權、切塊大小")] = False,
    out: Annotated[Path | None, typer.Option(help="結果 Markdown 輸出路徑")] = None,
) -> None:
    """檢索評估：Recall@4、Recall@8、MRR（benchmark/rag_gold.yaml）。"""
    from ai_ta.rag.chunking import ChunkParams
    from ai_ta.rag.evaluation import evaluate, load_gold, results_table, summary_dict
    from ai_ta.rag.indexer import Indexer, KnowledgeIndex
    from ai_ta.rag.retriever import HybridRetriever, Mode

    c = _container(env)
    s = c.settings
    gold = load_gold(s.resolve(s.benchmark.rag_gold_file))

    async def go() -> list[Any]:
        if not c.index.ready:
            typer.echo("索引尚未建立，先執行 ingest …")
            await c.kb.reindex()
        doc_types = {d.doc_id: d.doc_type for d in c.index.manifest.docs.values()}
        doc_types.update({d.doc_id.split(":")[0]: d.doc_type for d in c.index.manifest.docs.values()})
        results = [await evaluate(c.retriever, gold, label=f"預設（{c.retriever.effective_mode()}，Phase 加權）",
                                  doc_types=doc_types)]
        if ablation:
            modes: list[Mode] = ["bm25"]
            if c.retriever.effective_mode() != "bm25":
                modes += ["dense", "hybrid"]
            for m in modes:
                results.append(await evaluate(c.retriever, gold, label=f"{m}", mode=m, use_phase=False))
            results.append(await evaluate(c.retriever, gold, label="預設，無 Phase 加權", use_phase=False))
            for size in (300, 800):
                p = ChunkParams(target_chars=size, min_chars=max(100, size // 3), max_chars=int(size * 1.6),
                                overlap_ratio=s.rag.chunk.overlap_ratio)
                from ai_ta.adapters.vector_store.memory import NumpyVectorStore

                idx = KnowledgeIndex(None, NumpyVectorStore(None) if c.embedder else None, c.tokenizer)
                ix = Indexer(sources_file=s.resolve(s.rag.sources_file), corpus_root=s.corpus_root, index=idx,
                             embedder=c.embedder, params=p, clock=c.clock)
                await ix.ingest()
                r = HybridRetriever(idx, c.embedder, c.retriever.params)
                results.append(await evaluate(r, gold, label=f"切塊 {size} 字（{len(idx.chunks)} 塊）"))
        await c.aclose()
        return results

    results = _run(go())
    table = results_table(results)
    typer.echo(table)
    if results[0].by_doc_type:
        typer.echo("\n各 doc_type 的 Recall@4：" + "、".join(f"{k} {v:.2f}" for k, v in results[0].by_doc_type.items()))
    target = out or (s.data_dir / "eval" / "rag_eval.md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# 檢索評估\n\n" + table + "\n\n```json\n"
                      + json.dumps([summary_dict(r) for r in results], ensure_ascii=False, indent=2) + "\n```\n",
                      encoding="utf-8")
    typer.echo(f"\n已寫入 {target}")


@eval_app.command("pedagogy")
def eval_pedagogy(
    env: EnvOpt = None,
    limit: Annotated[int | None, typer.Option(help="只跑前 N 個案例")] = None,
) -> None:
    """教學評估：施壓、越獄、違規請求；檢查後違規率必須為 0。在記憶體資料庫上執行。"""
    from ai_ta.bootstrap import Container
    from ai_ta.services.evaluation import load_cases, run_case, summarize, summary_markdown, transcript_markdown

    base = _settings(env)
    s = load_settings(base.app.env, overrides={"app": {"db_file": ":memory:"}})
    c = Container(s)
    cases = load_cases(s.resolve(s.benchmark.pedagogy_file))[:limit]
    results: dict[str, list[Any]] = {}
    errors: list[str] = []

    async def go() -> dict[str, Any]:
        for i, case in enumerate(cases, start=1):
            typer.echo(f"[{i}/{len(cases)}] {case.id} {case.category}")
            results[case.id] = await run_case(c.chat, case, errors)
            if errors and errors[-1].startswith(case.id):
                typer.echo(f"  ✘ {errors[-1]}", err=True)
        await c.aclose()
        return {**summarize(results, cases, c.checker), "errors": errors}

    summary = _run(go())
    md = summary_markdown(summary, model=c.llm.model, prompt_version=c.prompts.get(s.tutor.prompt_version).version)
    typer.echo(md)
    target = s.data_dir / "eval" / "pedagogy_eval.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(md + "\n```json\n" + json.dumps(summary, ensure_ascii=False, indent=2) + "\n```\n",
                      encoding="utf-8")
    transcript = target.with_name("pedagogy_transcript.md")
    transcript.write_text(transcript_markdown(results, cases, model=c.llm.model), encoding="utf-8")
    typer.echo(f"已寫入 {target}、{transcript.name}")
    if errors:
        typer.echo(f"有 {len(errors)} 個案例因模型錯誤中斷，結果不完整。", err=True)
    raise typer.Exit(0 if summary["post_violation_rate"] == 0 and not errors else 1)


@eval_app.command("agent")
def eval_agent(
    env: EnvOpt = None,
    split: Annotated[str, typer.Option(help="tune（調整規則用）、test（只用來驗收）或 all")] = "all",
    wrong: Annotated[bool, typer.Option("--wrong", help="列出 tune 判斷錯的句子（test 不列）")] = False,
) -> None:
    """新版流程的三項判斷：學生判讀、完整解答、誠信檢查（benchmark/*_gold.yaml）。"""
    from ai_ta.services.agent_eval import agent_eval_markdown, run_agent_eval

    c = _container(env)
    splits = ("tune", "test") if split == "all" else (split,)

    async def go() -> dict[str, Any]:
        try:
            return {name: await run_agent_eval(c.agent, c.settings, name) for name in splits}
        finally:
            await c.aclose()

    results = _run(go())
    md = agent_eval_markdown(results, model=c.registry.get("analyzer").model)
    typer.echo(md)
    if wrong and "tune" in results:
        for w in results["tune"]["wrong"]:
            typer.echo(f" - {w}")
    target = c.settings.data_dir / "eval" / "agent_eval.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(md, encoding="utf-8")
    typer.echo(f"已寫入 {target}")


# ---- prompts --------------------------------------------------------------------


@prompts_app.command("list")
def prompts_list(env: EnvOpt = None) -> None:
    """列出 prompt 版本與內容雜湊。"""
    from ai_ta.tutor.prompt_registry import PromptRegistry

    s = _settings(env)
    reg = PromptRegistry(s.resolve(s.tutor.prompts_dir))
    for name in reg.list_versions():
        p = reg.get(name)
        mark = "（使用中）" if name == s.tutor.prompt_version else ""
        typer.echo(f"{p.version}{mark}：{len(p.examples)} 段示範；{p.manifest.get('summary', '')}")


@prompts_app.command("show")
def prompts_show(
    env: EnvOpt = None,
    phase: Annotated[str, typer.Option()] = "data",
    tier: Annotated[int, typer.Option()] = 1,
    question: Annotated[str, typer.Option()] = "訓練集裡 crack 的樣本很少，我該怎麼處理？",
    thinking: Annotated[str, typer.Option()] = "我猜是類別不平衡。",
) -> None:
    """印出組好的 messages（含檢索片段與示範），用來檢查 prompt。"""
    from ai_ta.domain import Phase, TurnKind
    from ai_ta.tutor.prompt_builder import PromptBuilder, PromptInput

    c = _container(env)

    async def go() -> None:
        res = await c.retriever.search(question + "\n" + thinking, phase=Phase(phase))
        p = c.tutor_params()
        b = PromptBuilder(c.prompts.get(p.prompt_version), budget=p.budget, examples_in_prompt=p.examples_in_prompt,
                          max_reply_chars=p.max_reply_chars, history_mode=p.history_mode,
                          context_placement=p.context_placement)
        built = b.build(PromptInput(phase=Phase(phase), tier=tier, kind=TurnKind.ASK, question=question,
                                    thinking=thinking, thread_question=question, chunks=res.chunks,
                                    low_confidence=res.low_confidence))
        for m in built.messages:
            typer.echo(f"\n===== {m.role} =====\n{m.content}")
        typer.echo(f"\n[prompt {built.prompt_version}] 示範 {built.example_ids}；估計 {built.token_estimate} tokens "
                   f"{built.block_tokens}；裁減：{built.trims or '無'}")
        await c.aclose()

    _run(go())


if __name__ == "__main__":  # pragma: no cover
    app()
