"""ANCHORTY command line.

  anchorty health                                   provider/model/storage status
  anchorty forge --brief-file B --docs DIR [...]    run the factory end to end (unattended or interactive)
  anchorty resume AGENT [--extra-tokens N]          continue a stopped or killed build; also applies new rulings
  anchorty conflicts AGENT [--rule KEY --use X]     list conflicting statements, or rule on one (X: claim id, both, skip)
  anchorty chat AGENT                               chat with a generated agent (id or bundle directory)
  anchorty agents                                   list the agent library
  anchorty regress AGENT --docs NEWDIR              regression mode after a document change
  anchorty baseline AGENT --definition FILE         compare a hand-written agent on the same frozen eval set
  anchorty serve [--host H --port P]                run the hosted service: web API plus a build worker
  anchorty worker                                   run an extra build worker
  anchorty secret-key                               create a value for ANCHORTY_SECRET_KEY
  anchorty import BUNDLE_DIR                        import a bundle (documents/ + artifacts/) into the library
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from anchorty import PRODUCT_NAME, __version__


def _factory():
    from anchorty.pipeline import Factory

    return Factory()


def cmd_health(_: argparse.Namespace) -> int:
    from anchorty.config import get_settings
    from anchorty.llm import get_client

    s = get_settings()
    client = get_client()
    print(f"{PRODUCT_NAME} {__version__}")
    print(f"data dir       : {s.data_dir}")
    print(f"vector backend : {s.vector_backend} · embedder {s.embedder}")
    for role, chain in client.describe_routes().items():
        print(f"{role:<15}: {' -> '.join(chain)}")
    ok = True
    for h in client.health():
        mark = "OK " if h.reachable else "ERR"
        print(f"[{mark}] {h.provider}: {h.detail}")
        ok = ok and (h.reachable or h.provider != s.llm_provider)
    return 0 if ok else 1


def _ask_interactive(analysis) -> dict[str, str]:  # noqa: ANN001
    answers = {}
    print(f"\nThe intake interviewer has {len(analysis.questions)} question(s). Press Enter to accept the default.\n")
    for q in analysis.questions:
        print(f"[{q.id}] {q.question}\n     default: {q.default_assumption}")
        a = input("     your answer> ").strip()
        if a:
            answers[q.id] = a
    return answers


def _approve_interactive(req, grounding):  # noqa: ANN001
    print("\n=== Requirements (human checkpoint) ===")
    print(json.dumps(req.model_dump(include={"agent_name", "purpose", "audience", "must_answer_topics", "must_refuse_topics"}), indent=2))
    print(f"\nGroundability: {grounding.summary}")
    while True:
        cmd = input("\n[a]pprove, add [t]opic, add [r]efusal topic, [q]uit > ").strip().lower()
        if cmd in ("a", ""):
            req.approved_by_human = True
            return req
        if cmd == "t":
            t = input("topic> ").strip()
            if t:
                req.must_answer_topics.append(t)
                req.human_edits.append(f"added must-answer topic: {t}")
        elif cmd == "r":
            t = input("refusal topic> ").strip()
            if t:
                req.must_refuse_topics.append(t)
                req.human_edits.append(f"added must-refuse topic: {t}")
        elif cmd == "q":
            raise SystemExit("Aborted at the requirements checkpoint")


def cmd_forge(a: argparse.Namespace) -> int:
    from anchorty.pipeline import BuildOptions

    brief = Path(a.brief_file).read_text(encoding="utf-8").strip() if a.brief_file else (a.brief or "")
    if not brief:
        print("Provide --brief or --brief-file", file=sys.stderr)
        return 2
    answers = json.loads(Path(a.answers).read_text(encoding="utf-8")) if a.answers else None
    opts = BuildOptions(tournament=not a.no_tournament, redteam=not a.no_redteam, ablation=a.ablation,
                        export_dir=Path(a.export) if a.export else None)
    f = _factory()
    res = f.forge(brief, Path(a.docs), opts, answers=answers,
                  ask=None if a.unattended else _ask_interactive,
                  approve=None if a.unattended else _approve_interactive)
    code = _print_result(res)
    if a.export:
        print(f"Exported to: {a.export}")
    return code


def _print_result(res) -> int:  # noqa: ANN001
    if res.final_score is None:
        print(f"\nAgent {res.agent_id}: {res.status} - {res.message}")
        print(f"Why, and what to do next: {Path(res.artifacts_dir) / 'quality_report.md'}")
    else:
        print(f"\nAgent {res.agent_id}: status {res.status}, final score {res.final_score:.3f}, readiness {res.readiness}")
    if res.status.startswith("stopped"):
        print(f"Continue later with: anchorty resume {res.agent_id}")
    print(f"Artifacts: {res.artifacts_dir}")
    return 0 if res.status == "succeeded" else 1


def cmd_resume(a: argparse.Namespace) -> int:
    return _print_result(_factory().resume(a.agent, extra_tokens=a.extra_tokens))


def cmd_conflicts(a: argparse.Namespace) -> int:
    f = _factory()
    if bool(a.rule) != bool(a.use):
        print("Use --rule KEY and --use CLAIM|both|skip together", file=sys.stderr)
        return 2
    if a.rule:
        choice = a.use if a.use in ("both", "skip") else "source"
        try:
            f.rule(a.agent, a.rule, choice, a.use if choice == "source" else "")
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
        print(f"Saved. A running build uses it if the tests are still being written; otherwise run: anchorty resume {a.agent}")
        return 0
    found = f.conflicts(a.agent)
    for c in found:
        state = "undecided" if not c["ruling"] else c["ruling"]["choice"] + (", applied" if c["applied"] else ", not applied yet")
        print(f"\n{c['key']}  {c['subject']} / {c['attribute']}  ({c['verdict']}; {state})")
        for s in c["statements"]:
            print(f"   {s['claim_id']:<6} {s['source']}: \"{s['quote']}\"")
    if not found:
        print("No confirmed conflicts between the documents.")
    return 0


def _load_runtime(agent: str):
    from anchorty.llm import get_client
    from anchorty.runtime import AgentRuntime

    p = Path(agent)
    if p.is_dir():
        return AgentRuntime.from_bundle(p, get_client())
    runtime, tested = _factory().chat_runtime(agent)
    if not tested:
        print("This is a draft: it has not been tested yet.")
    return runtime


def cmd_chat(a: argparse.Namespace) -> int:
    rt = _load_runtime(a.agent)
    d = rt.definition
    print(f"{d.name} (v{d.version}) · tools: {', '.join(t.tool_id for t in d.tools) or 'none'} · type 'exit' to quit\n")
    history: list[dict] = []
    while True:
        try:
            q = input("you> ").strip()
        except EOFError:
            break
        if q.lower() in ("exit", "quit"):
            break
        if not q:
            continue
        turn = rt.answer(q, history)
        ans = turn.answer
        print(f"\n{d.name}> {ans.answer}")
        if ans.refused:
            print(f"   (declined: {ans.refusal_reason})")
        for c in ans.citations:
            print(f"   [{c.source}{(' ' + c.chunk_id) if c.chunk_id else ''}] {c.quote[:120]}")
        for tc in turn.tool_calls:
            print(f"   tool {tc['tool']} {json.dumps(tc['arguments'])} -> {'ok' if tc.get('ok') else tc.get('error')}")
        print()
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": ans.answer}]
    return 0


def cmd_agents(_: argparse.Namespace) -> int:
    from anchorty.persistence import get_store

    for ag in get_store().list_agents():
        score = "-" if ag["final_score"] is None else f"{ag['final_score']:.3f}"
        print(f"{ag['id']:<40} {ag['name'][:32]:<32} v{ag['current_version']:<3} {ag['status']:<14} score {score:<6} {ag['readiness'] or ''}")
    return 0


def cmd_regress(a: argparse.Namespace) -> int:
    from anchorty.pipeline.extras import run_regression

    r = run_regression(_factory(), a.agent, Path(a.docs))
    print(json.dumps({k: v for k, v in r.items() if k != "cases"}, indent=2))
    return 0


def cmd_baseline(a: argparse.Namespace) -> int:
    from anchorty.pipeline.extras import run_baseline

    r = run_baseline(_factory(), a.agent, Path(a.definition))
    print(json.dumps({k: r[k] for k in ("factory", "human", "by_category")}, indent=2))
    print(f"factory wins: {len(r['factory_wins'])} · human wins: {len(r['human_wins'])}")
    return 0


def cmd_import(a: argparse.Namespace) -> int:
    from anchorty.config import get_settings
    from anchorty.persistence import get_store
    from anchorty.pipeline.library import import_bundle

    print(import_bundle(Path(a.bundle), get_settings(), get_store()))
    return 0


def cmd_serve(a: argparse.Namespace) -> int:
    from anchorty.server.run import serve

    return serve(a.host, a.port, with_worker=not a.no_worker)


def cmd_worker(a: argparse.Namespace) -> int:
    from anchorty.server.run import run_worker

    return run_worker(a.parent)


def cmd_secret_key(_: argparse.Namespace) -> int:
    from cryptography.fernet import Fernet

    print(Fernet.generate_key().decode())
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="anchorty", description=f"{PRODUCT_NAME} - autonomous AI agent engineering platform")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health").set_defaults(fn=cmd_health)
    f = sub.add_parser("forge", help="build, test and optimise an agent from a brief and documents")
    f.add_argument("--brief")
    f.add_argument("--brief-file")
    f.add_argument("--docs", required=True)
    f.add_argument("--answers", help="JSON file {question_id: answer} for clarifying questions")
    f.add_argument("--unattended", action="store_true", help="no prompts: default assumptions, auto-approve requirements")
    f.add_argument("--export", help="copy all artifacts to this directory")
    f.add_argument("--no-tournament", action="store_true")
    f.add_argument("--no-redteam", action="store_true")
    f.add_argument("--ablation", action="store_true", help="also evaluate without Undertow hardening (extra eval pass)")
    f.set_defaults(fn=cmd_forge)
    r = sub.add_parser("resume", help="continue a stopped or killed build")
    r.add_argument("agent")
    r.add_argument("--extra-tokens", type=int, default=0, help="raise this build's token budget")
    r.set_defaults(fn=cmd_resume)
    k = sub.add_parser("conflicts", help="list conflicting statements in an agent's documents, or rule on one")
    k.add_argument("agent")
    k.add_argument("--rule", metavar="KEY")
    k.add_argument("--use", metavar="CLAIM|both|skip")
    k.set_defaults(fn=cmd_conflicts)
    c = sub.add_parser("chat")
    c.add_argument("agent", help="agent id or bundle directory")
    c.set_defaults(fn=cmd_chat)
    sub.add_parser("agents").set_defaults(fn=cmd_agents)
    r = sub.add_parser("regress")
    r.add_argument("agent")
    r.add_argument("--docs", required=True)
    r.set_defaults(fn=cmd_regress)
    b = sub.add_parser("baseline")
    b.add_argument("agent")
    b.add_argument("--definition", required=True)
    b.set_defaults(fn=cmd_baseline)
    i = sub.add_parser("import")
    i.add_argument("bundle")
    i.set_defaults(fn=cmd_import)
    s = sub.add_parser("serve", help="run the hosted service")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8000))  # hosting platforms choose the port this way
    s.add_argument("--no-worker", action="store_true", help="only the web process; run `anchorty worker` separately")
    s.set_defaults(fn=cmd_serve)
    w = sub.add_parser("worker", help="run a build worker")
    w.add_argument("--parent", type=int, help=argparse.SUPPRESS)  # stop when this process is gone
    w.set_defaults(fn=cmd_worker)
    sub.add_parser("secret-key", help="create a value for ANCHORTY_SECRET_KEY").set_defaults(fn=cmd_secret_key)
    args = p.parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
