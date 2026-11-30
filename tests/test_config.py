from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from qtf.config import DEFAULT_CONFIG_DIR, PortfolioConfig, load_portfolio_config


def _raw() -> dict:
    return yaml.safe_load((DEFAULT_CONFIG_DIR / "portfolio.yaml").read_text())


def test_repo_config_is_valid() -> None:
    cfg = load_portfolio_config()
    assert cfg.portfolio_name == "QUANT_TRADING"
    assert cfg.inr(cfg.limits.max_loss_per_trade) == pytest.approx(2000)


def test_approval_cannot_be_disabled_by_config() -> None:
    raw = _raw()
    raw["execution"]["require_approval_per_order"] = False
    with pytest.raises(ValidationError, match="require_approval_per_order"):
        PortfolioConfig.model_validate(raw)


def test_unknown_keys_rejected() -> None:
    raw = _raw()
    raw["limits"]["max_los_per_trade"] = 0.5  # typo must not be silently ignored
    with pytest.raises(ValidationError):
        PortfolioConfig.model_validate(raw)


def test_drawdown_thresholds_must_be_ordered() -> None:
    raw = _raw()
    raw["limits"]["drawdown_halve_risk_at"] = 0.2
    with pytest.raises(ValidationError, match="drawdown"):
        PortfolioConfig.model_validate(raw)


def test_load_from_explicit_path(tmp_path: Path) -> None:
    p = tmp_path / "p.yaml"
    p.write_text(yaml.safe_dump(_raw()))
    assert load_portfolio_config(p).allocated_capital == 100000
