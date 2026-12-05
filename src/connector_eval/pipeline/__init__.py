"""The trial pipeline: ingest -> understand -> generate -> validate -> run -> repair."""

from connector_eval.pipeline.hooks import ScoringHooks
from connector_eval.pipeline.trial import (
    CONTEXT_MODES,
    MAX_ATTEMPTS,
    MissingSecretError,
    TrialSettings,
    make_trial_id,
    run_trial,
    user_config_for,
)

__all__ = [
    "CONTEXT_MODES",
    "MAX_ATTEMPTS",
    "MissingSecretError",
    "ScoringHooks",
    "TrialSettings",
    "make_trial_id",
    "run_trial",
    "user_config_for",
]
