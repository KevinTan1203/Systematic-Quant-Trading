"""optlib -- analytics for Chapter 27, Directional Options Strategies (Python 3.11+).

Conventions
  qty      signed number of units: +1 bought, -1 sold
  premium  price per unit of underlying, at trade date (always quoted positive)
  P&L      expiration value minus initial cost, undiscounted, before fees
  q        continuous dividend yield (Garman-Kohlhagen: foreign rate;
           options on futures, i.e. Black-76: set q = r and S = futures price)
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

# [section:legs]
@dataclass(frozen=True)
class Leg:
    """One position leg. kind: 'C' call, 'P' put, 'S' underlying, 'B' bond.

    For 'S' the premium is the purchase price. For 'B' (a zero-coupon bond)
    strike is the face value and premium is its price today.
    """
    kind: str
    qty: float
    strike: float = 0.0
    premium: float = 0.0

    def payoff(self, s_t):
        s_t = np.asarray(s_t, dtype=float)
        if self.kind == "C":
            value = np.maximum(s_t - self.strike, 0.0)
        elif self.kind == "P":
            value = np.maximum(self.strike - s_t, 0.0)
        elif self.kind == "S":
            value = s_t
        elif self.kind == "B":
            value = np.full_like(s_t, self.strike)
        else:
            raise ValueError(f"unknown leg kind {self.kind!r}")
        return self.qty * value


def cash_flow(legs, multiplier=1.0):
    """Initial cash flow: positive = money received, negative = money paid."""
    return -sum(l.qty * l.premium for l in legs) * multiplier


def payoff(legs, s_t, multiplier=1.0):
    """Value of the position at expiration (before premiums)."""
    return sum(l.payoff(s_t) for l in legs) * multiplier


def pnl(legs, s_t, multiplier=1.0):
    """Profit and loss at expiration: payoff plus initial cash flow."""
    return payoff(legs, s_t, multiplier) + cash_flow(legs, multiplier)

# [section:single]
def long_call(s_t, strike, premium, multiplier=1.0):
    return pnl([Leg("C", 1, strike, premium)], s_t, multiplier)


def short_call(s_t, strike, premium, multiplier=1.0):
    return pnl([Leg("C", -1, strike, premium)], s_t, multiplier)


def long_put(s_t, strike, premium, multiplier=1.0):
    return pnl([Leg("P", 1, strike, premium)], s_t, multiplier)


def short_put(s_t, strike, premium, multiplier=1.0):
    return pnl([Leg("P", -1, strike, premium)], s_t, multiplier)

# [section:vertical]
def _ordered(k1, k2):
    if not k1 < k2:
        raise ValueError("require K1 < K2")


def bull_call_legs(k1, k2, c1, c2):
    _ordered(k1, k2)
    return [Leg("C", 1, k1, c1), Leg("C", -1, k2, c2)]


def bear_call_legs(k1, k2, c1, c2):
    _ordered(k1, k2)
    return [Leg("C", -1, k1, c1), Leg("C", 1, k2, c2)]


def bull_put_legs(k1, k2, p1, p2):
    _ordered(k1, k2)
    return [Leg("P", 1, k1, p1), Leg("P", -1, k2, p2)]


def bear_put_legs(k1, k2, p1, p2):
    _ordered(k1, k2)
    return [Leg("P", -1, k1, p1), Leg("P", 1, k2, p2)]


def bull_call_spread(s_t, k1, k2, c1, c2, multiplier=1.0):
    return pnl(bull_call_legs(k1, k2, c1, c2), s_t, multiplier)


def bear_call_spread(s_t, k1, k2, c1, c2, multiplier=1.0):
    return pnl(bear_call_legs(k1, k2, c1, c2), s_t, multiplier)


def bull_put_spread(s_t, k1, k2, p1, p2, multiplier=1.0):
    return pnl(bull_put_legs(k1, k2, p1, p2), s_t, multiplier)


def bear_put_spread(s_t, k1, k2, p1, p2, multiplier=1.0):
    return pnl(bear_put_legs(k1, k2, p1, p2), s_t, multiplier)

# [section:backspread]
def call_backspread_legs(k1, k2, c1, c2, n_short=1, n_long=2):
    """Sell n_short calls at K1, buy n_long calls at K2."""
    _ordered(k1, k2)
    return [Leg("C", -n_short, k1, c1), Leg("C", n_long, k2, c2)]


def put_backspread_legs(k1, k2, p1, p2, n_short=1, n_long=2):
    """Sell n_short puts at K2 (higher), buy n_long puts at K1 (lower)."""
    _ordered(k1, k2)
    return [Leg("P", -n_short, k2, p2), Leg("P", n_long, k1, p1)]


def call_backspread(s_t, k1, k2, c1, c2, n_short=1, n_long=2, multiplier=1.0):
    return pnl(call_backspread_legs(k1, k2, c1, c2, n_short, n_long),
               s_t, multiplier)


def put_backspread(s_t, k1, k2, p1, p2, n_short=1, n_long=2, multiplier=1.0):
    return pnl(put_backspread_legs(k1, k2, p1, p2, n_short, n_long),
               s_t, multiplier)

# [section:synthetic]
def synthetic_long_legs(k, c, p):
    return [Leg("C", 1, k, c), Leg("P", -1, k, p)]


def synthetic_short_legs(k, c, p):
    return [Leg("C", -1, k, c), Leg("P", 1, k, p)]


def protective_put_legs(s0, k, p):
    return [Leg("S", 1, premium=s0), Leg("P", 1, k, p)]


def fiduciary_call_legs(k, c, r, t):
    return [Leg("C", 1, k, c), Leg("B", 1, k, k * np.exp(-r * t))]


def covered_call_legs(s0, k, c):
    return [Leg("S", 1, premium=s0), Leg("C", -1, k, c)]


def cash_secured_put_legs(k, p, r, t):
    return [Leg("P", -1, k, p), Leg("B", 1, k, k * np.exp(-r * t))]


def synthetic_long_stock(s_t, k, c, p, multiplier=1.0):
    return pnl(synthetic_long_legs(k, c, p), s_t, multiplier)


def synthetic_short_stock(s_t, k, c, p, multiplier=1.0):
    return pnl(synthetic_short_legs(k, c, p), s_t, multiplier)


def protective_put(s_t, s0, k, p, multiplier=1.0):
    return pnl(protective_put_legs(s0, k, p), s_t, multiplier)


def covered_call(s_t, s0, k, c, multiplier=1.0):
    return pnl(covered_call_legs(s0, k, c), s_t, multiplier)


def synthetic_forward(s_t, k, c, p, r=0.0, t=0.0, multiplier=1.0):
    """Long call + short put. P&L includes financing of the net premium."""
    legs = synthetic_long_legs(k, c, p)
    return payoff(legs, s_t, multiplier) + cash_flow(legs, multiplier) * np.exp(r * t)


def forward_delivery_price(k, c, p, r, t):
    """All-in forward price locked by the synthetic: K + (C - P) e^{rT}."""
    return k + (c - p) * np.exp(r * t)

# [section:profile]
def profile(legs, multiplier=1.0, tol=1e-9):
    """Exact max profit, max loss and breakevens of an expiry P&L.

    The P&L is piecewise linear with kinks only at the strikes, so it is
    enough to examine S_T = 0, each strike, and the slope above the top strike.
    Returns max_loss as a positive amount (inf if unbounded); 'breakevens' are
    isolated roots and 'flat_zero' lists intervals on which P&L is exactly zero.
    """
    knots = sorted({0.0} | {float(l.strike) for l in legs if l.kind in "CP"})
    values = [float(pnl(legs, k, multiplier)) for k in knots]
    top_slope = sum(l.qty for l in legs if l.kind in "CS") * multiplier
    max_profit = np.inf if top_slope > tol else max(values)
    min_value = -np.inf if top_slope < -tol else min(values)

    roots, flats = [], []
    for (a, fa), (b, fb) in zip(zip(knots, values), zip(knots[1:], values[1:])):
        if abs(fa) <= tol and abs(fb) <= tol:
            flats.append((a, b))
        elif fa * fb < 0 and abs(fa) > tol and abs(fb) > tol:
            roots.append(a - fa * (b - a) / (fb - fa))
        else:
            if abs(fa) <= tol:
                roots.append(a)
            if abs(fb) <= tol:
                roots.append(b)
    last_k, last_v = knots[-1], values[-1]
    if abs(top_slope) <= tol:
        if abs(last_v) <= tol:
            flats.append((last_k, np.inf))
    else:
        x = last_k - last_v / top_slope
        if x > last_k + tol or (abs(x - last_k) <= tol and not roots):
            roots.append(x)
    roots = sorted({round(x, 8) for x in roots if x > tol})
    roots = [x for x in roots
             if not any(a - tol <= x <= b + tol for a, b in flats)]
    return {"cash_flow": cash_flow(legs, multiplier), "max_profit": max_profit,
            "max_loss": max(-min_value, 0.0), "breakevens": roots,
            "flat_zero": flats}

# [section:bsm]
def bsm_price(s, k, t, r, sigma, q=0.0, kind="C"):
    """Black-Scholes-Merton value of a European option."""
    if t <= 0:
        return np.maximum((s - k) if kind == "C" else (k - s), 0.0)
    sq = sigma * np.sqrt(t)
    d1 = (np.log(s / k) + (r - q + 0.5 * sigma**2) * t) / sq
    d2 = d1 - sq
    sign = 1.0 if kind == "C" else -1.0
    return sign * (s * np.exp(-q * t) * norm.cdf(sign * d1)
                   - k * np.exp(-r * t) * norm.cdf(sign * d2))


def bsm_greeks(s, k, t, r, sigma, q=0.0, kind="C"):
    """Delta, Gamma, Theta (per calendar day), Vega and Rho (per 1 point)."""
    sq = sigma * np.sqrt(t)
    d1 = (np.log(s / k) + (r - q + 0.5 * sigma**2) * t) / sq
    d2 = d1 - sq
    sign = 1.0 if kind == "C" else -1.0
    disc_q, disc_r = np.exp(-q * t), np.exp(-r * t)
    theta = (-s * disc_q * norm.pdf(d1) * sigma / (2 * np.sqrt(t))
             - sign * r * k * disc_r * norm.cdf(sign * d2)
             + sign * q * s * disc_q * norm.cdf(sign * d1))
    return {"delta": sign * disc_q * norm.cdf(sign * d1),
            "gamma": disc_q * norm.pdf(d1) / (s * sq),
            "theta": theta / 365.0,
            "vega": s * disc_q * norm.pdf(d1) * np.sqrt(t) / 100.0,
            "rho": sign * k * t * disc_r * norm.cdf(sign * d2) / 100.0}


def implied_vol(price, s, k, t, r, q=0.0, kind="C"):
    """Invert bsm_price for sigma with a bracketed root search."""
    return brentq(lambda v: bsm_price(s, k, t, r, v, q, kind) - price,
                  1e-4, 5.0)


def inverse_option_payoff(s_t, strike, kind="C"):
    """Coin-settled (inverse) option payoff, in units of the coin."""
    s_t = np.asarray(s_t, dtype=float)
    usd = np.maximum(s_t - strike if kind == "C" else strike - s_t, 0.0)
    return usd / s_t


def finite_difference_greeks(s, k, t, r, sigma, q=0.0, kind="C"):
    """Central differences, used to check the analytical Greeks."""
    f = lambda **kw: bsm_price(**{**dict(s=s, k=k, t=t, r=r, sigma=sigma,
                                         q=q, kind=kind), **kw})
    h = 1e-3
    return {"delta": (f(s=s + h) - f(s=s - h)) / (2 * h),
            "gamma": (f(s=s + h) - 2 * f() + f(s=s - h)) / h**2,
            "theta": -(f(t=t + 1e-5) - f(t=t - 1e-5)) / 2e-5 / 365.0,
            "vega": (f(sigma=sigma + 1e-5) - f(sigma=sigma - 1e-5)) / 2e-5 / 100,
            "rho": (f(r=r + 1e-5) - f(r=r - 1e-5)) / 2e-5 / 100}


def quantlib_price(s, k, days, r, sigma, q=0.0, kind="C"):
    """Independent cross-check using QuantLib's analytic European engine."""
    import QuantLib as ql
    today = ql.Date(17, 12, 2026)
    ql.Settings.instance().evaluationDate = today
    dc = ql.Actual365Fixed()
    process = ql.BlackScholesMertonProcess(
        ql.QuoteHandle(ql.SimpleQuote(s)),
        ql.YieldTermStructureHandle(ql.FlatForward(today, q, dc)),
        ql.YieldTermStructureHandle(ql.FlatForward(today, r, dc)),
        ql.BlackVolTermStructureHandle(
            ql.BlackConstantVol(today, ql.NullCalendar(), sigma, dc)))
    option = ql.VanillaOption(
        ql.PlainVanillaPayoff(ql.Option.Call if kind == "C" else ql.Option.Put, k),
        ql.EuropeanExercise(today + days))
    option.setPricingEngine(ql.AnalyticEuropeanEngine(process))
    return option.NPV()

# [section:portfolio]
GREEKS = ("delta", "gamma", "theta", "vega", "rho")


def value(legs, s, t, r, sigma, q=0.0, multiplier=1.0):
    """Model (mid) value of a position before expiration."""
    total = 0.0
    for l in legs:
        if l.kind == "S":
            total += l.qty * s * np.exp(-0.0 * t)
        elif l.kind == "B":
            total += l.qty * l.strike * np.exp(-r * t)
        else:
            total += l.qty * bsm_price(s, l.strike, t, r, sigma, q, l.kind)
    return total * multiplier


def mark_to_market(legs, s, t, r, sigma, q=0.0, multiplier=1.0):
    return value(legs, s, t, r, sigma, q, multiplier) + cash_flow(legs, multiplier)


def portfolio_greeks(legs, s, t, r, sigma, q=0.0, multiplier=1.0):
    """Sum of q_i * Greek_i. The underlying has delta 1; the bond only carry."""
    total = dict.fromkeys(GREEKS, 0.0)
    for l in legs:
        if l.kind == "S":
            total["delta"] += l.qty * multiplier
        elif l.kind == "B":
            pv = l.strike * np.exp(-r * t)
            total["theta"] += l.qty * r * pv / 365.0 * multiplier
            total["rho"] -= l.qty * t * pv / 100.0 * multiplier
        else:
            g = bsm_greeks(s, l.strike, t, r, sigma, q, l.kind)
            for name in GREEKS:
                total[name] += l.qty * g[name] * multiplier
    return total

# [section:probability]
def prob_above(x, s0, t, mu, sigma):
    """P(S_T > x) when S_T is lognormal with drift mu (mu = r - q: risk-neutral)."""
    if x <= 0:
        return 1.0
    d = (np.log(s0 / x) + (mu - 0.5 * sigma**2) * t) / (sigma * np.sqrt(t))
    return float(norm.cdf(d))


def terminal_grid(s0, t, mu, sigma, n=20001):
    """Equal-probability discretisation of the lognormal distribution."""
    z = norm.ppf((np.arange(n) + 0.5) / n)
    return s0 * np.exp((mu - 0.5 * sigma**2) * t + sigma * np.sqrt(t) * z)


def expected_value(probabilities, outcomes):
    p = np.asarray(probabilities, dtype=float)
    if np.any(p < 0) or not np.isclose(p.sum(), 1.0):
        raise ValueError("probabilities must be non-negative and sum to 1")
    return float(np.dot(p, outcomes))


def distribution_stats(legs, s0, t, mu, sigma, multiplier=1.0):
    s_t = terminal_grid(s0, t, mu, sigma)
    x = pnl(legs, s_t, multiplier)
    return {"ev": float(x.mean()), "pop": float((x > 0).mean()),
            "p5": float(np.quantile(x, 0.05)), "p95": float(np.quantile(x, 0.95))}

# [section:compare]
def compare_strategies(strategies, spot, expected_price, price_range, iv, rate,
                       div_yield, t, multiplier=1.0):
    """Compare strategies under one set of assumptions.

    strategies: {name: [Leg, ...]} (strikes, premiums and quantities live in
    the legs). price_range: iterable of expiry prices. Returns (summary, grid).
    """
    rows, grid = [], {"S_T": np.asarray(list(price_range), dtype=float)}
    for name, legs in strategies.items():
        info = profile(legs, multiplier)
        g = portfolio_greeks(legs, spot, t, rate, iv, div_yield, multiplier)
        rows.append({"strategy": name, "cash_flow": info["cash_flow"],
                     "max_profit": info["max_profit"],
                     "max_loss": info["max_loss"],
                     "breakevens": [round(b, 2) for b in info["breakevens"]],
                     "pnl_at_expected": float(pnl(legs, expected_price,
                                                  multiplier)), **g})
        grid[name] = pnl(legs, grid["S_T"], multiplier)
    return pd.DataFrame(rows).set_index("strategy"), pd.DataFrame(grid)

# [section:scenario]
def with_model_premiums(legs, s, t, r, sigma, q=0.0):
    """Re-price every option leg from the model (entry at theoretical value)."""
    return [replace(l, premium=round(float(
        bsm_price(s, l.strike, t, r, sigma, q, l.kind)), 2))
        if l.kind in "CP" else l for l in legs]


def scenario(legs, s, sigma, t, r=0.04, q=0.0, strike_shift=0.0, multiplier=1.0):
    """P&L and aggregate Greeks after changing any of the inputs."""
    moved = [replace(l, strike=l.strike + strike_shift) if l.kind in "CP" else l
             for l in legs]
    return {"pnl": mark_to_market(moved, s, t, r, sigma, q, multiplier),
            **portfolio_greeks(moved, s, t, r, sigma, q, multiplier)}


def sensitivity_table(legs, x_name, x_values, y_name, y_values, base,
                      output="pnl"):
    """Two-way table. x_name/y_name are any of 's', 'sigma', 't', 'r'."""
    data = [[scenario(legs, **{**base, y_name: y, x_name: x})[output]
             for x in x_values] for y in y_values]
    return pd.DataFrame(data, index=pd.Index(y_values, name=y_name),
                        columns=pd.Index(x_values, name=x_name))


def interactive_surface(legs, base, path="scenario.html"):
    """Plotly chart of pre-expiry P&L with a days-to-expiry slider."""
    import plotly.graph_objects as go
    spots = np.linspace(0.6 * base["s"], 1.4 * base["s"], 161)
    days = [1, 7, 30, 60, 91]
    fig = go.Figure()
    for i, d in enumerate(days):
        y = [scenario(legs, **{**base, "s": s, "t": d / 365})["pnl"]
             for s in spots]
        fig.add_scatter(x=spots, y=y, name=f"{d} days", visible=(i == 3))
    steps = [dict(method="update", label=str(d),
                  args=[{"visible": [j == i for j in range(len(days))]}])
             for i, d in enumerate(days)]
    fig.update_layout(sliders=[dict(active=3, steps=steps,
                                    currentvalue={"prefix": "Days left: "})],
                      xaxis_title="Underlying price", yaxis_title="P&L")
    fig.write_html(path)
    return fig

# [section:plot]
def plot_payoff(legs, s_min, s_max, title, ax=None, multiplier=1.0, label="P&L"):
    """Expiry diagram with zero line, strikes, breakevens and profit/loss shading."""
    import matplotlib.pyplot as plt
    ax = ax or plt.subplots(figsize=(7, 3.8))[1]
    s = np.linspace(s_min, s_max, 1201)
    y = pnl(legs, s, multiplier)
    ax.plot(s, y, lw=2.2, label=label, color="#14507d")
    ax.fill_between(s, y, 0, where=y >= 0, color="#2a9d8f", alpha=.18,
                    label="profit region")
    ax.fill_between(s, y, 0, where=y < 0, color="#c8553d", alpha=.18,
                    label="loss region")
    ax.axhline(0, color="black", lw=.9)
    for k in sorted({l.strike for l in legs if l.kind in "CP"}):
        ax.axvline(k, color="grey", ls=":", lw=1)
        ax.annotate(f"K={k:g}", (k, 0.02), xycoords=("data", "axes fraction"),
                    fontsize=8, color="dimgrey", ha="center")
    for b in profile(legs, multiplier)["breakevens"]:
        if s_min <= b <= s_max:
            ax.plot(b, 0, "o", color="#e9a200", zorder=5)
            ax.annotate(f"BE {b:.2f}", (b, 0), textcoords="offset points",
                        xytext=(0, 8), ha="center", fontsize=8)
    ax.set(title=title, xlabel="Underlying price at expiration $S_T$",
           ylabel="Profit / loss per unit")
    ax.legend(fontsize=8)
    return ax
