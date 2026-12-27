# previsao_bcb

Servidor [MCP](https://modelcontextprotocol.io) que dá a um assistente de IA acesso a séries do Banco Central (SGS), a projeções estatísticas com backtest e à comparação com o Boletim Focus. Não tem relação com o Banco Central: só consome as APIs públicas dele.

## Requisitos

- [uv](https://docs.astral.sh/uv/), que instala o Python 3.12+ e as dependências sozinho.
- Acesso à internet para as APIs do BCB (`api.bcb.gov.br` e `olinda.bcb.gov.br`). Nenhuma chave é necessária.

## Instalação

```bash
git clone https://github.com/mellynaw/previsao-bcb.git
cd previsao-bcb
uv sync
uv run pytest        # 30 testes; o de integração precisa de internet
```

## Uso com Claude Code

Registre o servidor uma vez, trocando o caminho pela pasta onde você clonou o projeto:

```bash
claude mcp add previsao-bcb -- uv --directory /caminho/para/previsao-bcb run python src/server.py
```

Abra uma sessão nova do Claude Code e faça perguntas em linguagem natural, por exemplo "qual foi a média do dólar em outubro de 2026?". Perguntas de teste estão em `docs/perguntas_de_teste.md`.

## Uso com outro cliente MCP

Qualquer cliente que aceite servidores MCP por stdio pode usar a mesma configuração. Exemplo de formato `mcpServers`:

```json
{
  "mcpServers": {
    "previsao-bcb": {
      "command": "uv",
      "args": ["--directory", "/caminho/para/previsao-bcb", "run", "python", "src/server.py"]
    }
  }
}
```

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `listar_series` | Séries conhecidas, com nome e unidade. Outros códigos do SGS também funcionam. |
| `consultar_serie` | Últimos valores (`ultimos`, de 1 a 100) ou um período (`data_inicial`, `data_final`, AAAA-MM-DD). Com `agregacao="mensal"`, devolve o último valor de cada mês. |
| `resumir_serie` | Média, mínimo e máximo com datas, primeiro e último valor de um período. |
| `prever_serie` | Projeção mensal de 1 a 12 meses, com ARIMA escolhido por AIC, intervalo de 80% e backtest contra repetir o último valor. Grava a previsão no registro. Recusa a Selic. |
| `comparar_focus` | Compara a projeção com a mediana do Boletim Focus para IPCA (433) e câmbio (1). |
| `backtest_contra_focus` | Mede o erro do modelo e o do Focus nos mesmos meses passados (IPCA e câmbio). Lento. |
| `expectativa_selic` | Selic esperada pelo Focus por reunião do Copom, com a meta atual e a data em que entrou em vigor. |
| `listar_previsoes` | Resumo do registro de previsões gravadas. |
| `avaliar_previsoes` | Compara previsões gravadas com os valores já publicados: erro médio e cobertura do intervalo de 80%. |

Códigos úteis: `11` Selic diária (% ao dia), `432` meta Selic (% ao ano), `433` IPCA mensal (% ao mês), `1` dólar venda (R$ por US$).

## Limitações

- **Projeção estatística só olha a própria série.** Não considera política monetária, câmbio, preços administrados nem choques. No teste com o IPCA, o erro médio do modelo ficou perto do erro do Boletim Focus e acima dele, numa amostra pequena. Não use a projeção sozinha para decidir.
- **Selic sem projeção mensal.** A taxa muda por decisão do Copom, e o projeto não tem o calendário das reuniões. Para a Selic, use `expectativa_selic`.
- **Dependência das APIs do BCB.** Quando o BCB está instável, as ferramentas devolvem erro. Para códigos inexistentes, a API não responde, e a mensagem do servidor orienta a conferir o código.
- **Cache só durante a sessão.** Cada sessão do cliente sobe um servidor novo, então o cache some ao fechar.
- **Metadados parciais.** Nome e unidade estão conferidos para 1, 11, 432 e 433. Para o IGP-M (189), a unidade foi inferida dos valores.
- **Focus mensal só para IPCA e câmbio.** A mediana por reunião da Selic é outra consulta, sem calendário.
- **Interpretação do `baseCalculo` é inferência.** O código usa `1` (expectativas dos últimos 30 dias), com base no FAQ do BCB. Para o painel completo, troque `BASE_CALCULO` em `src/focus.py`.

## Estrutura

```
src/server.py     ferramentas MCP
src/bcb.py        acesso à API do BCB, erros e nova tentativa, nomes das séries
src/previsao.py   ARIMA, backtest, registro e avaliação das previsões
src/focus.py      Boletim Focus: mensal, Selic por reunião e backtest contra o Focus
tests/            testes automatizados
docs/             perguntas para teste manual
```

## Licença

MIT. Veja `LICENSE`.

Última atualização: 2026-12-27
