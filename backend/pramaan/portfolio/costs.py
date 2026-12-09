"""Indian equity transaction-cost model for realistic rebalance turnover accounting."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class TransactionCostModel(BaseModel):
    """Explicit basis-point cost schedule for Indian cash equities (delivery)."""

    model_config = ConfigDict(frozen=True)

    stt_bps: float = Field(default=10.0, ge=0.0)
    exchange_sebi_bps: float = Field(default=1.2, ge=0.0)
    stamp_duty_bps: float = Field(default=1.5, ge=0.0)
    brokerage_bps: float = Field(default=2.5, ge=0.0)
    slippage_bps: float = Field(default=5.0, ge=0.0)

    @property
    def total_one_way_bps(self) -> float:
        return (
            self.stt_bps
            + self.exchange_sebi_bps
            + self.stamp_duty_bps
            + self.brokerage_bps
            + self.slippage_bps
        )

    def compute_cost_fraction(self, one_way_turnover_fraction: float) -> float:
        """Return portfolio NAV fraction lost to transaction costs for given one-way turnover."""
        if one_way_turnover_fraction < 0:
            raise ValueError("Turnover fraction must be non-negative.")
        return one_way_turnover_fraction * (self.total_one_way_bps / 10_000.0)

    def compute_cost_inr(self, traded_notional_inr: float) -> float:
        """Return transaction cost in INR for a given traded notional."""
        if traded_notional_inr < 0:
            raise ValueError("Traded notional must be non-negative.")
        return traded_notional_inr * (self.total_one_way_bps / 10_000.0)
