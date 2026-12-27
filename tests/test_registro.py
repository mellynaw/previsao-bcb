import numpy as np
import pandas as pd

import previsao
from test_previsao import serie_ar


def test_registrar_nao_duplica_no_mesmo_dia(tmp_path):
    caminho = tmp_path / "previsoes.csv"
    resultado = previsao.prever_serie(serie_ar(), 3)
    assert previsao.registrar(11, resultado, caminho) == 3
    assert previsao.registrar(11, resultado, caminho) == 0
    assert len(pd.read_csv(caminho)) == 3


def test_avaliar_preenche_erro_e_cobertura(tmp_path):
    caminho = tmp_path / "previsoes.csv"
    resultado = previsao.prever_serie(serie_ar(), 3)
    previsao.registrar(11, resultado, caminho)

    # Valores "publicados" = previsão + 0,5 para todos os meses.
    publicado = pd.Series(
        [p["valor"] + 0.5 for p in resultado["previsao"]],
        index=pd.period_range("2026-01", periods=3, freq="M"),
    )

    def buscar_falso(codigo, meses):
        return publicado

    resumo = previsao.avaliar(caminho, buscar=buscar_falso)
    df = pd.read_csv(caminho)
    assert resumo["avaliadas"] == 3
    assert np.allclose(df["erro_abs"], 0.5, atol=1e-3)
    assert resumo["por_serie"][11]["erro_medio_abs"] == 0.5
    # Segunda avaliação não refaz o que já está preenchido.
    assert previsao.avaliar(caminho, buscar=buscar_falso)["avaliadas"] == 3


def test_avaliar_sem_registro(tmp_path):
    assert previsao.avaliar(tmp_path / "nao_existe.csv")["avaliadas"] == 0


def test_listar_registro(tmp_path):
    caminho = tmp_path / "previsoes.csv"
    resultado = previsao.prever_serie(serie_ar(), 3)
    previsao.registrar(11, resultado, caminho)
    out = previsao.listar(caminho)
    assert out["total"] == 3
    assert out["por_serie"][0]["codigo"] == 11
    assert out["por_serie"][0]["meses_previstos"] == ["2026-01", "2026-03"]
    assert previsao.listar(tmp_path / "nao_existe.csv")["total"] == 0
