"""Tests for optlib. Run with:  pytest -q test_optlib.py"""
import numpy as np
import pytest

import optlib as o

S = np.linspace(0, 300, 3001)
R, T, V = 0.04, 0.25, 0.30


def price(k, kind="C", s=100.0, q=0.0):
    return float(o.bsm_price(s, k, T, R, V, q, kind))


@pytest.mark.parametrize("fn,s_t,expected", [
    (o.long_call, 90, -5), (o.long_call, 105, 0), (o.long_call, 130, 25),
    (o.short_call, 90, 5), (o.short_call, 130, -25)])
def test_single_call(fn, s_t, expected):
    assert fn(s_t, 100, 5) == pytest.approx(expected)


@pytest.mark.parametrize("fn,s_t,expected", [
    (o.long_put, 110, -4), (o.long_put, 96, 0), (o.long_put, 0, 96),
    (o.short_put, 110, 4), (o.short_put, 0, -96)])
def test_single_put(fn, s_t, expected):
    assert fn(s_t, 100, 4) == pytest.approx(expected)


def test_multiplier_scales_pnl():
    assert o.long_call(120, 100, 5, multiplier=100) == pytest.approx(1500)


@pytest.mark.parametrize("legs,cf,mp,ml,be", [
    (o.bull_call_legs(95, 105, 9, 4), -5, 5, 5, 100),
    (o.bear_call_legs(100, 110, 7, 3), 4, 4, 6, 104),
    (o.bull_put_legs(90, 100, 2, 5), 3, 3, 7, 97),
    (o.bear_put_legs(90, 100, 2, 5), -3, 7, 3, 97)])
def test_vertical_profiles(legs, cf, mp, ml, be):
    p = o.profile(legs)
    assert (p["cash_flow"], p["max_profit"], p["max_loss"]) == pytest.approx((cf, mp, ml))
    assert p["breakevens"] == pytest.approx([be])


@pytest.mark.parametrize("n", [2.0, 0.0, -2.0])
def test_call_backspread_formulae(n):
    """N = C1 - 2 C2 > 0, = 0, < 0."""
    k1, k2, c2 = 100, 110, 4.0
    legs = o.call_backspread_legs(k1, k2, n + 2 * c2, c2)
    w = k2 - k1
    expected = np.piecewise(
        S, [S <= k1, (S > k1) & (S <= k2), S > k2],
        [lambda x: n, lambda x: n - (x - k1), lambda x: n - w + (x - k2)])
    np.testing.assert_allclose(o.pnl(legs, S), expected, atol=1e-9)
    p = o.profile(legs)
    assert p["max_loss"] == pytest.approx(w - n) and p["max_profit"] == np.inf
    upper = k2 + w - n
    want = [k1 + n, upper] if n > 0 else [upper]
    assert p["breakevens"] == pytest.approx(want)
    assert bool(p["flat_zero"]) == (n == 0)


@pytest.mark.parametrize("n", [2.0, 0.0, -2.0])
def test_put_backspread_formulae(n):
    k1, k2, p1 = 90, 100, 3.0
    legs = o.put_backspread_legs(k1, k2, p1, n + 2 * p1)
    w = k2 - k1
    expected = np.piecewise(
        S, [S < k1, (S >= k1) & (S < k2), S >= k2],
        [lambda x: n - w + (k1 - x), lambda x: n - (k2 - x), lambda x: n])
    np.testing.assert_allclose(o.pnl(legs, S), expected, atol=1e-9)
    p = o.profile(legs)
    assert p["max_loss"] == pytest.approx(w - n)
    assert p["max_profit"] == pytest.approx(max(n + 2 * k1 - k2, n))
    lower = k1 - (w - n)
    want = [lower, k2 - n] if n > 0 else [lower]
    assert p["breakevens"] == pytest.approx(want)


def test_put_backspread_no_economic_lower_breakeven():
    # K1 - (width - N) < 0, so there is no lower breakeven at a positive price
    p = o.profile(o.put_backspread_legs(10, 30, 1.0, 3.0))
    assert all(b > 10 for b in p["breakevens"])


@pytest.mark.parametrize("q", [0.0, 0.03])
@pytest.mark.parametrize("k", [80, 100, 120])
def test_put_call_parity(k, q):
    lhs = price(k, "C", q=q) - price(k, "P", q=q)
    assert lhs == pytest.approx(100 * np.exp(-q * T) - k * np.exp(-R * T), abs=1e-10)


def test_synthetic_equivalences():
    c, p = price(100), price(100, "P")
    carry = np.exp(R * T)
    # synthetic forward = long stock financed at r
    np.testing.assert_allclose(o.synthetic_forward(S, 100, c, p, R, T),
                               S - 100 * carry, atol=1e-9)
    assert o.forward_delivery_price(100, c, p, R, T) == pytest.approx(100 * carry)
    np.testing.assert_allclose(o.synthetic_long_stock(S, 100, c, p),
                               -o.synthetic_short_stock(S, 100, c, p))
    np.testing.assert_allclose(o.payoff(o.protective_put_legs(100, 100, p), S),
                               o.payoff(o.fiduciary_call_legs(100, c, R, T), S))
    np.testing.assert_allclose(o.payoff(o.covered_call_legs(100, 100, c), S),
                               o.payoff(o.cash_secured_put_legs(100, p, R, T), S))


def test_bsm_against_finite_difference_and_quantlib():
    for kind in "CP":
        a = o.bsm_greeks(100, 105, T, R, V, 0.02, kind)
        n = o.finite_difference_greeks(100, 105, T, R, V, 0.02, kind)
        for name in o.GREEKS:
            assert a[name] == pytest.approx(n[name], abs=1e-4)
        days = 91
        assert o.bsm_price(100, 105, days / 365, R, V, 0.02, kind) == \
            pytest.approx(o.quantlib_price(100, 105, days, R, V, 0.02, kind), abs=1e-10)


def test_implied_vol_round_trip():
    assert o.implied_vol(price(110), 100, 110, T, R) == pytest.approx(V)


def test_portfolio_greeks_aggregate():
    legs = o.call_backspread_legs(100, 110, price(100), price(110))
    agg = o.portfolio_greeks(legs, 100, T, R, V)
    for name in o.GREEKS:
        manual = (-o.bsm_greeks(100, 100, T, R, V)[name]
                  + 2 * o.bsm_greeks(100, 110, T, R, V)[name])
        assert agg[name] == pytest.approx(manual)


def test_bull_call_and_bull_put_share_greeks():
    """Same strikes and expiry, European: delta, gamma, vega are identical."""
    a = o.portfolio_greeks(o.bull_call_legs(95, 105, 0, 0), 100, T, R, V)
    b = o.portfolio_greeks(o.bull_put_legs(95, 105, 0, 0), 100, T, R, V)
    for name in ("delta", "gamma", "vega"):
        assert a[name] == pytest.approx(b[name])


def test_inverse_payoff():
    assert o.inverse_option_payoff(125_000, 100_000) == pytest.approx(0.2)


def test_expected_value_and_validation():
    assert o.expected_value([0.9, 0.1], [2, -28]) == pytest.approx(-1.0)
    with pytest.raises(ValueError):
        o.expected_value([0.5, 0.4], [1, 1])


def test_comparison_and_scenario_engines():
    legs = o.with_model_premiums(o.bull_call_legs(100, 110, 0, 0), 100, T, R, V)
    summary, grid = o.compare_strategies({"bull call": legs}, 100, 112,
                                         [90, 100, 110], V, R, 0.0, T)
    assert summary.loc["bull call", "pnl_at_expected"] == pytest.approx(
        10 + summary.loc["bull call", "cash_flow"])
    assert list(grid["S_T"]) == [90, 100, 110]
    table = o.sensitivity_table(legs, "s", [90, 100, 110], "sigma", [0.2, 0.4],
                                dict(s=100, sigma=V, t=T))
    assert table.shape == (2, 3)
