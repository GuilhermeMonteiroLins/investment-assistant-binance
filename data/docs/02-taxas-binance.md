# Taxas na Binance — conceitos e referência

> Material de exemplo. As tabelas de taxas da Binance mudam e variam por produto,
> nível VIP e região. Os valores abaixo são apenas uma referência didática; consulte
> sempre a página oficial de taxas ("Fee Rate") antes de operar.

## Maker e taker

Em uma negociação no livro de ofertas existem dois papéis:

- **Maker**: quem coloca uma ordem que não é executada imediatamente e fica no livro,
  adicionando liquidez (por exemplo, uma ordem limitada abaixo do preço atual de venda).
- **Taker**: quem executa contra uma ordem já existente no livro, retirando liquidez
  (por exemplo, uma ordem a mercado).

A Binance pode cobrar taxas diferentes para makers e takers.

## Taxa de referência no mercado Spot

Historicamente, a taxa padrão de negociação Spot para usuários no nível inicial (VIP 0)
tem sido de 0,1% por operação, tanto para maker quanto para taker. Pagar as taxas com o
token BNB costuma conceder um desconto (historicamente de 25%). Promoções podem zerar a
taxa de pares específicos por tempo limitado.

### Exemplo de cálculo

Uma compra de 1.000 USDT em BTC com taxa de 0,1% gera uma taxa de 1 USDT
(1.000 × 0,001). Com o desconto de 25% pago em BNB, a taxa equivaleria a 0,75 USDT,
cobrada em BNB. Em uma operação de ida e volta (compra e depois venda), a taxa incide
duas vezes.

## Níveis VIP

As taxas diminuem conforme o volume negociado nos últimos 30 dias e/ou o saldo de BNB
mantido na conta, segundo uma tabela de níveis VIP publicada pela Binance.

## Taxas de Futuros

Os contratos futuros têm tabela própria, em geral com taxas percentuais menores que as
do Spot, mas aplicadas sobre o valor nocional (alavancado) da posição. Contratos
perpétuos também envolvem a *funding rate*, um pagamento periódico entre posições
compradas e vendidas que pode ser positivo ou negativo.

## Depósitos e saques

- Depósitos de criptoativos normalmente não têm taxa cobrada pela Binance, mas a rede
  blockchain de origem cobra a taxa de transação.
- Saques de criptoativos têm taxa que varia conforme o ativo e a rede escolhida (por
  exemplo, sacar USDT pela rede TRON costuma custar menos que pela rede Ethereum).
- Depósitos e saques em moeda fiduciária (como real via Pix) têm regras e taxas
  próprias, que dependem do parceiro de pagamento.

## Spread e custos implícitos

Além das taxas explícitas, há custos implícitos: o *spread* (diferença entre o melhor
preço de compra e o melhor preço de venda) e o *slippage* (diferença entre o preço
esperado e o preço efetivamente executado em ordens grandes ou mercados pouco líquidos).
No Convert, o custo costuma estar embutido na cotação apresentada.
