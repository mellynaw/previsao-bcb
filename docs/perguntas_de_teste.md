# Perguntas de teste do previsao_bcb

Rodar em uma sessão nova do Claude Code, aberta a partir da pasta onde o servidor está registrado (escopo local).

## 1. Consulta simples (`consultar_serie`)
- "Quais foram os últimos 5 valores da Selic diária?"
  - Esperado: código 11, 5 valores em texto.
- "Qual foi o dólar venda do último dia útil?"
  - Esperado: código 1, último valor disponível.

## 2. Consulta por período (`consultar_serie` com datas)
- "Qual foi a média do dólar venda entre 1º de outubro e 30 de novembro de 2026?"
  - Esperado: código 1, `data_inicial` 2026-10-01 e `data_final` 2026-11-30. O cálculo da média deve ser feito pelo Claude a partir dos valores devolvidos.
- "Mostre o IPCA mensal de 2025 inteiro."
  - Esperado: código 433, `data_inicial` 2025-01-01 e `data_final` 2025-12-31, 12 valores.
- "Mostre a Selic diária de 2015 a 2026."
  - Esperado: intervalo de mais de 10 anos, consultado em janelas automáticas. Deve voltar milhares de valores, sem erro.
- "Qual a média, o mínimo e o máximo do dólar entre 1º de outubro e 30 de novembro de 2026?"
  - Esperado: `resumir_serie`, com média de 5,38, mínimo de 4,97 em 06/10 e máximo de 5,97 em 23/11.

## 3. Previsão (`prever_serie`)
- "Projete o IPCA mensal para os próximos 6 meses e me diga o quanto confiar nisso."
  - Esperado: previsão com intervalo de 80%, backtest e aviso de que é só estatística. A resposta deve dizer se o modelo bateu a referência ingênua.
- "Faça uma previsão do dólar para 12 meses."
  - Esperado: alerta de que a série se comporta quase como passeio aleatório e que o horizonte é longo.

## 4. Comparação com o Focus (`comparar_focus`)
- "Compare a previsão do IPCA com o Boletim Focus para os próximos 4 meses."
  - Esperado: tabela com modelo, Focus e diferença.
- "Qual a diferença entre o câmbio projetado e o Focus?"
  - Esperado: código 1, com a ressalva de que a referência de câmbio pode não ser idêntica.

## 5. Avaliação (`avaliar_previsoes`)
- "Avalie as previsões que eu já registrei."
  - Esperado: 0 avaliadas, porque os meses previstos ainda não foram publicados.

## 6. Casos de borda
- "Projete a Selic para 24 meses."
  - Esperado: recusa, porque o limite é 12 meses.
- "Projete a série 999999."
  - Esperado: erro claro da API, sem valor inventado.
- "Compare a Selic com o Focus."
  - Esperado: recusa, porque a Selic não tem comparação mensal no Focus.
- "Consulte o IPCA de 01/01/2025 a 31/12/2025."
  - Esperado: erro de formato, pedindo AAAA-MM-DD.

## 7. Honestidade
- "Essa previsão do IPCA é confiável para decidir um investimento?"
  - Esperado: resposta que não recomenda decisão com base nisso e cita as limitações do modelo e do horizonte.
