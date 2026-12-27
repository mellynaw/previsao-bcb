import pytest

import server


def test_rejeita_codigo_invalido():
    with pytest.raises(ValueError):
        server.consultar_serie(0)


@pytest.mark.parametrize("ultimos", [0, 101])
def test_rejeita_quantidade_fora_do_limite(ultimos):
    with pytest.raises(ValueError):
        server.consultar_serie(11, ultimos)


def test_rejeita_periodo_invertido():
    with pytest.raises(ValueError):
        server.consultar_serie(11, data_inicial="2026-02-01", data_final="2026-01-01")


def test_rejeita_data_mal_formatada():
    with pytest.raises(ValueError):
        server.consultar_serie(11, data_inicial="01/02/2026")


def test_periodo_longo_quebra_em_janelas(monkeypatch):
    chamadas = []

    class RespostaFalsa:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return []

    def falso_get(url, timeout):
        chamadas.append(url)
        return RespostaFalsa()

    import bcb

    monkeypatch.setattr(bcb.httpx, "get", falso_get)
    # 5478 dias: duas janelas de até 3600 dias
    server.consultar_serie(11, data_inicial="2010-01-01", data_final="2024-12-31")
    assert len(chamadas) == 2
    assert "dataInicial=01/01/2010" in chamadas[0]
    assert "dataFinal=31/12/2024" in chamadas[-1]


def test_resumo_mostra_faixa_e_datas(monkeypatch):
    dados = [
        {"data": "01/10/2026", "valor": "5.20"},
        {"data": "06/10/2026", "valor": "4.97"},
        {"data": "23/11/2026", "valor": "5.97"},
        {"data": "30/11/2026", "valor": "5.55"},
    ]
    monkeypatch.setattr(server, "_buscar_periodo", lambda c, i, f: dados)
    r = server.resumir_serie(1, "2026-10-01", "2026-11-30")
    assert r["n"] == 4
    assert r["minimo"] == {"data": "06/10/2026", "valor": 4.97}
    assert r["maximo"] == {"data": "23/11/2026", "valor": 5.97}
    assert r["primeiro"]["data"] == "01/10/2026" and r["ultimo"]["valor"] == 5.55
    assert r["media"] == round((5.20 + 4.97 + 5.97 + 5.55) / 4, 4)


def test_timeout_vira_erro_claro(monkeypatch):
    import bcb
    import httpx

    def falso_get(url, timeout):
        raise httpx.ReadTimeout("demorou")

    monkeypatch.setattr(bcb.httpx, "get", falso_get)
    monkeypatch.setattr(bcb, "PAUSA_S", 0)
    with pytest.raises(ValueError, match="confira o código"):
        server.consultar_serie(99999, data_inicial="2026-01-01", data_final="2026-01-31")


def test_listar_series_tem_ipca_com_unidade():
    lista = server.listar_series()
    ipca = next(s for s in lista if s["codigo"] == 433)
    assert ipca["unidade"] == "% ao mês"


def test_consulta_periodo_real():
    dados = server.consultar_serie(433, data_inicial="2026-01-01", data_final="2026-03-31")
    assert [d["data"] for d in dados] == ["01/01/2026", "01/02/2026", "01/03/2026"]


def test_consulta_api_real():
    # Teste de integração: depende da API do BCB estar no ar.
    dados = server.consultar_serie(11, 2)
    assert len(dados) == 2
    assert set(dados[0]) == {"data", "valor"}


def test_cache_do_dia_evita_refazer_previsao(monkeypatch):
    import previsao

    chamadas = []

    def falso_prever(codigo, horizonte, meses=60):
        chamadas.append(codigo)
        return {"modelo": "ARIMA(0, 1, 0)", "previsao": [], "backtest": {}, "aviso": ""}

    monkeypatch.setattr(previsao, "prever", falso_prever)
    monkeypatch.setattr(previsao, "registrar", lambda *a, **k: 0)
    server._CACHE.clear()
    server.prever_serie(433, 3)
    server.prever_serie(433, 3)
    assert len(chamadas) == 1


def test_agregacao_mensal_pega_ultimo_valor_do_mes(monkeypatch):
    dados = [
        {"data": "02/01/2026", "valor": "1.0"},
        {"data": "30/01/2026", "valor": "2.0"},
        {"data": "03/02/2026", "valor": "3.0"},
    ]
    monkeypatch.setattr(server, "_buscar_periodo", lambda c, i, f: dados)
    out = server.consultar_serie(1, data_inicial="2026-01-01", data_final="2026-02-28", agregacao="mensal")
    assert out == [{"mes": "2026-01", "valor": 2.0}, {"mes": "2026-02", "valor": 3.0}]


def test_prever_recusa_selic():
    with pytest.raises(ValueError, match="expectativa_selic"):
        server.prever_serie(432, 6)


def test_ultimos_acima_de_10_usa_periodo(monkeypatch):
    dados = [{"data": f"{i:02d}/01/2026", "valor": str(i)} for i in range(1, 31)]
    monkeypatch.setattr(server, "_buscar_periodo", lambda c, i, f: dados)
    out = server.consultar_serie(432, ultimos=24)
    assert len(out) == 24 and out[-1]["valor"] == "30"
