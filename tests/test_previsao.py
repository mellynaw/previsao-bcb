import numpy as np
import pandas as pd
import pytest

import previsao


def serie_ar(n=60, seed=0):
    """AR(1) sintético com média perto de 50: dados conhecidos, sem rede."""
    rng = np.random.default_rng(seed)
    y = np.zeros(n)
    e = rng.normal(0, 1, n)
    for t in range(1, n):
        y[t] = 0.7 * y[t - 1] + e[t] + 10
    return pd.Series(y, index=pd.period_range("2021-01", periods=n, freq="M"))


def test_diaria_vira_ultimo_valor_do_mes():
    datas = pd.to_datetime(["2026-01-02", "2026-01-30", "2026-02-03"])
    s = previsao.para_mensal(datas, np.array([1.0, 2.0, 3.0]))
    assert list(s) == [2.0, 3.0]


def test_horizonte_e_intervalo_ordenado():
    out = previsao.prever_serie(serie_ar(), 6)
    assert len(out["previsao"]) == 6
    for p in out["previsao"]:
        lo, hi = p["ic80"]
        assert lo <= p["valor"] <= hi


def test_meses_previstos_seguem_o_ultimo_mes():
    out = previsao.prever_serie(serie_ar(), 3)
    assert out["previsao"][0]["mes"] == "2026-01"  # série termina em 2025-12


def test_backtest_traz_metricas():
    bt = previsao.prever_serie(serie_ar(), 3)["backtest"]
    assert bt["mae_modelo"] >= 0 and bt["mae_ingenuo"] >= 0
    assert isinstance(bt["modelo_bate_ingenuo"], bool)


def test_historico_curto_e_recusado():
    with pytest.raises(ValueError):
        previsao.prever_serie(serie_ar(20), 3)
