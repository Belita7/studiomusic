# Paddle — renovação com taxa diária do Standard Bank Angola

## Fonte cambial

- Fonte: página oficial de taxas de câmbio do Standard Bank Angola.
- URL: https://www.standardbank.co.ao/angola/pt/particulares
- Par: USD/AOA.
- Referência usada para calcular o valor em USD: coluna **Sell/Venda** (quanto custa comprar USD em AOA).
- A página informa que as taxas são indicativas e podem variar durante o dia. Não são uma garantia de conversão ou liquidação efectiva.
- O leitor exige uma única linha USD no feed JSON, valores `bid` e `offer`, e data/hora da cotação. Usa `offer` como Sell/Venda e rejeita dados ambíguos ou cotações com mais de 72 horas.

## O que foi acrescentado

- Leitura do feed JSON oficial de taxas do Standard Bank Angola (`/file_source/Market-Data-Files/FXRates/AngolaFXRates.json`), identificado na página do banco.
- Validação de uma única linha `currency=USD`, dos campos `bid`, `offer`, `date` e `time`; usa `offer` como taxa de venda para o cálculo.
- Histórico diário em `paddle_fx_rates`, incluindo taxa, URL, data da cotação e hora em que foi observada.
- Cotação por subscrição/período em `paddle_renewal_quotes`, guardando AOA, taxa, data e USD.
- Actualização Paddle com `proration_billing_mode=do_not_bill`; o worker lê primeiro a subscrição e só altera se encontrar exactamente um item recorrente identificável. Se houver mais itens ou desconto activo, recusa a alteração para não remover add-ons nem criar divergência entre o valor cobrado e os créditos atribuídos.
- Renovação confirmada pelo webhook validada contra a cotação guardada e contra as duas extremidades do período de facturação, nunca contra o preço da primeira mensalidade.
- `PADDLE_ENV=live` passa a ser aceite no checkout e na API Paddle.

## Configuração no Render

1. Manter as variáveis já existentes: `DATABASE_URL`, `PADDLE_CLIENT_TOKEN`, `PADDLE_API_KEY`, `PADDLE_WEBHOOK_SECRET`, `PADDLE_STARTER_PRICE_ID`, `PADDLE_BASIC_PRICE_ID`, `PADDLE_PREMIUM_PRICE_ID`.
2. Para a conta Live, definir `PADDLE_ENV=live`.
3. A chave `PADDLE_API_KEY` precisa da permissão `subscription.write`. Não colocar a chave no frontend.
4. O destino de webhook continua a ser `https://studiomusic.onrender.com/api/webhooks/paddle`, com os quatro eventos já escolhidos.
5. Opcionalmente definir `STANDARD_BANK_RATES_URL`; por omissão é usada a página oficial indicada acima.

## Diagnóstico seguro (antes do cron)

Executar no Shell do serviço Render, com Root Directory `backend`:

```bash
python paddle_fx.py --check-standard-bank
```

Este comando é apenas de leitura: consulta a página do Standard Bank, valida a linha USD do feed e imprime a taxa `offer` (venda), a data/hora da cotação e a hora da consulta. Não liga à base de dados, não cria cotações e não chama a API Paddle. A taxa deve ser comparada visualmente com a página oficial antes de activar o cron.

## Cron separado

Criar um Render Cron Job independente (não executar dentro do servidor web):

- **Name:** `studiomusic-paddle-fx`
- **Root Directory:** `backend`
- **Command:** `python paddle_fx.py`
- **Schedule:** uma vez por dia, por exemplo `30 8 * * *` (UTC), depois da actualização matinal habitual da taxa no site
- **Environment:** mesmas variáveis privadas do serviço backend, especialmente `DATABASE_URL`, `PADDLE_ENV` e `PADDLE_API_KEY`.

O worker só considera renovações previstas entre 30 minutos e 36 horas. Não altera o Paddle se a leitura falhar, a cotação estiver desactualizada/ambígua ou a subscrição não cumprir os critérios de segurança. Não executar um teste que force uma cobrança real.

## Testes

```bash
cd backend
python -m unittest discover -s tests -v
python -m compileall -q .
```
