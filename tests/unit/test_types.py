from connector_eval.types import REPO_ROOT, ApiConfig


def test_example_config_loads():
    cfg = ApiConfig.load(REPO_ROOT / "apis" / "mock_billing.yaml")
    assert cfg.expected.pagination_style == "cursor"
    assert cfg.page_size == 5
