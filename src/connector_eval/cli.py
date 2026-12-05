"""Command-line entry point: `connector-eval run|run-all|report`."""

import typer

app = typer.Typer(help="Evaluate LLM-generated Airbyte connectors.")


@app.command()
def run(api: str, model: str, context_mode: str = "zero_shot", repeat: int = 0) -> None:
    """Run one trial."""
    raise NotImplementedError


@app.command("run-all")
def run_all() -> None:
    """Run every configured trial."""
    raise NotImplementedError


@app.command()
def report() -> None:
    """Build static charts and the findings report from results.duckdb."""
    raise NotImplementedError


if __name__ == "__main__":
    app()
