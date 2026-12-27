"""Projeção estatística de séries do SGS: ARIMA escolhido por AIC, com backtest."""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.arima.model import ARIMA

from bcb import get_json

URL_HIST = (
    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
    "?formato=json&dataInicial={ini}&dataFinal={fim}"
)
MIN_PONTOS = 48  # meses de histórico exigidos
ORIGENS_BACKTEST = 12  # quantas janelas passadas testar
AVISO = (
    "Projeção estatística, só com a própria série. Não considera decisões de "
    "política monetária nem choques. Compare com o Boletim Focus."
)


def buscar_mensal(codigo: int, meses: int) -> pd.Series:
    fim = pd.Timestamp.today().normalize()
    ini = fim - pd.DateOffset(months=meses)
    url = URL_HIST.format(codigo=codigo, ini=ini.strftime("%d/%m/%Y"), fim=fim.strftime("%d/%m/%Y"))
    df = pd.DataFrame(get_json(url, timeout=30))
    datas = pd.to_datetime(df["data"], format="%d/%m/%Y")
    s = para_mensal(datas, df["valor"].astype(float).to_numpy())
    # o mês em andamento é parcial: não entra no modelo
    return s[s.index < pd.Timestamp.today().to_period("M")]


def para_mensal(datas: pd.DatetimeIndex, valores: np.ndarray) -> pd.Series:
    """Série diária vira o último valor de cada mês. Série mensal passa direto."""
    s = pd.Series(valores, index=pd.DatetimeIndex(datas).to_period("M"))
    return s.groupby(level=0).last()


def ajustar(y: np.ndarray):
    """Testa uma grade pequena de ARIMA(p, d, q) e fica com o menor AIC."""
    melhor, ordem_melhor = None, None
    for p in range(3):
        for d in range(2):
            for q in range(3):
                tendencia = "c" if d == 0 else "n"
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        res = ARIMA(y, order=(p, d, q), trend=tendencia).fit()
                except Exception:
                    continue
                if melhor is None or res.aic < melhor.aic:
                    melhor, ordem_melhor = res, (p, d, q)
    if melhor is None:
        raise RuntimeError("nenhum modelo ajustou essa série")
    return melhor, ordem_melhor


def backtest(y: np.ndarray, horizonte: int) -> dict:
    """Compara o modelo com repetir o último valor, em janelas do passado."""
    erros_modelo, erros_ingenuo = [], []
    inicio = len(y) - horizonte - ORIGENS_BACKTEST + 1
    for t in range(inicio, len(y) - horizonte + 1):
        treino, real = y[:t], y[t : t + horizonte]
        res, _ = ajustar(treino)
        previsto = np.asarray(res.get_forecast(horizonte).predicted_mean)
        erros_modelo.append(np.mean(np.abs(previsto - real)))
        erros_ingenuo.append(np.mean(np.abs(treino[-1] - real)))
    mae_modelo = float(np.mean(erros_modelo))
    mae_ingenuo = float(np.mean(erros_ingenuo))
    return {
        "origens": ORIGENS_BACKTEST,
        "mae_modelo": round(mae_modelo, 4),
        "mae_ingenuo": round(mae_ingenuo, 4),
        "modelo_bate_ingenuo": mae_modelo < mae_ingenuo,
    }


def prever_serie(s: pd.Series, horizonte: int) -> dict:
    if len(s) < MIN_PONTOS:
        raise ValueError(f"histórico com {len(s)} meses; o mínimo é {MIN_PONTOS}")
    y = s.to_numpy(dtype=float)
    res, ordem = ajustar(y)
    fc = res.get_forecast(horizonte)
    media = np.asarray(fc.predicted_mean)
    ic80 = np.asarray(fc.conf_int(alpha=0.2))  # intervalo de 80%
    meses = pd.period_range(s.index[-1] + 1, periods=horizonte, freq="M")
    return {
        "ultimo_mes": str(s.index[-1]),
        "modelo": f"ARIMA{ordem}",
        "previsao": [
            {"mes": str(m), "valor": round(float(v), 4), "ic80": [round(float(lo), 4), round(float(hi), 4)]}
            for m, v, (lo, hi) in zip(meses, media, ic80)
        ],
        "backtest": backtest(y, horizonte),
        "aviso": AVISO,
    }


def prever(codigo: int, horizonte: int = 6, meses: int = 60) -> dict:
    return prever_serie(buscar_mensal(codigo, meses), horizonte)


# Registro das previsões e avaliação contra o que foi publicado depois.
CAMINHO_REGISTRO = Path(__file__).resolve().parents[1] / "saidas" / "previsoes.csv"
CHAVE = ["emitida_em", "codigo", "mes_previsto"]
CAMPOS = [
    "emitida_em", "codigo", "modelo", "mes_previsto", "valor_previsto",
    "ic80_inf", "ic80_sup", "real", "erro_abs", "dentro_ic80",
]


def registrar(codigo: int, resultado: dict, caminho: Path = CAMINHO_REGISTRO) -> int:
    """Grava cada previsão feita hoje. Repetir a mesma previsão no mesmo dia não duplica."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    hoje = pd.Timestamp.today().strftime("%Y-%m-%d")
    novas = pd.DataFrame(
        [
            {
                "emitida_em": hoje, "codigo": codigo, "modelo": resultado["modelo"],
                "mes_previsto": p["mes"], "valor_previsto": p["valor"],
                "ic80_inf": p["ic80"][0], "ic80_sup": p["ic80"][1],
                "real": None, "erro_abs": None, "dentro_ic80": None,
            }
            for p in resultado["previsao"]
        ],
        columns=CAMPOS,
    )
    if caminho.exists():
        existentes = pd.read_csv(caminho, dtype={"mes_previsto": str})
        chaves = set(map(tuple, existentes[CHAVE].astype(str).values))
        novas = novas[[tuple(k) not in chaves for k in novas[CHAVE].astype(str).values]]
        novas.to_csv(caminho, mode="a", header=False, index=False)
    else:
        novas.to_csv(caminho, index=False)
    return len(novas)


def listar(caminho: Path = CAMINHO_REGISTRO) -> dict:
    """Resumo do registro de previsões: quantas, de quais séries, de quando e quantas avaliadas."""
    if not caminho.exists():
        return {"total": 0, "por_serie": []}
    df = pd.read_csv(caminho, dtype={"mes_previsto": str})
    por_serie = []
    for codigo, grupo in df.groupby("codigo"):
        por_serie.append({
            "codigo": int(codigo),
            "previsoes_gravadas": len(grupo),
            "datas_de_emissao": sorted(grupo["emitida_em"].unique()),
            "meses_previstos": [grupo["mes_previsto"].min(), grupo["mes_previsto"].max()],
            "avaliadas": int(grupo["real"].notna().sum()),
        })
    return {"total": len(df), "por_serie": por_serie}


def avaliar(caminho: Path = CAMINHO_REGISTRO, buscar=buscar_mensal) -> dict:
    """Preenche o valor real dos meses já publicados e resume o erro por série."""
    if not caminho.exists():
        return {"avaliadas": 0, "mensagem": "nenhuma previsão registrada"}
    df = pd.read_csv(caminho, dtype={"mes_previsto": str})
    df["dentro_ic80"] = df["dentro_ic80"].astype(object)  # coluna vazia lê como float
    for codigo in df["codigo"].unique():
        pendentes = df[(df["codigo"] == codigo) & df["real"].isna()]
        if pendentes.empty:
            continue
        meses_atras = (pd.Timestamp.today().to_period("M") - pd.Period(pendentes["mes_previsto"].min(), "M")).n
        reais = buscar(int(codigo), min(120, max(60, meses_atras + 2))).to_dict()
        for i, linha in pendentes.iterrows():
            mes = pd.Period(linha["mes_previsto"], freq="M")
            if mes in reais:
                real = float(reais[mes])
                df.at[i, "real"] = real
                df.at[i, "erro_abs"] = round(abs(linha["valor_previsto"] - real), 4)
                df.at[i, "dentro_ic80"] = bool(linha["ic80_inf"] <= real <= linha["ic80_sup"])
    df.to_csv(caminho, index=False)

    feitas = df[df["real"].notna()]
    por_serie = {}
    for codigo, grupo in feitas.groupby("codigo"):
        por_serie[int(codigo)] = {
            "avaliadas": len(grupo),
            "erro_medio_abs": round(float(grupo["erro_abs"].mean()), 4),
            "cobertura_ic80": round(float(grupo["dentro_ic80"].astype(bool).mean()), 3),
        }
    return {"avaliadas": len(feitas), "por_serie": por_serie}
