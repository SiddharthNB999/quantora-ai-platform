"""Fundamental Analysis Engine.

Computes financial ratios strictly from verified stored filings/fundamental records.
Never fabricates missing accounting lines.
"""

from __future__ import annotations

from typing import Any, Optional


def _div_pct(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or den == 0:
        return None
    return round((num / den) * 100.0, 2)


def _div_ratio(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or den == 0:
        return None
    return round(num / den, 4)


def compute_fundamental_metrics(
    latest: Optional[dict[str, Any]],
    previous: Optional[dict[str, Any]] = None,
    current_price: Optional[float] = None,
) -> dict[str, Any]:
    if not latest:
        return {
            "status": "INSUFFICIENT_DATA",
            "data_kind": "CALCULATED",
            "message": "INSUFFICIENT DATA — no verified fundamental statements stored for this instrument.",
            "metrics": {},
        }

    revenue = latest.get("revenue")
    net_income = latest.get("net_income")
    ebit = latest.get("ebit")
    eps = latest.get("eps")
    total_assets = latest.get("total_assets")
    total_debt = latest.get("total_debt")
    equity = latest.get("shareholders_equity")
    fcf = latest.get("free_cash_flow")
    dps = latest.get("dividend_per_share")
    bvps = latest.get("book_value_per_share")

    rev_growth = None
    earn_growth = None
    if previous:
        prev_rev = previous.get("revenue")
        prev_ni = previous.get("net_income")
        if revenue is not None and prev_rev and prev_rev > 0:
            rev_growth = round(((revenue - prev_rev) / prev_rev) * 100.0, 2)
        if net_income is not None and prev_ni and prev_ni != 0:
            earn_growth = round(((net_income - prev_ni) / abs(prev_ni)) * 100.0, 2)

    capital_employed = None
    if total_assets is not None and total_debt is not None and equity is not None:
        capital_employed = total_debt + equity

    return {
        "status": "READY",
        "data_kind": "CALCULATED",
        "fiscal_period_end": str(latest.get("fiscal_period_end")),
        "provider": latest.get("provider"),
        "source_url": latest.get("source_url"),
        "currency": latest.get("currency"),
        "metrics": {
            "revenue": revenue,
            "net_income": net_income,
            "eps": eps,
            "revenue_growth_pct": rev_growth,
            "earnings_growth_pct": earn_growth,
            "pe_ratio": _div_ratio(current_price, eps) if (current_price and eps and eps > 0) else None,
            "pb_ratio": _div_ratio(current_price, bvps) if (current_price and bvps and bvps > 0) else None,
            "roe_pct": _div_pct(net_income, equity) if (equity and equity > 0) else None,
            "roce_pct": _div_pct(ebit, capital_employed) if (capital_employed and capital_employed > 0) else None,
            "net_profit_margin_pct": _div_pct(net_income, revenue),
            "operating_margin_pct": _div_pct(ebit, revenue),
            "debt_to_equity": _div_ratio(total_debt, equity) if (equity and equity > 0) else None,
            "free_cash_flow": fcf,
            "dividend_yield_pct": _div_pct(dps, current_price) if (current_price and dps is not None) else None,
        },
        "disclosure": "Ratios are calculated strictly from reported statements; NULL indicates the required source line item is not yet stored.",
    }
