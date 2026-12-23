# Paddle — renovação mensal com taxa BNA observada diariamente

## O que foi acrescentado

- Leitura diária da página oficial do BNA (`https://www.bna.ao/`) e extracção da taxa USD/AOA.
- Validação da unicidade da linha USD e dos valores de compra/venda. Se o BNA publicar uma data, ela fica registada separadamente; se não publicar, a cotação recebe a data e hora da observação em Angola (`Africa/Luanda`). A data observada nunca é apresentada como data oficial de publicação.
- Histórico diário em `paddle_fx_rates`, incluindo `observed_at` e `source_published_date` (quando disponível).
- Cotação por subscrição/período em `paddle_renewal_quotes`, guardando AOA, taxa, data BNA e USD.
- Actualização Paddle com `proration_billing_mode=do_not_bill`; o worker lê primeiro a subscrição e só altera se encontrar exactamente um item recorrente identificável. Se houver mais itens, recusa a alteração para não remover produtos ou add-ons.
- Renovação confirmada pelo webhook validada contra a cotação guardada para o período, não contra o preço da primeira mensalidade.
- `PADDLE_ENV=live` passa a ser aceite no checkout e na API Paddle.

## Configuração no Render

1. Manter as variáveis já existentes: `DATABASE_URL`, `PADDLE_CLIENT_TOKEN`, `PADDLE_API_KEY`, `PADDLE_WEBHOOK_SECRET`, `PADDLE_STARTER_PRICE_ID`, `PADDLE_BASIC_PRICE_ID`, `PADDLE_PREMIUM_PRICE_ID`.
2. Para a conta Live, definir `PADDLE_ENV=live`.
3. A chave `PADDLE_API_KEY` precisa da permissão `subscription.write`. Não colocar a chave no frontend.
4. O destino de webhook continua a ser `https://studiomusic.onrender.com/api/webhooks/paddle`, com os quatro eventos já escolhidos.

## Diagnóstico seguro do BNA (antes do cron)

Executar no Shell do serviço Render, com Root Directory `backend`:

```bash
python paddle_fx.py --check-bna
```

Este comando é apenas de leitura: consulta o site oficial, valida a taxa de referência USD/AOA publicada pelo BNA e regista a data/hora de observação em Angola e imprime o resultado. Não liga à base de dados, não cria cotações e não chama a API Paddle. Só avançar para o cron depois de confirmar que a taxa USD/AOA coincide com o quadro oficial do BNA. O campo `rate_date` é a data observada em Angola; `source_published_date` só é preenchido quando a página informa uma data própria. Se falhar, não activar o cron; recolher a mensagem de erro e ajustar o parser à estrutura real publicada pelo BNA.

## Cron separado

Criar um Render Cron Job independente (não executar dentro do servidor web):

- **Name:** `studiomusic-paddle-fx`
- **Root Directory:** `backend`
- **Command:** `python paddle_fx.py`
- **Schedule:** uma vez por dia, por exemplo `30 3 * * *` (UTC)
- **Environment:** mesmas variáveis privadas do serviço backend, especialmente `DATABASE_URL`, `PADDLE_ENV` e `PADDLE_API_KEY`.

O worker só considera renovações previstas entre 30 minutos e 36 horas. O Paddle não é alterado se a leitura do BNA falhar, os valores forem ambíguos ou a subscrição não cumprir os critérios de segurança. A data de observação documenta quando a cotação foi consultada; não comprova quando o BNA a publicou.

## Validação antes de activar

O BNA não disponibiliza nesta implementação uma API pública documentada. O leitor usa a página HTML oficial e falha de forma segura se não conseguir identificar inequivocamente a linha USD e a taxa de referência (ou a coluna de venda, quando publicada). Quando a página não informa a data de publicação, usa a data/hora local da consulta em Angola, mantendo essa distinção explícita. Os testes automatizados usam HTML controlado; antes de criar/activar o Cron Live, confirmar nos logs que a leitura real do BNA foi aceite e que a taxa/data coincidem com o quadro oficial. Não executar um teste que force uma cobrança real.

## Testes

```bash
cd backend
python -m unittest discover -s tests -v
python -m compileall -q .
```
