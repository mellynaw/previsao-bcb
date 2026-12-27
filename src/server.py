"""Servidor MCP: séries temporais do Banco Central (SGS), consulta, resumo e previsão."""

import datetime

import numpy as np
import pandas as pd
from mcp.server.fastmcp import FastMCP

import bcb
import focus
import previsao

URL_SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados/ultimos/{ultimos}?formato=json"
URL_SGS_PERIODO = (
    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
    "?formato=json&dataInicial={ini}&dataFinal={fim}"
)
# A API limita cada consulta a 10 anos. Janelas de 3600 dias ficam abaixo disso.
# shortcut: janelas fixas de 3600 dias, sem alinhar a anos de calendário.
JANELA_DIAS = 3600

mcp = FastMCP("previsao_bcb")


# Cache do dia: as séries do BCB mudam uma vez por dia, e o ajuste do modelo é lento.
# Vale só para o processo atual (cada sessão do Claude sobe o próprio servidor).
_CACHE: dict = {}


def _cache_do_dia(chave: tuple, calcular):
    hoje = datetime.date.today()
    for k in [k for k in _CACHE if k[0] != hoje]:
        del _CACHE[k]
    completa = (hoje, *chave)
    if completa not in _CACHE:
        _CACHE[completa] = calcular()
    return _CACHE[completa]


def _data(texto: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(texto)
    except ValueError:
        raise ValueError(f"data '{texto}' inválida; use AAAA-MM-DD") from None


def _buscar_periodo(codigo: int, inicio: datetime.date, fim: datetime.date) -> list[dict]:
    """Busca o período em janelas de até JANELA_DIAS, sem limite de tamanho para o chamador."""
    dados = []
    atual = inicio
    while atual <= fim:
        ate = min(fim, atual + datetime.timedelta(days=JANELA_DIAS - 1))
        url = URL_SGS_PERIODO.format(
            codigo=codigo, ini=atual.strftime("%d/%m/%Y"), fim=ate.strftime("%d/%m/%Y")
        )
        dados.extend(bcb.get_json(url, timeout=30))
        atual = ate + datetime.timedelta(days=1)
    return dados


def _periodo(data_inicial: str, data_final: str | None) -> tuple[datetime.date, datetime.date]:
    inicio = _data(data_inicial)
    fim = _data(data_final) if data_final else datetime.date.today()
    if inicio > fim:
        raise ValueError("data_inicial é posterior a data_final")
    return inicio, fim


@mcp.tool()
def consultar_serie(
    codigo: int,
    ultimos: int = 10,
    data_inicial: str | None = None,
    data_final: str | None = None,
    agregacao: str | None = None,
) -> list[dict]:
    """Retorna valores de uma série do SGS do Banco Central.

    Sem data_inicial, devolve os últimos `ultimos` valores (1 a 100). Com data_inicial
    (AAAA-MM-DD), devolve o período até data_final (padrão: hoje), sem limite de
    tamanho, e ignora `ultimos`. Com agregacao="mensal", devolve um valor por mês
    (o último do mês, para séries diárias), o que reduz o volume de dados.
    Códigos úteis: 11 = Selic diária (% ao dia), 433 = IPCA mensal (%),
    1 = dólar americano venda (R$). Valores vêm como texto, sem agregação.
    """
    if codigo <= 0:
        raise ValueError("codigo deve ser um inteiro positivo")
    if agregacao not in (None, "mensal"):
        raise ValueError("agregacao deve ser None ou 'mensal'")
    if data_inicial is None:
        if not 1 <= ultimos <= 100:
            raise ValueError("ultimos deve estar entre 1 e 100")
        if ultimos <= 10:
            return bcb.get_json(URL_SGS.format(codigo=codigo, ultimos=ultimos), timeout=15)
        # shortcut: a API responde 400 para séries diárias com "ultimos" acima de ~10. Acima disso,
        # busca um período generoso e fica com os últimos. Upgrade: usar o endpoint de períodos sempre.
        fim = datetime.date.today()
        inicio = fim - datetime.timedelta(days=ultimos * 40)
        return _buscar_periodo(codigo, inicio, fim)[-ultimos:]
    inicio, fim = _periodo(data_inicial, data_final)
    dados = _buscar_periodo(codigo, inicio, fim)
    if agregacao is None or not dados:
        return dados
    s = previsao.para_mensal(
        pd.to_datetime([d["data"] for d in dados], format="%d/%m/%Y"),
        np.array([float(d["valor"]) for d in dados]),
    )
    return [{"mes": str(mes), "valor": round(float(v), 6)} for mes, v in s.items()]


@mcp.tool()
def listar_series() -> list[dict]:
    """Lista as séries com nome e unidade. Códigos fora desta lista também funcionam."""
    return [bcb.info(codigo) for codigo in bcb.SERIES]


@mcp.tool()
def resumir_serie(codigo: int, data_inicial: str, data_final: str | None = None) -> dict:
    """Resume uma série num período: média, mínimo e máximo com as datas, primeiro e último valor.

    Use quando a média sozinha esconderia a variação (ex.: câmbio que sobe e cai no mês).
    Mesmo período sem limite de tamanho que consultar_serie.
    """
    if codigo <= 0:
        raise ValueError("codigo deve ser um inteiro positivo")
    inicio, fim = _periodo(data_inicial, data_final)
    pares = [(d["data"], float(d["valor"])) for d in _buscar_periodo(codigo, inicio, fim)]
    if not pares:
        raise ValueError("sem dados nesse período")
    valores = [v for _, v in pares]
    return {
        **bcb.info(codigo),
        "periodo": [pares[0][0], pares[-1][0]],
        "n": len(pares),
        "media": round(sum(valores) / len(valores), 4),
        "minimo": {"data": min(pares, key=lambda p: p[1])[0], "valor": min(valores)},
        "maximo": {"data": max(pares, key=lambda p: p[1])[0], "valor": max(valores)},
        "primeiro": {"data": pares[0][0], "valor": pares[0][1]},
        "ultimo": {"data": pares[-1][0], "valor": pares[-1][1]},
    }


@mcp.tool()
def prever_serie(codigo: int, horizonte_meses: int = 6) -> dict:
    """Projeta uma série mensal do SGS para os próximos meses (ARIMA escolhido por AIC).

    Parâmetros: codigo (ex.: 433 IPCA, 1 dólar) e horizonte_meses (1 a 12, padrão 6).
    Não há parâmetro de indicador nem de horizonte com outro nome.
    Devolve a previsão com intervalo de 80% e um backtest: o erro médio do modelo
    comparado a repetir o último valor, em janelas do passado. Série diária
    (ex.: 1 = dólar) é reduzida ao último valor de cada mês. Usa 60 meses de histórico.
    """
    if codigo <= 0:
        raise ValueError("codigo deve ser um inteiro positivo")
    if not 1 <= horizonte_meses <= 12:
        raise ValueError("horizonte_meses deve estar entre 1 e 12")
    if codigo in (11, 432):
        raise ValueError("a Selic não tem projeção estatística: muda por decisão do Copom. Use expectativa_selic")
    resultado = _cache_do_dia(("prever", codigo, horizonte_meses), lambda: previsao.prever(codigo, horizonte_meses))
    previsao.registrar(codigo, resultado)
    return {**bcb.info(codigo), **resultado}


@mcp.tool()
def comparar_focus(codigo: int, horizonte_meses: int = 6) -> dict:
    """Compara a previsão estatística com a mediana do Boletim Focus para o mesmo mês.

    Parâmetros: codigo (433 ou 1) e horizonte_meses (1 a 12, padrão 6). Não recebe indicador.
    Só existe para IPCA (433) e dólar (1, indicador Câmbio). Não grava no registro
    de previsões: a previsão é recalculada apenas para a comparação.
    """
    if codigo <= 0:
        raise ValueError("codigo deve ser um inteiro positivo")
    if not 1 <= horizonte_meses <= 12:
        raise ValueError("horizonte_meses deve estar entre 1 e 12")
    resultado = _cache_do_dia(("prever", codigo, horizonte_meses), lambda: previsao.prever(codigo, horizonte_meses))
    return focus.comparar(focus.consenso_mensal(codigo), resultado, codigo)


@mcp.tool()
def expectativa_selic() -> dict:
    """Selic esperada pelo mercado (Boletim Focus) para cada reunião do Copom, e a meta atual.

    Não há projeção mensal nem modelo para a Selic: devolve só reuniões, medianas, meta e
    data de vigência. Não converter reuniões em meses. Não recebe parâmetros.
    """
    return focus.selic_por_reuniao()


@mcp.tool()
def backtest_contra_focus(codigo: int, horizonte_meses: int = 6) -> dict:
    """Mede se o modelo ou o Boletim Focus errou menos nos mesmos meses passados.

    Parâmetros: codigo (433 ou 1) e horizonte_meses (1 a 12, padrão 6).
    Só existe para IPCA (433) e dólar (1). Usa 12 origens e pesquisas do Focus desde 2025.
    Lento: refaz o ajuste do modelo em cada origem (dezenas de segundos).
    """
    if codigo <= 0:
        raise ValueError("codigo deve ser um inteiro positivo")
    if not 1 <= horizonte_meses <= 12:
        raise ValueError("horizonte_meses deve estar entre 1 e 12")
    return _cache_do_dia(
        ("backtest", codigo, horizonte_meses),
        lambda: focus.backtest_contra_focus(codigo, previsao.buscar_mensal(codigo, 60), horizonte_meses),
    )


@mcp.tool()
def listar_previsoes() -> dict:
    """Mostra o registro de previsões gravadas: por série, datas de emissão, meses previstos
    e quantas já foram avaliadas. Não recebe parâmetros e não consulta a API do BCB."""
    return previsao.listar()


@mcp.tool()
def avaliar_previsoes() -> dict:
    """Compara as previsões registradas com os valores já publicados. Não recebe parâmetros.

    Devolve, por série, o número de meses avaliados, o erro médio absoluto e a
    fração de valores reais que caíram dentro do intervalo de 80%. Idempotente.
    """
    return previsao.avaliar()


if __name__ == "__main__":
    mcp.run()
