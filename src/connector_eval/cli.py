"""Command-line entry point: `connector-eval run | run-all | report`.

Examples:
    connector-eval run --api mock_billing --model groq:llama-3.3-70b-versatile
    connector-eval run --api mock_billing --model openai:gpt-4o-mini --context-mode few_shot \\
        --repeat 3
    connector-eval run-all --experiments experiments.yaml
    connector-eval report
"""

from __future__ import annotations

import importlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml

from connector_eval.models import CachedModel, ModelAdapter, get_adapter, parse_model_spec
from connector_eval.models.cache import DEFAULT_CACHE_DIR
from connector_eval.pipeline import CONTEXT_MODES, MissingSecretError, TrialSettings, run_trial
from connector_eval.pipeline.trial import DEFAULT_RUNS_DIR
from connector_eval.results import DEFAULT_DB_PATH, AttemptRow, ResultsStore
from connector_eval.types import REPO_ROOT, ApiConfig, load_all_configs

app = typer.Typer(help="Evaluate LLM-generated Airbyte connectors.", no_args_is_help=True)

APIS_DIR = REPO_ROOT / "apis"
DEFAULT_EXPERIMENTS = REPO_ROOT / "experiments.yaml"
DEFAULT_REPORT_DIR = REPO_ROOT / "report"

# Options shared by several commands.
ResultsOpt = Annotated[Path, typer.Option(help="DuckDB results file")]
RunsDirOpt = Annotated[Path, typer.Option(help="Folder for per-run artifacts")]
CacheOpt = Annotated[bool, typer.Option(help="Reuse cached LLM responses")]


def new_run_id() -> str:
    return datetime.now(UTC).strftime("run_%Y%m%dT%H%M%SZ")


def load_api(name: str) -> ApiConfig:
    path = APIS_DIR / f"{name}.yaml"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in APIS_DIR.glob("*.yaml")))
        raise typer.BadParameter(f"no config apis/{name}.yaml (known: {known})")
    return ApiConfig.load(path)


def build_adapter(
    model_spec: str, repeat_index: int, use_cache: bool, prices: dict | None = None
) -> tuple[str, ModelAdapter]:
    """Return (model_id, adapter), wrapped in the response cache unless disabled."""
    provider, model_id = parse_model_spec(model_spec)
    adapter: ModelAdapter = get_adapter(provider, prices)
    if use_cache:
        adapter = CachedModel(adapter, repeat_index, DEFAULT_CACHE_DIR)
    return model_id, adapter


def _summary(rows: list[AttemptRow]) -> str:
    if not rows:
        return "no attempts"
    last = rows[-1]
    level = "unscored" if last.level_reached is None else f"level {last.level_reached}"
    error = f" | {last.error_message.splitlines()[0][:120]}" if last.error_message else ""
    return (
        f"{last.trial_id}: {len(rows)} attempt(s), {level}, "
        f"{last.records_returned} records, {last.pages_fetched} requests{error}"
    )


def _run_one(
    cfg: ApiConfig,
    model_spec: str,
    context_mode: str,
    repeat_index: int,
    run_id: str,
    store: ResultsStore,
    runs_dir: Path,
    use_cache: bool,
    prices: dict | None = None,
) -> list[AttemptRow]:
    model_id, adapter = build_adapter(model_spec, repeat_index, use_cache, prices)
    settings = TrialSettings(
        run_id=run_id, context_mode=context_mode, repeat_index=repeat_index, runs_dir=runs_dir
    )
    return run_trial(cfg, model_id, adapter, settings, store=store)


@app.command()
def run(
    api: Annotated[str, typer.Option(help="Target name, i.e. apis/<name>.yaml")],
    model: Annotated[
        str, typer.Option(help="<provider>:<model_id>, e.g. groq:llama-3.3-70b-versatile")
    ],
    context_mode: Annotated[str, typer.Option(help="zero_shot or few_shot")] = "zero_shot",
    repeat: Annotated[int, typer.Option(min=1, help="How many independent repeats")] = 1,
    results: ResultsOpt = DEFAULT_DB_PATH,
    runs_dir: RunsDirOpt = DEFAULT_RUNS_DIR,
    cache: CacheOpt = True,
) -> None:
    """Run trials for one target and one model."""
    if context_mode not in CONTEXT_MODES:
        raise typer.BadParameter(f"--context-mode must be one of {CONTEXT_MODES}")
    cfg = load_api(api)
    store = ResultsStore(results)
    run_id = new_run_id()
    typer.echo(f"run_id {run_id}")
    prices = _prices_from_experiments(model)
    for repeat_index in range(repeat):
        try:
            rows = _run_one(
                cfg, model, context_mode, repeat_index, run_id, store, runs_dir, cache, prices
            )
        except MissingSecretError as exc:
            raise typer.Exit(code=_fail(str(exc))) from exc
        typer.echo(_summary(rows))


def _model_prices(entry: dict[str, Any]) -> dict | None:
    """{model_id: (in, out)} from one experiments.yaml model entry, or None."""
    price = entry.get("price_per_million")
    return {parse_model_spec(entry["name"])[1]: tuple(price)} if price else None


def _prices_from_experiments(model_spec: str) -> dict | None:
    """List price for a model if experiments.yaml names it, so `run` logs cost like `run-all`."""
    if not DEFAULT_EXPERIMENTS.exists():
        return None
    for entry in yaml.safe_load(DEFAULT_EXPERIMENTS.read_text()).get("models", []):
        if entry.get("name") == model_spec:
            return _model_prices(entry)
    return None


def _fail(message: str) -> int:
    typer.secho(message, fg=typer.colors.RED, err=True)
    return 1


def load_experiments(path: Path) -> dict[str, Any]:
    """Read experiments.yaml and expand `apis: all` into the list of target names."""
    raw = yaml.safe_load(Path(path).read_text())
    apis = raw.get("apis", "all")
    if apis == "all":
        apis = [cfg.name for cfg in load_all_configs(APIS_DIR)]
    return {
        "models": raw["models"],
        "context_modes": raw.get("context_modes", list(CONTEXT_MODES)),
        "repeats": int(raw.get("repeats", 3)),
        "apis": list(apis),
    }


@app.command("run-all")
def run_all(
    experiments: Annotated[Path, typer.Option(help="Experiment matrix YAML")] = (
        DEFAULT_EXPERIMENTS
    ),
    results: ResultsOpt = DEFAULT_DB_PATH,
    runs_dir: RunsDirOpt = DEFAULT_RUNS_DIR,
    cache: CacheOpt = True,
) -> None:
    """Run the full matrix: every model x context mode x repeat x target."""
    plan = load_experiments(experiments)
    store = ResultsStore(results)
    run_id = new_run_id()
    total = len(plan["apis"]) * len(plan["models"]) * len(plan["context_modes"]) * plan["repeats"]
    typer.echo(f"run_id {run_id}: {total} trials")
    failures = 0
    for api_name in plan["apis"]:
        cfg = load_api(api_name)
        for entry in plan["models"]:
            spec = entry["name"]
            prices = _model_prices(entry)
            for context_mode in plan["context_modes"]:
                for repeat_index in range(plan["repeats"]):
                    try:
                        rows = _run_one(
                            cfg,
                            spec,
                            context_mode,
                            repeat_index,
                            run_id,
                            store,
                            runs_dir,
                            cache,
                            prices,
                        )
                        typer.echo(_summary(rows))
                    except MissingSecretError as exc:
                        failures += 1
                        typer.secho(f"skip {api_name}: {exc}", fg=typer.colors.YELLOW)
                        break
                    except Exception as exc:  # keep going; one broken trial shouldn't stop 180
                        failures += 1
                        typer.secho(
                            f"trial crashed ({api_name}, {spec}, {context_mode}, "
                            f"r{repeat_index}): {exc!r}",
                            fg=typer.colors.RED,
                        )
    typer.echo(f"done; {failures} trial(s) skipped or crashed")


@app.command()
def report(
    results: ResultsOpt = DEFAULT_DB_PATH,
    out_dir: Annotated[
        Path, typer.Option(help="Where charts and findings go")
    ] = DEFAULT_REPORT_DIR,
) -> None:
    """Build static charts and the findings report from results.duckdb."""
    try:
        module = importlib.import_module("connector_eval.report")
    except ImportError as exc:
        raise typer.Exit(code=_fail("connector_eval.report is not available yet")) from exc
    build = getattr(module, "build_report", None) or getattr(module, "main", None)
    if build is None:
        raise typer.Exit(code=_fail("connector_eval.report has no build_report() or main()"))
    build(results, out_dir)


if __name__ == "__main__":
    app()
