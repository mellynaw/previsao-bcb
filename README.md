# previsao_bcb

Servidor MCP que expõe séries temporais do Banco Central (SGS) como ferramenta para o Claude.

## Como rodar

```bash
cd ~/projetos_claude/mcp_bcb_sgs
uv run python src/server.py   # sobe o servidor via stdio
uv run pytest                  # testes (o de integração precisa de internet)
```

Registrar no Claude Code (rodar uma vez):

```bash
claude mcp add previsao-bcb -- uv --directory /caminho/para/mcp_bcb_sgs run python src/server.py
```

## Testes manuais

Perguntas para testar numa conversa real: `docs/perguntas_de_teste.md`.

## Ferramenta

- `consultar_serie(codigo, ultimos=10)`: devolve os últimos valores da série.
  - `11`: Selic diária (% ao dia)
  - `433`: IPCA mensal (%)
  - `1`: dólar americano venda (R$)

## Estado atual

- Pronto e testado (30 testes, passando):
  - `consultar_serie`: últimos valores de uma série (acima de 10, busca por período, porque o BCB responde 400 para séries diárias com `ultimos` alto), ou um período com `data_inicial` e `data_final` (AAAA-MM-DD). Períodos longos são divididos em janelas de 3600 dias automaticamente.
  - `prever_serie` recusa Selic (11 e 432): não há projeção estatística para ela. Projeção de 1 a 12 meses com ARIMA escolhido por AIC (grade pequena), intervalo de 80% e backtest contra repetir o último valor. Cada previsão é gravada em `saidas/previsoes.csv`.
  - `listar_series`: séries conhecidas, com nome e unidade. Respostas de `resumir_serie` e `prever_serie` também trazem nome e unidade.
  - Erros: código inexistente vira mensagem clara (a API do BCB não responde para esses casos), com uma nova tentativa em falhas passageiras.
  - `backtest_contra_focus`: erro do modelo e do Focus nos mesmos meses passados (IPCA e dólar). Resultado IPCA: modelo 0,25 p.p., Focus 0,23 p.p., em 72 pares.
  - Cache do dia no processo: `prever_serie`, `comparar_focus` e `backtest_contra_focus` não refazem o cálculo na mesma sessão.
  - `consultar_serie` aceita `agregacao="mensal"` (último valor do mês) para reduzir o volume.
  - `expectativa_selic`: Selic esperada pelo Focus por reunião do Copom, com a meta atual (SGS 432) e a data em que ela entrou em vigor. Sem modelo e sem mês atribuído às reuniões.
  - `listar_previsoes`: resumo do registro de previsões gravadas (quantas, de quais séries, de quando, quantas avaliadas).
  - `resumir_serie`: média, mínimo e máximo com datas, primeiro e último valor de um período. Use quando a média esconde a variação.
  - `comparar_focus`: confronta a previsão com a mediana do Boletim Focus para IPCA (433) e câmbio (1), com a data da pesquisa de cada mês. Não grava no registro.
  - `avaliar_previsoes`: preenche o valor real dos meses já publicados e mostra erro médio e cobertura do intervalo de 80% por série.
- Exemplo real: IPCA (433) com modelo ARIMA(2,0,2); no backtest bateu o ingênuo. Dólar (1) escolheu passeio aleatório, e o backtest empatou com o ingênuo, como esperado.
- Decisões:
  - Python com `mcp<2` (v1, FastMCP). A v2 do SDK renomeou a API.
  - Séries diárias viram o último valor de cada mês. O mês em andamento fica fora, porque é parcial.
  - Histórico fixo de 60 meses, mínimo de 48.
  - O modelo não aprende com os erros. Ele só é refeito com os dados mais recentes a cada chamada. A avaliação é o insumo para decidir ajustes futuros, e com dados mensais leva anos para virar amostra confiável.
  - Valores de `consultar_serie` vêm como texto, sem conversão.
  - Armadilha: `awk` com locale pt_BR lê `5.2079` como `5` e erra a média. Use `LC_ALL=C awk` ou a ferramenta `resumir_serie`.
- Pendências:
  - Focus mensal: só IPCA e câmbio. A Selic tem expectativa por reunião (ferramenta `expectativa_selic`).
  - `baseCalculo`: passei de `0` para `1`. O FAQ 13 do BCB diz que as estatísticas só usam expectativas dos últimos 30 dias (item 8). O campo não é nomeado no FAQ, então a correspondência é inferência [Provável]. Para voltar, troque `BASE_CALCULO` em `src/focus.py`. No IPCA de dez/2026, a mediana muda de 0,70 para 0,72.
  - Selic no Focus: só reuniões com pesquisa nos últimos 35 dias. Sem calendário do Copom.
  - Sazonalidade testada: um termo sazonal AR(12) no ARIMA não mudou o backtest do IPCA (0,2468 com e sem). Com 60 meses há só 5 ciclos anuais, então o teste é fraco.
  - Nomes e unidades conferidos: 432 e 11 pelo cadastro do BCB; 1 e 433 pelos valores; 189 pelo nome, unidade inferida.
  - Testar a previsão e a avaliação numa conversa real com o Claude. A primeira avaliação com dados só aparece quando os meses previstos forem publicados.
  - Cache entre sessões (hoje o cache some quando a sessão fecha). Previsão leva cerca de 2 s na primeira chamada.
  - Sem `git init` ainda.

Última atualização: 2026-12-27
