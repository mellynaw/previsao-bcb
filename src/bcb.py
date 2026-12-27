"""Acesso à API do BCB: erros em português e nova tentativa em falhas passageiras."""

import time

import httpx

# Séries conhecidas: código -> (nome, unidade). Outros códigos funcionam, sem nome.
# Conferidas em 2026-12-27: 432 e 11 pelo cadastro do dadosabertos.bcb.gov.br (unidades confirmadas);
# 1 e 433 pelos valores (magnitude e variação batem com o esperado); 189 pelo nome (IGP-M, FGV, mensal),
# a unidade é inferida dos valores (1,24 em 11/2026), não do cadastro.
SERIES = {
    1: ("Dólar americano venda", "R$ por US$"),
    11: ("Selic diária (taxa)", "% ao dia"),
    189: ("IGP-M (variação mensal)", "% ao mês"),
    432: ("Meta Selic definida pelo Copom", "% ao ano"),
    433: ("IPCA (variação mensal)", "% ao mês"),
}
TENTATIVAS = 2
PAUSA_S = 1
# shortcut: a API do BCB não responde (timeout) para códigos inexistentes, em vez de 404.
# Por isso a mensagem de timeout cita o código. Upgrade: validar contra o catálogo do BCB.


def info(codigo: int) -> dict:
    nome, unidade = SERIES.get(codigo, ("desconhecida", None))
    return {"codigo": codigo, "nome": nome, "unidade": unidade}


def get_json(url: str, timeout: float = 20):
    for tentativa in range(1, TENTATIVAS + 1):
        ultima = tentativa == TENTATIVAS
        try:
            resposta = httpx.get(url, timeout=timeout)
        except httpx.TimeoutException:
            if ultima:
                raise ValueError(
                    "a API do BCB não respondeu. Se o código da série estiver errado, "
                    "ela também não responde: confira o código."
                ) from None
            time.sleep(PAUSA_S)
            continue
        except httpx.TransportError:
            if ultima:
                raise RuntimeError("falha de conexão com a API do BCB") from None
            time.sleep(PAUSA_S)
            continue

        if resposta.status_code in (400, 404):
            raise ValueError(f"o BCB recusou a consulta (HTTP {resposta.status_code}): confira código e datas")
        if resposta.status_code == 429 or resposta.status_code >= 500:
            if ultima:
                raise RuntimeError(f"a API do BCB respondeu HTTP {resposta.status_code}; tente mais tarde")
            time.sleep(PAUSA_S)
            continue
        resposta.raise_for_status()
        return resposta.json()
