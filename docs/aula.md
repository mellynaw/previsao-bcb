# Aula: um servidor MCP que consulta o Banco Central e faz projeções

Esta aula explica o projeto `previsao_bcb` do começo ao fim: o que é um servidor MCP, quais ferramentas ele expõe e por quê, os desafios que apareceram e como cada um foi resolvido, como testar e o que o projeto ainda não faz. Os trechos de código são do próprio repositório.

## 1. O que é um servidor MCP

MCP (Model Context Protocol) é um protocolo para um assistente de IA usar ferramentas externas. O servidor declara funções com nome, descrição e parâmetros. O cliente (aqui, o Claude Code) mostra essas funções ao modelo. Quando o modelo acha que precisa de uma delas, ele pede a chamada, o servidor executa e devolve o resultado.

Em código, uma ferramenta é só uma função Python com um decorador:

```python
mcp = FastMCP("previsao_bcb")

@mcp.tool()
def listar_series() -> list[dict]:
    ...
```

A descrição usada pelo modelo vem da docstring. Por isso ela importa tanto: é com ela que o modelo decide qual ferramenta chamar.

Neste projeto, o servidor roda por stdio: o cliente sobe um processo, conversa com ele pela entrada e saída padrão e o encerra ao fechar a sessão. Não há servidor web nem banco de dados.

## 2. A arquitetura em uma página

```
Pessoa ──► Claude Code ──stdio──► server.py (ferramentas)
                                    │
                    ┌───────────────┼────────────────┐
                    ▼               ▼                ▼
                 bcb.py        previsao.py       focus.py
              (API do SGS)   (ARIMA, backtest,  (Boletim Focus,
                               registro)         Olinda)
                                    │
                                    ▼
                          saidas/previsoes.csv
```

- `src/bcb.py`: acesso HTTP à API do BCB, com nova tentativa e mensagens de erro em português.
- `src/previsao.py`: ajuste do ARIMA, backtest contra repetir o último valor, registro e avaliação das previsões.
- `src/focus.py`: consenso do Boletim Focus, comparação com a projeção e backtest contra o Focus.
- `src/server.py`: as ferramentas MCP. Ele só junta as peças acima e cuida do cache e das datas.

## 3. As ferramentas, uma por uma

A ordem abaixo é a de uso típico. O critério de cada uma é o mesmo: devolver um dado verificável e deixar a conta para quem for mais adequado.

| Ferramenta | O que faz | Por que existe |
|---|---|---|
| `listar_series` | Lista as séries conhecidas (1, 11, 189, 432, 433), com nome e unidade. | O modelo precisa do código e da unidade antes de consultar. Outros códigos do SGS também funcionam, só sem nome. |
| `consultar_serie` | Devolve os últimos valores (`ultimos`, de 1 a 100) ou um período (`data_inicial`, `data_final`). Com `agregacao="mensal"`, um valor por mês. | Os dados brutos saem do BCB sem intermediário. A agregação mensal reduz o volume quando a série é diária. |
| `resumir_serie` | Média, mínimo e máximo com datas, primeiro e último valor de um período. | A média de um período é a pergunta mais comum. Devolver o número pronto evita erro de conta. |
| `prever_serie` | Projeção mensal de 1 a 12 meses, com ARIMA escolhido por AIC, intervalo de 80% e backtest. Grava a previsão no registro. Recusa a Selic. | Dá uma estimativa com a medida de incerteza e com a comparação honesta. |
| `comparar_focus` | Coloca a projeção lado a lado com a mediana do Boletim Focus para IPCA (433) e câmbio (1). | O Focus é a referência que o mercado usa. Um modelo simples precisa ser comparado com ela. |
| `backtest_contra_focus` | Mede o erro do modelo e o do Focus nos mesmos meses passados. | Responde se o modelo ganha do Focus no passado, não só se a projeção parece razoável. É lento, por isso é uma ferramenta à parte. |
| `expectativa_selic` | Selic esperada pelo Focus para cada reunião do Copom, com a meta atual e a data em que entrou em vigor. | A Selic muda por decisão, não por tendência. Projetar mês a mês não faz sentido, então a ferramenta lê a expectativa por reunião. |
| `listar_previsoes` | Resumo do registro: quantas previsões, de quais séries, de quais datas, quantas já avaliadas. | Mostra o estado do registro sem abrir o CSV. |
| `avaliar_previsoes` | Compara as previsões gravadas com os valores já publicados: erro médio e cobertura do intervalo de 80%. | Só uma previsão anotada antes do fato pode ser julgada depois. |

Um detalhe que vale a aula: a ferramenta `prever_serie` tem limite de 12 meses, e `expectativa_selic` existe justamente porque a Selic não recebe projeção mensal. Recusar uma pergunta é parte do desenho, não um erro.

## 4. Os desafios

### 4.1 A API só aceita janelas de 10 anos

A API do SGS recusa consultas de período longo. A solução foi quebrar o período em janelas de 3.600 dias e juntar os resultados:

```python
def _buscar_periodo(codigo, inicio, fim):
    dados = []
    atual = inicio
    while atual <= fim:
        ate = min(fim, atual + datetime.timedelta(days=JANELA_DIAS - 1))
        ...
        dados.extend(bcb.get_json(url, timeout=30))
        atual = ate + datetime.timedelta(days=1)
    return dados
```

O trade-off: as janelas não se alinham a anos de calendário. Isso está marcado no código como `shortcut`, com o caminho para melhorar.

### 4.2 `ultimos` acima de 10 dá erro em séries diárias

Para séries diárias, a API responde erro quando o pedido de `ultimos` passa de cerca de 10. O código pede um período generoso (40 dias por valor) e fica com os últimos. Também é um `shortcut`, marcado no código.

### 4.3 Código inexistente vira timeout

A API não responde com 404 para um código de série que não existe. Ela demora e cai em timeout. A mensagem de erro, por isso, cita o código: "se o código da série estiver errado, ela também não responde: confira o código". Foram duas tentativas com pausa de um segundo (`TENTATIVAS = 2`) para não confundir uma falha passageira com um código errado.

### 4.4 O mês em andamento é parcial

Uma série diária ou mensal do mês corrente ainda não fechou. Entrar no modelo puxaria a previsão para um valor incompleto. Por isso `buscar_mensal` descarta o mês em andamento antes de ajustar o modelo.

### 4.5 Qual ARIMA usar

Não há um ARIMA certo para todas as séries. A solução foi uma grade pequena, com p de 0 a 2, d de 0 a 1 e q de 0 a 2, e ficar com o menor AIC. Modelos que não convergem são ignorados, com `try/except`. O custo é o tempo de ajuste, que motivou o cache do dia.

### 4.6 Um modelo que parece bom pode não ser

Esse é o desafio mais importante do projeto. Um intervalo de 80% bonito não diz que a previsão ganha de nada. Por isso o backtest compara o modelo com o modelo mais ingênuo: repetir o último valor. A função devolve o resultado como dado:

```python
mae_modelo = float(np.mean(erros_modelo))
mae_ingenuo = float(np.mean(erros_ingenuo))
...
"modelo_bate_ingenuo": mae_modelo < mae_ingenuo,
```

Quando o modelo não ganha, a ferramenta diz isso. O aviso sai em toda projeção, dizendo que a análise só olha a própria série.

### 4.7 A comparação com o Focus tem uma inferência

O Focus tem um campo `baseCalculo`. O código usa `1`, que segundo o FAQ do BCB corresponde às expectativas dos últimos 30 dias. O FAQ não nomeia o campo, então essa correspondência é uma inferência. O código diz isso no comentário e indica como voltar ao painel completo (`BASE_CALCULO = 0`). Num projeto de estatística, uma premissa escondida é o erro mais caro, então ela ficou escrita.

### 4.8 Previsão registrada não pode ser reescrita

`avaliar_previsoes` só tem valor se a previsão foi feita antes do resultado. Por isso `registrar` grava cada previsão com a data de emissão e não duplica a mesma previsão no mesmo dia. A chave é `emitida_em, codigo, mes_previsto`.

### 4.9 Cache que não pode vazar de um dia para outro

As séries mudam uma vez por dia, e o ajuste do modelo é lento. O cache guarda resultados do dia atual e apaga as entradas de outros dias:

```python
def _cache_do_dia(chave, calcular):
    hoje = datetime.date.today()
    for k in [k for k in _CACHE if k[0] != hoje]:
        del _CACHE[k]
    ...
```

O cache vale só para o processo atual. Cada sessão do Claude Code sobe um servidor novo, então ele some ao fechar a sessão.

## 5. Como testar

```bash
cd previsao-bcb
uv sync
uv run pytest
```

Os 30 testes rodam offline, com exceção do de integração, que precisa de internet. Para testar as ferramentas de verdade, o arquivo `docs/perguntas_de_teste.md` tem perguntas com o comportamento esperado, para serem feitas numa sessão nova do Claude Code.

Um cuidado ao testar: ferramentas que gravam (como `prever_serie`) alteram `saidas/previsoes.csv`. Numa sessão de teste, o registro muda, e isso é esperado.

## 6. O que ainda não faz

- A projeção só olha a própria série. Não considera política monetária, câmbio, preços administrados nem choques.
- Não há projeção mensal da Selic. Para a Selic, use `expectativa_selic`.
- O cache some ao fechar a sessão.
- O Focus mensal existe só para IPCA e câmbio.
- A avaliação real das previsões depende de os meses serem publicados. Até lá, `avaliar_previsoes` mostra zero avaliadas.

## 7. Exercícios

1. Abra `src/previsao.py` e troque a grade do ARIMA para `p` de 0 a 3. O que muda no tempo de ajuste e no AIC escolhido para o IPCA? Rode os testes depois.
2. Por que `consultar_serie` com `agregacao="mensal"` usa o último valor de cada mês, e não a média? Quando a média faria mais sentido?
3. Escreva uma pergunta que o modelo deveria recusar e confirme, com a docstring da ferramenta, se a recusa está prevista.
4. O `BASE_CALCULO` está em 1. Qual seria o efeito de usar 0 na comparação com o Focus? Que outro teste você faria antes de trocar?
5. Por que `backtest_contra_focus` é separado de `comparar_focus`? Pense no custo de cada uma.
