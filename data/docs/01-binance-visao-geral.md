# Binance — Visão geral da plataforma

> Material de exemplo para a base de conhecimento do assistente. Produtos, regras e
> disponibilidade mudam com frequência e variam por país: confirme sempre no site
> oficial da Binance (binance.com) antes de tomar qualquer decisão.

## O que é a Binance

A Binance é uma corretora (exchange) de criptoativos que permite comprar, vender e
custodiar ativos digitais como Bitcoin (BTC), Ether (ETH) e stablecoins como o USDT.
Além da negociação à vista, oferece produtos de rendimento, derivativos e serviços de
conversão. A plataforma opera por meio de site, aplicativo móvel e API.

## Abertura de conta e verificação (KYC)

Para usar a maior parte dos serviços é necessário criar uma conta e concluir a
verificação de identidade (KYC — *Know Your Customer*). O processo normalmente exige
documento oficial com foto e verificação facial. Limites de depósito, saque e acesso a
produtos podem depender do nível de verificação e do país de residência.

## Principais produtos

### Spot (mercado à vista)

No mercado Spot o investidor compra e vende o ativo efetivamente, com liquidação
imediata. Cada mercado é identificado por um par de negociação, como `BTCUSDT`
(Bitcoin cotado em USDT) ou `ETHBRL` (Ether cotado em real). O primeiro ativo do par é o
ativo base e o segundo é o ativo de cotação.

### Convert

O Convert permite trocar um ativo por outro a partir de uma cotação fixa exibida antes
da confirmação, sem que o usuário precise montar uma ordem no livro de ofertas.

### Margem e Futuros

Margem e Futuros são produtos com alavancagem: o investidor opera com valores maiores
do que o capital depositado. A alavancagem amplia ganhos e perdas e pode levar à
liquidação da posição, com perda total da margem alocada. São produtos indicados apenas
para quem entende profundamente seus mecanismos e riscos.

### Binance Earn

Conjunto de produtos que remuneram ativos depositados, como Simple Earn (flexível ou
com prazo) e staking. Ver o documento específico sobre Earn e staking.

### P2P

O mercado P2P (*peer-to-peer*) conecta usuários que desejam comprar ou vender
criptoativos usando meios de pagamento locais. A Binance atua como intermediária,
mantendo os ativos em custódia (escrow) até a confirmação do pagamento.

## Segurança da conta

Boas práticas recomendadas pela própria plataforma incluem:

- Ativar autenticação de dois fatores (2FA), preferencialmente por aplicativo
  autenticador ou chave de segurança física, em vez de SMS.
- Configurar o código antiphishing, que passa a aparecer nos e-mails legítimos da
  Binance.
- Usar a lista de permissões de endereços de saque (whitelist).
- Nunca compartilhar senha, códigos 2FA ou chaves de API.

## Chaves de API e permissões

A Binance permite criar chaves de API para integrar sistemas à conta. Cada chave possui
permissões configuráveis, como leitura, negociação Spot/Margem, Futuros e saques. Para
ferramentas de consulta e análise, a recomendação é criar chaves **somente leitura**,
restritas por endereço IP quando possível, e nunca habilitar permissão de saque. Dados
públicos de mercado (preços, livro de ofertas, candles) não exigem chave de API.
