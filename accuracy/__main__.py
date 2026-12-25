"""python -m accuracy: ask a model about every test passage, then score its answers.

This calls the configured model, which costs money for a hosted one. It is run by hand, never in CI.
"""
import argparse
import datetime
import json
import sys
import time
from pathlib import Path

from accuracy.passages import SETS, Passage, sample
from accuracy.scoring import report, score
from fallacy_detector import __version__
from fallacy_detector.adapters.llm.base import LLMAdapter, SetupError
from fallacy_detector.cli import build_llm, default_config_path, load_config

GIVE_UP_AFTER = 3  # failed requests in a row: the setup is wrong, or the service is down


def check(llm: LLMAdapter, passage: Passage) -> dict:
    """Run one passage through the same code as `--source text`, and keep the raw reply."""
    replies = []
    ask = llm.ask

    def recording(prompt):
        replies.append(ask(prompt))
        return replies[-1]

    llm.ask = recording
    try:
        batch = llm.classify_all(passage.text)
    finally:
        del llm.ask
    failed = None
    if batch.failed:
        failed = "unreadable" if replies else "request"
    warnings = " ".join(w.message for w in batch.warnings)
    return {
        "id": passage.id,
        "failed": failed,
        "error": batch.failed[0].message if failed else None,
        "flags": [] if failed else [f.as_dict() for f in batch.results],
        "dropped": "dropped" in warnings,
        "cut_off": "cut off" in warnings,
        "reply": replies[0].text if replies else None,
    }


def read(path: Path) -> tuple[dict, dict[str, dict]]:
    """The run's description and its results by passage."""
    head, *rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return head, {r["id"]: r for r in rows}


def run(llm: LLMAdapter, passages: list[Passage], path: Path, head: dict) -> None:
    """Add a line to the file for every passage it doesn't have yet, so a stopped run can go on."""
    done = {}
    if path.exists():
        old, done = read(path)
        changed = [k for k in ("provider", "model", "set", "version") if old[k] != head[k]]
        if changed:
            raise SystemExit(f"{path} is from another run (different {', '.join(changed)}). Give another --out.")
        done = {i: r for i, r in done.items() if r["failed"] != "request"}  # those are tried again
        head = old
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for line in (head, *done.values()):
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        f.flush()
        todo = [p for p in passages if p.id not in done]
        failures = 0
        for number, passage in enumerate(todo, 1):
            started = time.monotonic()
            result = check(llm, passage)
            result["seconds"] = round(time.monotonic() - started, 1)
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
            f.flush()
            names = ", ".join(x["fallacy"] for x in result["flags"]) or "nothing"
            print(f"{number}/{len(todo)} {passage.id}: {result['error'] or names} ({result['seconds']} s)", file=sys.stderr)
            failures = failures + 1 if result["failed"] == "request" else 0
            if failures == GIVE_UP_AFTER:
                raise SystemExit(f"Stopped after {failures} failed requests in a row: {result['error']}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m accuracy", description="Test how well a model finds fallacies")
    parser.add_argument("--config", default=default_config_path(), help="config file, as for fallacy-detector")
    parser.add_argument("--llm", help="LLM profile to test, e.g. anthropic or ollama (default: the config's)")
    parser.add_argument("--model", help="model to test instead of the profile's")
    parser.add_argument("--set", choices=SETS, default="own", help="own: the passages in this repo. mafalda: downloaded")
    parser.add_argument("--sample", type=int, help="use only this many passages; always the same ones")
    parser.add_argument("--out", type=Path, help="results file; a run that was stopped goes on from it")
    parser.add_argument("--score", type=Path, metavar="FILE", help="only score this results file; no model is called")
    args = parser.parse_args(argv)

    if args.score:
        head, results = read(args.score)
        passages = SETS[head["set"]]()
    else:
        config = load_config(args.config).get("llm", {})
        provider = args.llm or config.get("default", "ollama")
        profile = dict(config.get(provider, {}))
        if args.model:
            profile["model"] = args.model
        passages = sample(SETS[args.set](), args.sample)
        head = {"provider": provider, "model": profile.get("model"), "set": args.set, "version": __version__,
                "date": datetime.date.today().isoformat()}
        name = f"{args.set}-{provider}-{profile.get('model')}".replace("/", "-").replace(":", "-")
        path = args.out or Path(__file__).parent / "results" / f"{name}.jsonl"
        try:
            run(build_llm(provider, profile), passages, path, head)
        except SetupError as e:
            raise SystemExit(f"Error: {e}")
        print(f"Saved in {path}", file=sys.stderr)
        head, results = read(path)
    s = score(passages, results)
    print(f"{head['provider']} {head['model']}, set: {head['set']}, {s.passages} passages, "
          f"{head['date']}, fallacy-detector {head['version']}\n")
    print(report(s))


if __name__ == "__main__":
    main()
