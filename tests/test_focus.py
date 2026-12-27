import pandas as pd
import pytest

import focus


def test_comparar_calcula_diferenca_e_marca_mes_sem_consenso():
    resultado = {
        "modelo": "ARIMA(0, 1, 0)",
        "previsao": [
            {"mes": "2027-01", "valor": 0.50, "ic80": [0.1, 0.9]},
            {"mes": "2027-02", "valor": 0.40, "ic80": [0.0, 0.8]},
        ],
    }
    consenso = pd.DataFrame(
        {"mediana": [0.45], "data_pesquisa": ["2026-12-18"]},
        index=pd.PeriodIndex(["2027-01"], freq="M"),
    )
    out = focus.comparar(consenso, resultado, 433)
    assert out["indicador_focus"] == "IPCA"
    assert out["linhas"][0]["focus_mediana"] == 0.45
    assert out["linhas"][0]["focus_data_pesquisa"] == "2026-12-18"
    assert out["linhas"][0]["diferenca_modelo_menos_focus"] == 0.05
    assert out["linhas"][1]["focus_mediana"] is None
    assert out["linhas"][1]["diferenca_modelo_menos_focus"] is None


def test_backtest_contra_focus_com_consenso_perfeito(monkeypatch):
    import numpy as np

    rng = np.random.default_rng(1)
    y = np.cumsum(rng.normal(0, 0.1, 60)) + 10
    s = pd.Series(y, index=pd.period_range("2021-01", periods=60, freq="M"))
    # Focus perfeito: a mediana de cada mês é o valor realizado, de uma pesquisa antiga
    historico = pd.DataFrame({
        "mes": s.index,
        "data": [pd.Timestamp("2020-01-01")] * len(s),
        "Mediana": y,
    })
    monkeypatch.setattr(focus, "historico_focus", lambda codigo, desde="2025-01-01": historico)
    out = focus.backtest_contra_focus(433, s, horizonte=3, origens=4)
    assert out["mae_focus"] == 0
    assert out["focus_acerta_mais"] is True
    assert out["pares"] == 12


def test_serie_sem_indicador_focus_e_recusada():
    with pytest.raises(ValueError):
        focus.consenso_mensal(11)


def test_consenso_real_do_ipca_tem_meses():
    # Teste de integração: depende da API Olinda do BCB estar no ar.
    consenso = focus.consenso_mensal(433)
    assert len(consenso) > 0
    assert isinstance(consenso.index, pd.PeriodIndex)
    assert "data_pesquisa" in consenso.columns


def test_selic_ordena_reunioes_e_descarta_passadas(monkeypatch):
    hoje = pd.Timestamp.today().strftime("%Y-%m-%d")
    passada = "2020-01-01"
    linhas = [
        {"Reuniao": "R2/2028", "Data": hoje, "Mediana": 11.0},
        {"Reuniao": "R1/2027", "Data": hoje, "Mediana": 13.75},
        {"Reuniao": "R8/2025", "Data": passada, "Mediana": 15.0},
    ]

    def falso_get_json(url, timeout=None):
        if "Expectativas" in url:
            return {"value": linhas}
        return [{"data": "27/12/2026", "valor": "13.75"}]

    monkeypatch.setattr(focus, "get_json", falso_get_json)
    out = focus.selic_por_reuniao()
    assert [r["reuniao"] for r in out["reunioes"]] == ["R1/2027", "R2/2028"]
    assert out["meta_atual"]["valor_pct_ano"] == 13.75


def test_selic_informa_vigencia_da_meta(monkeypatch):
    serie = [
        {"data": "10/09/2026", "valor": "14.00"},
        {"data": "17/09/2026", "valor": "13.75"},
        {"data": "18/09/2026", "valor": "13.75"},
    ]

    def falso_get_json(url, timeout=None):
        if "Expectativas" in url:
            return {"value": []}
        return serie

    monkeypatch.setattr(focus, "get_json", falso_get_json)
    out = focus.selic_por_reuniao()
    assert out["meta_atual"]["vigente_desde"] == "17/09/2026"
    assert "observacao" in out
