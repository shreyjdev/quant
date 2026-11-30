"""Load and validate the portfolio configuration.

All tunable numbers live in ``config/portfolio.yaml``. Code reads them through
:class:`PortfolioConfig` so that a typo or an inconsistent limit fails loudly at startup
instead of silently changing risk.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

Fraction = Annotated[float, Field(ge=0.0, le=1.0)]

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_DIR = REPO_ROOT / "config"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EquitySleeve(_Strict):
    max_fraction: Fraction
    max_mtf_leverage: float = Field(ge=1.0, le=5.0)


class OptionsSleeve(_Strict):
    max_fraction: Fraction


class Sleeves(_Strict):
    equity: EquitySleeve
    options: OptionsSleeve


class Limits(_Strict):
    max_loss_per_trade: Fraction
    max_options_premium_at_risk: Fraction
    max_net_nifty_beta: float = Field(ge=0.0, le=3.0)
    max_single_stock: Fraction
    max_single_sector: Fraction
    max_stress_loss: Fraction
    drawdown_halve_risk_at: Fraction
    drawdown_stop_new_trades_at: Fraction

    @model_validator(mode="after")
    def _ordered(self) -> Limits:
        if self.drawdown_halve_risk_at >= self.drawdown_stop_new_trades_at:
            raise ValueError("drawdown_halve_risk_at must be below drawdown_stop_new_trades_at")
        if self.max_single_stock > self.max_single_sector:
            raise ValueError("max_single_stock cannot exceed max_single_sector")
        return self


class StressScenario(_Strict):
    name: str
    nifty_return: float | None = None
    vix_change_pts: float | None = None


class Execution(_Strict):
    order_tag_prefix: str = Field(min_length=1, max_length=4, pattern=r"^[A-Za-z0-9]+$")
    default_order_type: str = Field(pattern=r"^(LIMIT|MARKET)$")
    require_approval_per_order: bool
    no_short_leg_into_expiry_day: bool
    no_stock_option_leg_into_expiry: bool

    @model_validator(mode="after")
    def _approval_required(self) -> Execution:
        # Mandate: every live order needs explicit human approval. Changing this needs a
        # deliberate code change and review, not a config edit.
        if not self.require_approval_per_order:
            raise ValueError("require_approval_per_order must be true")
        return self


class Reporting(_Strict):
    benchmark_equity: str
    benchmark_options: str
    report_post_tax: bool


class PortfolioConfig(_Strict):
    portfolio_name: str
    allocated_capital: float = Field(gt=0)
    deployed: bool
    sleeves: Sleeves
    reserve_min_fraction: Fraction
    limits: Limits
    stress_scenarios: list[StressScenario]
    execution: Execution
    reporting: Reporting

    @model_validator(mode="after")
    def _budget_fits(self) -> PortfolioConfig:
        # Sleeves may not be fully used at once, but the reserve must always be honourable.
        if self.reserve_min_fraction > 1.0 - self.sleeves.options.max_fraction:
            raise ValueError("reserve_min_fraction leaves no room for the options sleeve")
        if self.limits.max_options_premium_at_risk > self.sleeves.options.max_fraction:
            raise ValueError("premium at risk cannot exceed the options sleeve")
        return self

    def inr(self, fraction: float) -> float:
        """Convert a fraction of allocated capital to rupees."""
        return fraction * self.allocated_capital


def load_portfolio_config(path: Path | None = None) -> PortfolioConfig:
    path = path or DEFAULT_CONFIG_DIR / "portfolio.yaml"
    with path.open() as f:
        raw = yaml.safe_load(f)
    return PortfolioConfig.model_validate(raw)
