"""Run an Airbyte low-code manifest with the pinned CDK and collect a RunResult.

Week-1 spike version (verified against PokeAPI with airbyte-cdk 7.49.0). The pipeline agent
hardens it: page/time caps, page counting, raw response capture, error classification.
"""

from __future__ import annotations

import time
from typing import Any

from airbyte_cdk.models import (
    ConfiguredAirbyteCatalog,
    ConfiguredAirbyteStream,
    DestinationSyncMode,
    SyncMode,
)
from airbyte_cdk.sources.declarative.concurrent_declarative_source import (
    ConcurrentDeclarativeSource,
)
from airbyte_cdk.test.entrypoint_wrapper import discover, read

from connector_eval.types import RunResult


def run_manifest(manifest: dict[str, Any], config: dict[str, Any]) -> RunResult:
    start = time.time()
    full_config = {**config, "__injected_declarative_manifest": manifest}
    try:
        source = ConcurrentDeclarativeSource(
            source_config=manifest, config=full_config, catalog=None, state=None
        )
    except Exception as exc:  # schema validation / model construction errors
        return RunResult([], [], 0, False, False, time.time() - start, validation_error=str(exc))

    streams = discover(source, full_config).catalog.catalog.streams
    catalog = ConfiguredAirbyteCatalog(
        streams=[
            ConfiguredAirbyteStream(
                stream=s,
                sync_mode=SyncMode.full_refresh,
                destination_sync_mode=DestinationSyncMode.overwrite,
            )
            for s in streams
        ]
    )
    output = read(source, full_config, catalog)
    return RunResult(
        records=[m.record.data for m in output.records],
        error_messages=[m.trace.error.message for m in output.errors],
        pages_fetched=0,
        hit_page_cap=False,
        hit_time_cap=False,
        wall_seconds=time.time() - start,
    )
