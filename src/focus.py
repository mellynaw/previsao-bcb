"""Expectativas do Boletim Focus (API Olinda do BCB), para comparar com a previsão estatística."""

from urllib.parse import quote, urlencode

import numpy as np
import pandas as pd

from bcb import get_json

URL_SELIC = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoSelic"
URL_META_SELIC = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados?formato=json&dataInicial={ini}&dataFinal={fim}"
URL_FOCUS = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativaMercadoMensais"
# código SGS -> nome do indicador no Focus (só as séries com expectativa mensal)
INDICADOR_FOCUS = {433: "IPCA", 1: "Câmbio"}
# baseCalculo 1 = expectativas válidas nos últimos 30 dias. O FAQ 13 do BCB diz que as
# estatísticas só consideram expectativas dos últimos 30 dias (item 8); o campo não é nomeado
# no FAQ, então a correspondência é inferência [Provável]. Para voltar ao painel completo, use 0.
BASE_CALCULO = 1


def consenso_mensal(codigo: int) -> pd.DataFrame:
    """Mediana e data da pesquisa mais recentes do Focus, por mês de referência (índice Period 'M')."""
    if codigo not in INDICADOR_FOCUS:
        raise ValueError(f"série {codigo} não tem expectativa mensal no Focus")
    filtro = f"Indicador eq '{INDICADOR_FOCUS[codigo]}' and baseCalculo eq {BASE_CALCULO}"
    # o OData do BCB não aceita espaço codificado como "+": usar %20
    query = urlencode(
        {"$filter": filtro, "$orderby": "Data desc", "$top": 1000, "$format": "json"},
        quote_via=quote,
    )
    df = pd.DataFrame(get_json(f"{URL_FOCUS}?{query}", timeout=30)["value"])
    df["mes"] = pd.to_datetime(df["DataReferencia"], format="%m/%Y").dt.to_period("M")
    # para cada mês, fica a pesquisa mais recente
    recentes = df.loc[df.groupby("mes")["Data"].idxmax()].set_index("mes")
    return pd.DataFrame({"mediana": recentes["Mediana"].astype(float), "data_pesquisa": recentes["Data"]})


def comparar(focus: pd.DataFrame, resultado: dict, codigo: int) -> dict:
    """Confronta cada mês previsto com a mediana do Focus; mês sem consenso fica como None."""
    linhas = []
    for p in resultado["previsao"]:
        mes = pd.Period(p["mes"], freq="M")
        if mes in focus.index:
            mediana = float(focus.loc[mes, "mediana"])
            data_pesquisa = str(focus.loc[mes, "data_pesquisa"])
        else:
            mediana, data_pesquisa = None, None
        linhas.append({
            "mes": p["mes"],
            "modelo": p["valor"],
            "focus_mediana": None if mediana is None else round(mediana, 4),
            "focus_data_pesquisa": data_pesquisa,
            "diferenca_modelo_menos_focus": None if mediana is None else round(p["valor"] - mediana, 4),
        })
    return {
        "indicador_focus": INDICADOR_FOCUS[codigo],
        "linhas": linhas,
        "aviso": "Focus é consenso de instituições do mercado, não é verdade. Diferença grande pede checar o porquê.",
    }


def historico_focus(codigo: int, desde: str = "2025-01-01") -> pd.DataFrame:
    """Todas as medianas do Focus desde uma data de pesquisa, paginando a API (índice não usado)."""
    if codigo not in INDICADOR_FOCUS:
        raise ValueError(f"série {codigo} não tem expectativa mensal no Focus")
    # shortcut: histórico começa em `desde` fixo; a API devolve no máximo 5000 linhas por página
    filtro = f"Indicador eq '{INDICADOR_FOCUS[codigo]}' and baseCalculo eq {BASE_CALCULO} and Data ge '{desde}'"
    linhas, pular = [], 0
    while True:
        query = urlencode(
            {"$filter": filtro, "$orderby": "Data desc,DataReferencia", "$top": 5000,
             "$skip": pular, "$format": "json"},
            quote_via=quote,
        )
        pagina = get_json(f"{URL_FOCUS}?{query}", timeout=60)["value"]
        linhas += pagina
        if len(pagina) < 5000:
            break
        pular += 5000
    df = pd.DataFrame(linhas)
    df["mes"] = pd.to_datetime(df["DataReferencia"], format="%m/%Y").dt.to_period("M")
    df["data"] = pd.to_datetime(df["Data"])
    return df[["mes", "data", "Mediana"]]


def backtest_contra_focus(codigo: int, s: pd.Series, horizonte: int = 6, origens: int = 12) -> dict:
    """Erro do modelo e do Focus nos mesmos meses passados.

    Em cada origem, o Focus usado é a pesquisa mais recente até o fim do mês anterior à origem.
    """
    import previsao  # import tardio: evita ciclo entre módulos

    historico = historico_focus(codigo)
    y = s.to_numpy(dtype=float)
    idx = s.index
    pares = []
    for t in range(len(y) - horizonte - origens + 1, len(y) - horizonte + 1):
        fim_origem = idx[t - 1].to_timestamp(how="end").normalize()
        res, _ = previsao.ajustar(y[:t])
        previsto = np.asarray(res.get_forecast(horizonte).predicted_mean)
        for k in range(horizonte):
            mes = idx[t + k]
            candidatas = historico[(historico["mes"] == mes) & (historico["data"] <= fim_origem)]
            if candidatas.empty:
                continue
            pesquisa = candidatas.loc[candidatas["data"].idxmax()]
            pares.append((y[t + k], previsto[k], float(pesquisa["Mediana"])))
    if not pares:
        raise ValueError("sem pesquisas do Focus cobrindo essas origens")
    real, modelo, consenso = (np.array(c) for c in zip(*pares))
    mae_modelo = float(np.mean(np.abs(modelo - real)))
    mae_focus = float(np.mean(np.abs(consenso - real)))
    return {
        "indicador_focus": INDICADOR_FOCUS[codigo],
        "pares": len(pares),
        "origens": origens,
        "mae_modelo": round(mae_modelo, 4),
        "mae_focus": round(mae_focus, 4),
        "focus_acerta_mais": mae_focus < mae_modelo,
        "aviso": "Amostra pequena: poucas origens e um período curto. Diferença pequena não é conclusiva.",
    }


def selic_por_reuniao() -> dict:
    """Mediana da Selic esperada por reunião do Copom (pesquisa mais recente de cada reunião),
    e a meta atual (SGS 432). A Selic não tem série mensal, então não entra no modelo."""
    filtro = f"Indicador eq 'Selic' and baseCalculo eq {BASE_CALCULO}"
    query = urlencode(
        {"$filter": filtro, "$orderby": "Data desc", "$top": 5000, "$format": "json"},
        quote_via=quote,
    )
    df = pd.DataFrame(get_json(f"{URL_SELIC}?{query}", timeout=60)["value"])
    if df.empty:  # sem pesquisas: mantém as colunas para as operações seguintes
        df = pd.DataFrame(columns=["Reuniao", "Data", "Mediana"])
    recentes = df.loc[df.groupby("Reuniao")["Data"].idxmax()]
    # shortcut: reuniões que já passaram param de receber pesquisas; mantém só as com pesquisa
    # nos últimos 35 dias. Upgrade: usar o calendário de reuniões do Copom.
    limite = (pd.Timestamp.today() - pd.Timedelta(days=35)).strftime("%Y-%m-%d")
    recentes = recentes[recentes["Data"] >= limite]
    reunioes = []
    for _, r in recentes.iterrows():
        n, ano = r["Reuniao"][1:].split("/")  # ex.: "R8/2028" -> 8 e 2028
        reunioes.append({
            "reuniao": r["Reuniao"],
            "mediana_pct_ano": float(r["Mediana"]),
            "data_pesquisa": r["Data"],
            "_ordem": (int(ano), int(n)),
        })
    reunioes.sort(key=lambda x: x.pop("_ordem"))
    hoje = pd.Timestamp.today()
    url_meta = URL_META_SELIC.format(
        ini=(hoje - pd.DateOffset(years=3)).strftime("%d/%m/%Y"), fim=hoje.strftime("%d/%m/%Y")
    )
    serie = get_json(url_meta, timeout=30)
    atual = serie[-1]["valor"]
    vigente_desde = serie[-1]["data"]
    for linha in reversed(serie):  # recua até o primeiro dia com esse valor
        if linha["valor"] != atual:
            break
        vigente_desde = linha["data"]
    meta = {"data": serie[-1]["data"], "valor_pct_ano": float(atual), "vigente_desde": vigente_desde}
    return {
        "meta_atual": meta,
        "reunioes": reunioes,
        "observacao": (
            "Cada reunião é um encontro do Copom, sem mês de efeito informado. "
            "NÃO converta reuniões em meses nem monte tabela mensal: a Selic muda por decisão do Copom "
            "e este servidor não tem calendário. Para pedido de projeção mensal ou de N meses da Selic, "
            "diga que não há projeção mensal disponível e apresente só as reuniões e as medianas."
        ),
    }
