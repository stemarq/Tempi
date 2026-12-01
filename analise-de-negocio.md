# Tempi — Análise de Negócio

> Ferramenta de cobrança B2B que lê o fluxo de caixa do cliente via **Open Finance**, **avisa antes do atraso** e ajusta o **plano de pagamento** aos meses dele. Em apertos pontuais, decide **quanto cobrar** em cada parcela: adianta nos meses em que sobra e alivia nos apertados, sem mudar o total. Quando o aperto vai durar, **oferece ao cliente um novo plano antes do atraso**, e ele escolhe. Cada decisão vem com o porquê. O ganho principal é **mais parcelas pagas em dia e cobrança mais barata**; com isso, credores podem **emprestar com segurança para quem tem renda variável**. A Tempi não é um produto de data: escolher o dia de debitar a parcela cheia é o que a concorrência já vende.

*Versão 0.8 (nov/2026). Novidades: novo escopo. Posicionamento pelo **valor e pelo novo plano**, não pela data (seções 1, 1.4 e 3.4); **novo plano antes do atraso** no lugar da prorrogação automática (seção 1.1); entrada por **fintechs de crédito, na renegociação e no empréstimo pessoal**, com o varejo na fase 2 (seção 4.4); proteções contra **aumentar a inadimplência** (seção 6.4); receita por fase (seção 9). Versão 0.7: estrutura do piloto de dados para treinar a IA (seção 1.6): termo de consentimento, pseudonimização e página de conexão; reflexos em riscos e fases (seções 6.2, 7, 10 e 12). Versão 0.6: primeiro teste com extrato real via Open Finance. Versão 0.5: como a Tempi prevê o mês, resultados do protótipo com dados sintéticos e posicionamento revisto. Versão 0.4: nome Tempi, valor variável e chances de sucesso. Números de mercado pesquisados em nov/2026; as fontes estão na seção 14. Boa parte vem de imprensa e agregadores que citam Serasa/BCB. Confira nos relatórios originais antes de usar em pitch.*

---

## 1. Resumo da ideia

**Problema.** Parcelas de cartão, crediário, empréstimo pessoal e BNPL vencem em data e valor fixos, escolhidos no momento da contratação. A renda de boa parte dos brasileiros não é fixa (autônomos, informais, comissionados, apps, sazonais), e mesmo para assalariados o dinheiro "sobra" em janelas específicas do mês. Nos meses apertados, a parcela fixa simplesmente não cabe, em nenhum dia do mês. O cliente atrasa, entra em rotativo ou juros de mora, e a dívida vira uma bola de neve.

**Solução.** Um motor de decisão que:
1. Lê, com consentimento, os dados de conta e transações do cliente via Open Finance e monta o **calendário financeiro** dele: rendas recorrentes, contas com vencimento, fatura do cartão, outras dívidas e ritmo de gastos (seção 1.2).
2. Prevê **quanto sobra em cada mês** (com margem de erro), no mês atual e nos seguintes.
3. Decide o **plano de pagamento**, em três camadas:
   - **Calendário explicável (sempre):** cada decisão vem com o porquê, e o cliente vê o plano dos próximos meses.
   - **Aperto pontual → ajuste do valor:** mais nos meses em que sobra (adiantando) e menos nos apertados, sem mudar o total da dívida (seção 1.1).
   - **Aperto que dura → novo plano antes do atraso:** a Tempi oferece 2 ou 3 opções e o cliente escolhe. Quem continua sem conseguir pagar vai para a **renegociação humana**.

   A data de vencimento também entra no plano, mas é só uma parte dele (seção 3.4).
4. Mede o resultado contra um grupo de controle e realimenta o modelo.

### 1.1 Como funciona: ajuste do valor e novo plano

Exemplo (simplificado, sem juros): dívida de R$ 3.000 em 6 parcelas de R$ 500, de um motorista de aplicativo com renda variável.

| Mês | Sobra prevista | Parcela fixa | Parcela Tempi | Ajuste |
|---|---|---|---|---|
| Jan | R$ 900 | R$ 500 | **R$ 650** | adianta R$ 150 |
| Fev | R$ 450 | R$ 500 ⚠️ | **R$ 300** | alivia R$ 200 |
| Mar | R$ 380 | R$ 500 ⚠️ | **R$ 300** | alivia R$ 200 |
| Abr | R$ 800 | R$ 500 | **R$ 600** | adianta R$ 100 |
| Mai | R$ 700 | R$ 500 | **R$ 500** | — |
| Jun | R$ 900 | R$ 500 | **R$ 650** | adianta R$ 150 |
| **Total** | | **R$ 3.000** | **R$ 3.000** | |

Com a parcela fixa, o cliente provavelmente atrasa em fevereiro e março. Com a Tempi, paga todos os meses, e o credor recebe o mesmo total no mesmo prazo.

**Regras do motor** (o que impede a IA de prejudicar o cliente ou o credor):

1. **Total preservado.** O que é aliviado num mês é adiantado em outro, dentro do prazo do contrato.
2. **Piso e teto.** Cada parcela fica entre ~60% e ~150% do valor original. Isso dá previsibilidade ao credor e evita susto no cliente.
3. **Margem de segurança e regra assimétrica.** Para cobrar menos, basta haver sinal de aperto. Para cobrar mais, é preciso folga confirmada no cenário pessimista (o mês só sai pior que ele 1 vez em cada 5). A parcela nunca passa de 85% da capacidade estimada.
   - **Trava de alívio.** Só alivia se os meses seguintes tiverem folga para recuperar. Sem essa folga, aliviar só empurraria a dívida para o fim.
   - **Novo plano em vez de prorrogação automática.** Quando a Tempi prevê um aperto que dura, ela não alonga o prazo sozinha: oferece um novo plano e o cliente escolhe (ver abaixo).
4. **Neutralidade financeira.** O valor aliviado rende juros e o valor adiantado ganha desconto, à taxa do contrato. O valor presente para o credor fica igual. Para o cliente, adiantar significa economizar.
5. **Transparência.** O cliente vê o plano dos próximos meses. Cada mudança é avisada com antecedência (de 2 a 10 dias, como no Pix Automático), com a explicação do ajuste. O cliente pode recusar e manter o valor original.
6. **Começar só aliviando.** Até a margem de segurança ser calibrada com extratos reais (seção 1.5), a parcela nunca passa da original.

**Por que o fluxo do credor fica estável:** numa carteira de milhares de clientes, os meses bons de uns compensam os meses ruins de outros. A variação aparece por cliente, mas pouco no total. Isso precisa ser medido no piloto, porque meses sazonais (ex.: janeiro com IPVA e IPTU) afetam muitos clientes ao mesmo tempo.

**Quando o aperto vai durar: novo plano antes do atraso**

O protótipo mostrou que o ajuste mês a mês não resolve quem perdeu renda: em ~55% das parcelas não pagas, a sobra real ficou abaixo até do piso (seção 1.3). Esse cliente precisa de um plano novo, não de um desconto num mês. Por isso:

| | Ajuste mensal (aperto pontual) | Novo plano (aperto que dura) |
|---|---|---|
| Gatilho | Mês apertado com folga à frente | Modelo da **chance de atraso** prevê aperto que dura (renda que não caiu, fatura maior, sobra baixa nos meses seguintes) |
| Quem decide | Regra automática, prevista no contrato | **O cliente**, entre 2 ou 3 opções |
| Opções | – | Aliviar alguns meses e diluir depois; alongar o prazo com parcelas menores; manter |
| Limite | Faixa de 60–150% | **1 ou 2 vezes por contrato**, com regra escrita desde a assinatura |
| Depois | – | Quem segue sem pagar vai para a renegociação humana |

Mensagem ao cliente (exemplo): *"Vimos que seus próximos meses estão mais apertados. Quer ajustar seu plano?"*. A palavra "inadimplente" nunca aparece.

**Por que é melhor que a prorrogação automática:**
- **Consentimento explícito:** melhor para o CDC e para o Procon do que mudar o contrato sozinho.
- **Chega antes do atraso:** a cobrança tradicional só reage depois.
- **Previsibilidade:** o cliente vê o plano inteiro, não só o valor do mês.

O ponto fraco: prever meses à frente erra mais (R$ 427 contra R$ 196 no mês atual), e um novo plano oferecido porque o cliente piorou se parece com reestruturação (seção 6.2.1). Falta construir o **modelo da chance de atraso**, que dispara a oferta, e simular a regra contra o ajuste mensal com taxas de aceitação de 50%, 70% e 100%.

**Para quem vende.** B2B, como **ferramenta de cobrança para quem empresta** (o cliente final não paga nada). Entrada por **fintechs de crédito e bancos digitais menores**, na **renegociação de dívida** e no **empréstimo pessoal para renda variável**. Depois, financeiras de varejo (crediário, BNPL), cooperativas e FIDCs; na escala, os grandes digitais no segmento de clientes "não principais". Ver seções 4.3 e 4.4.

**Tese central.** Muitas vezes o cliente não deixa de pagar por falta de vontade. Ele deixa de pagar porque **a parcela não cabe no mês dele**. Ele não precisa de outro dia para pagar: precisa de uma parcela que caiba. Decidir **quanto** cobrar em cada mês custa pouco para o credor, aumenta os pagamentos em dia e barateia a cobrança. Quando o aperto vai durar, a Tempi **oferece um novo plano antes do atraso**. Quem perdeu a renda de vez ou está superendividado vai para a renegociação humana; ajustar a parcela não resolve esse caso, e não prometemos que resolve.

### 1.2 Como a Tempi prevê o mês: o calendário financeiro

O Open Finance mostra cada transação com data, valor, tipo e contraparte, mas não diz o que ela é. A Tempi descobre isso no histórico do cliente e monta um **calendário financeiro**:

| O que reconhece | Como | Exemplo |
|---|---|---|
| Rendas recorrentes | Mesma contraparte, valor parecido, ciclo regular (mensal ou semanal) | "Salário EMPRESA X, ~R$ 2.500, entre os dias 5 e 7"; "repasses do app, 4 vezes por mês" |
| Contas com vencimento | Saídas mensais para a mesma contraparte | Aluguel no dia 10, luz por volta do dia 18 (mais cara no verão), escola, internet |
| Fatura do cartão | API de cartão do Open Finance | Valor conhecido **no fechamento**, ~8 dias antes do vencimento |
| Outras dívidas | API de empréstimos do Open Finance | Parcela de outro banco, com valor de contrato |
| Pagamentos anuais | Pagamento extra da mesma contraparte da renda | 13º salário em novembro e dezembro |
| Gasto do dia a dia | Ritmo diário de compras pequenas | Mercado e transporte, maior no fim de semana e logo depois do pagamento |
| Sinais de alerta | Desvio do padrão | "O salário não caiu no dia de costume" |

No dia da decisão, a Tempi soma o que já aconteceu no mês com o que ainda falta de cada item e chega a uma estimativa central e a uma pessimista. Um modelo de aprendizado de máquina usa esse calendário como entrada e corrige os erros dele. O calendário também prevê os meses seguintes, que entram na decisão de aliviar ou não.

**Cada decisão vem com o porquê.** Exemplo do protótipo, no dia 14 (dia do aviso):
- o aluguel já foi pago (R$ 826);
- ainda faltam a fatura do cartão (~R$ 370, dia 22), a luz e a água;
- os repasses do aplicativo já somaram R$ 1.118 e faltam ~R$ 2.900;
- o gasto diário está em ~R$ 8.

Isso atende à exigência de explicar decisões automatizadas (LGPD, art. 20) e é o que convence um gestor de risco.

### 1.3 O que o protótipo mostrou (carteira sintética, nov/2026)

O protótipo é feito em Python (pasta `prototipo/`). Ele tem:
- um gerador de extratos no formato do Open Finance;
- o calendário financeiro e o modelo de ML;
- as regras da Tempi;
- um simulador que acompanha o pagamento dia a dia e compara com a parcela fixa.

Os clientes são **inventados**. Os números mostram como as regras se comportam, não o ganho real.

**Previsão da sobra do mês** (no dia da decisão; sobra típica de R$ 1.100):

| Método | Erro mediano | Meses piores que o "pessimista" (alvo: 20%) |
|---|---|---|
| Estatística com os totais do mês | R$ 243 | 37% (margem de segurança furada) |
| **Calendário + ML** | **R$ 196** | **21%** |

**Resultado contra a parcela fixa** (média de 3 carteiras de 3.000 clientes, sem superendividados):

| Métrica | Parcela fixa | Tempi | Efeito | Confiança |
|---|---|---|---|---|
| Parcelas pagas em dia | 70,5% | 78,1% | **+8 pontos** | Alta (vem da data certa) |
| Contratos com atraso 30+ | 28,1% | 25,3% | **−10%** | Média |
| Inadimplência 90+ | 13,5% | 12,4% | **−8%** | Baixa (depende das premissas) |
| Valor não recebido | 0,52% | 0,52% | igual | – |
| Contratos prorrogados / sinalizados | – | 20% / 18% | – | – |

**O que aprendemos:**
1. **A data certa explica boa parte do ganho** em pagamentos em dia, mas quase não mexe na inadimplência grave. E escolher a data é o que a concorrência já vende (seção 3.1): não pode ser o diferencial nem a promessa principal.
2. **O valor variável ajuda quem tem renda variável** (aplicativo, sazonal, comissionado). Para assalariados, o efeito é praticamente zero.
3. **Prever melhor ajuda pouco na inadimplência grave.** Uma previsão 20% melhor baixou a inadimplência 90+ só de 12,7% para 12,4%. O limite é o cliente que **perdeu renda de vez**, e esse caso pede um plano novo, não ajuste de valor. Daí o **novo plano antes do atraso** (seção 1.1). Dois números mostram isso:
   - em ~2/3 das parcelas que passaram do que o cliente podia pagar, o sistema já sabia que não ia caber;
   - em ~55% delas, a sobra do mês ficou abaixo até da parcela mínima.
4. **Aliviar sem trava aumenta a perda**: a dívida vai para o fim e parte dela não volta. Alongar o prazo reduz o atraso, mas custa um pouco de perda; por isso, no novo escopo, só acontece se o cliente escolher, no máximo 1 ou 2 vezes por contrato.
5. **Cobrar a mais por causa de uma previsão otimista é o maior risco do produto.** Uma versão inicial cobrou R$ 959 de um cliente com R$ 619 de sobra real. A regra assimétrica e a margem pessimista calibrada existem por isso.
6. **Superendividados não são ajudados** (~78% de inadimplência em qualquer cenário). Precisam ser filtrados na concessão ou ir direto para renegociação.

### 1.4 Posicionamento: o que vender

Os resultados mudam o discurso. **Não prometer** "reduzimos a inadimplência em 20–30%". **Não vender a data**: escolher o dia de debitar a parcela cheia é o produto da Belvo, e não resolve o mês em que a parcela não cabe. A Tempi é uma **ferramenta de cobrança para o credor**, não um produto para o consumidor.

**A mensagem:** *"A Tempi avisa antes do atraso e oferece um plano que cabe nos próximos meses do cliente."*

Vender, nesta ordem:

1. **Mais pagamentos em dia e cobrança mais barata.** É o ganho mais forte. Aparece em 3–4 meses de piloto e reduz ligações, régua de cobrança, multas contestadas e assessoria.
2. **Novo plano antes do atraso.** Chegar ao cliente que vai entrar num aperto que dura **antes** da primeira parcela atrasada, com opções que ele escolhe. A cobrança tradicional só age depois.
3. **Crédito seguro para renda variável.** Motoristas, entregadores, autônomos, comissionados e sazonais hoje são recusados ou pagam caro porque a renda oscila. Com a Tempi, o credor **aprova mais** desse público com risco controlado. Para o credor, crescer a carteira costuma valer mais do que cortar 1 ponto de inadimplência.
4. **Decisões explicáveis e amparadas.** A regra é objetiva e prevista no contrato, o total fica igual em valor presente e cada parcela vem com explicação.
5. **Menos inadimplência grave**, como ganho adicional, modesto e a confirmar no piloto.

### 1.5 Primeiro teste com extrato real (Open Finance, nov/2026)

O caminho completo foi montado com dados de verdade:
- **Fonte:** uma conta pessoal real (conta corrente e cartão, 12 meses), conectada via Open Finance pelo agregador **Pluggy** (MeuPluggy).
- **Processamento:** API da Pluggy → conversor de extrato → calendário financeiro → previsão do mês e agenda.
- **Privacidade:** os dados ficam só na máquina local, fora do repositório. Este documento não traz valores pessoais.

**O que o extrato real traz de útil** (e o simulador não supunha):
- **CPF/CNPJ dos dois lados** em ~80% das transações da conta: dá para separar renda, contas e Pix de pessoas sem adivinhar pela descrição;
- o **banco de origem** de cada transferência e uma categoria de **transferência entre contas do mesmo titular**;
- o **valor da fatura do cartão** no fechamento, antes do vencimento.

**Previsão da sobra do mês: real contra sintético**

| Fonte | Erro mediano | Meses piores que o "pessimista" (alvo: 20%) |
|---|---|---|
| Simulador (calendário + ML) | ~R$ 200 | 21% |
| Sandbox da Pluggy (dados fictícios) | ~R$ 100 | 50% (poucos meses, dados regulares demais) |
| **Conta real** | **~R$ 600** | **38%** |
| Conta real, previsão simples (média de 3 meses) | ~R$ 610 | – |

**O que aprendemos:**
1. **O caminho via Open Finance funciona** de ponta a ponta, com agregador de mercado e sem certificado de participante.
2. **Uma conta só mostra parte da vida financeira.** A conta testada recebia boa parte do dinheiro por transferências do próprio titular, vindas de **5 outras instituições** não conectadas. Sem elas, a sobra dessa conta parece negativa e a renda parece aleatória. A Tempi precisa pedir o consentimento de **todas as contas relevantes** e avisar quais faltam. O produto já faz isso: lista os bancos de onde vêm transferências próprias.
3. **Renda real é bem mais irregular que no simulador.** Bolsa fixa, pagamentos esporádicos grandes, Pix de família e amigos e transferências próprias de valor variável. O erro triplicou e **a margem pessimista não protegeu** (38% contra 20% do alvo). **Esta é a lacuna mais séria:** antes de decidir parcela de verdade, a margem precisa ser calibrada com extratos reais de dezenas de pessoas.
4. **O que a Tempi sabe com certeza vale mais que estatística.** No geral, o calendário quase empata com a média simples. Depois que a fatura fecha, erra **metade**: ~R$ 420 contra ~R$ 890 no dia 21.
5. **Comportamento real quebra suposições.** Quem paga a fatura antes do vencimento fazia o calendário contar a fatura duas vezes. Só apareceu com dados reais.
6. **Agrupar ajuda a explicar, não a prever.**
   - Juntar Pix de pessoas eventuais, transferências próprias e compras pequenas reduziu a agenda de **33 para 11 linhas**, e o erro quase não mudou.
   - Agregar também as **entradas** eventuais piorou muito a previsão (erro de ~R$ 810): pagamentos esporádicos grandes têm valor e data próprios e precisam ser modelados um a um.
7. **O sandbox não valida o modelo.** Os dados fictícios são regulares demais e dão previsão quase perfeita. Ele serve só para testar a integração.
8. **Restrições do agregador.**
   - No plano gratuito da Pluggy, a conexão só pode ser criada pelo widget dela, não pela API.
   - O MeuPluggy é para uso pessoal: até 5 conexões e sem uso comercial.

   Um piloto com contas de terceiros pede outro plano e consentimento por escrito (LGPD).

### 1.6 Piloto de dados: treinar a IA com extratos de voluntários

O próximo passo é calibrar a previsão com extratos reais de **20 a 50 voluntários**, como amigos e conhecidos. O piloto serve **só para treinar e avaliar o modelo**: ninguém recebe empréstimo, cobrança ou oferta. A estrutura está pronta e foi testada no sandbox da Pluggy:

| Peça | O que faz | Status |
|---|---|---|
| **Termo de consentimento** | Versão 2 em `prototipo/conexao/termo.html`, aceito na própria página (versão registrada); a pessoa pode sair e apagar os próprios dados na hora, pelo link. Uso só para treinar a IA, coleta só leitura via Open Finance, prazo máximo de 6 meses, apagamento em até 30 dias depois do fim (fica só a previsão treinada), exclusão a pedido em até 15 dias, direitos da LGPD (art. 18), item opcional (assistentes de IA, com transferência internacional); sem relatório individual | Escrito; falta revisão jurídica |
| **Pseudonimização** | Logo após o download e **antes de gravar em disco**: remove nomes, descrições e números de conta; troca CPF/CNPJ por códigos estáveis. A chave dos códigos fica separada dos dados. A previsão sai **idêntica** com e sem pseudonimização (testado no extrato real) | Pronta |
| **Página de conexão** | O voluntário marca o consentimento, conecta cada banco pelo widget oficial da Pluggy e recebe um código para pedir os dados ou a exclusão. Junta todos os bancos da pessoa num arquivo e avisa quais faltam | Pronta, testada no sandbox |
| **Registro de consentimentos** | Código do participante, data e opções marcadas, sem nome nem CPF | Pronto |

**O que aprendemos:**
- **Anonimizar de verdade não é viável** com extrato financeiro. Valor, data e origem bastam para identificar alguém, ainda mais entre conhecidos, e são exatamente o que o modelo precisa. O caminho é **pseudonimizar**: o dado continua sendo pessoal pela LGPD, então o consentimento segue necessário.
- **Para treinar, a identidade é dispensável.** O modelo só precisa saber que um pagamento vem "sempre da mesma origem" e se é pessoa ou empresa. A pseudonimização não custa nada em qualidade.
- **No produto com credor, a situação muda.** O credor precisa identificar o cliente para cobrar. Lá, a proteção vem do consentimento do Open Finance, do contrato e da segurança. Só os resultados publicados (cases, A/B) podem ser anonimizados, porque são agregados.
- **O que trava o piloto não é técnico:**
  - a Pluggy precisa liberar contas reais de terceiros no ambiente de desenvolvimento ("Liberar dados reais");
  - o termo precisa de revisão jurídica;
  - no celular, a autorização do banco pede um endereço de retorno com HTTPS. Resolvido com um túnel HTTPS para o computador da responsável e links de convite: cada voluntário conecta pelo próprio celular e os dados continuam num só computador (falta testar com um banco real).

---

## 2. Contexto de mercado

### 2.1 Números-chave (2026)

| Indicador | Valor | Referência |
|---|---|---|
| Pessoas inadimplentes (Serasa) | **84,2 milhões** (recorde; mais da metade dos adultos) | set/2026 |
| Evolução no ano | 81,7 mi (fev) → 83,3 mi (abr) → 83,9 mi (ago) → 84,2 mi (set) | 2026 |
| Dívida negativada total | **R$ 597,4 bilhões** | set/2026 |
| Dívida média por negativado | **R$ 7.093,83** | set/2026 |
| Participação de bancos e cartões nas dívidas | ~**27%** (somando financeiras, ~47%) | 2026 |
| Cartão como principal fonte de endividamento | **73%** dos endividados | pesquisa Serasa |
| Inadimplência total do sistema (BCB) | **~5,0%**, maior da série iniciada em 2011 | ago/2026 |
| Inadimplência pessoa física (BCB) | **~6,0%** (recorde) | ago/2026 |
| Inadimplência do rotativo do cartão | **~66%** (recorde) | ago/2026 |
| Juros do rotativo (PF) | **~445–449% a.a.** | ago/2026 |
| Consentimentos ativos no Open Finance | **~269 milhões** (153,8 mi de CPFs) | set/2026 |
| Pix Automático | **8,9 milhões de transações/mês** (R$ 1,68 bi), ~10x jan/2026 | set/2026 |
| BNPL no Brasil (projeção) | ~**US$ 21 bilhões** em 2026 (Morgan Stanley) | projeção |
| Inadimplência do cartão total (BCB) | **~10%** (9,96%) | ago/2026 |
| Saldo da carteira de cartão (BCB) | **~R$ 400 bilhões** (~R$ 275 bi sem garantia) | REF mai/2026 |
| Carteira de crédito livre PF (BCB) | **~R$ 2,6 trilhões** | ago/2026 |

### 2.2 Valores totais de inadimplência

O BCB divulga a inadimplência em **percentual da carteira**. A busca não encontrou o saldo em reais publicado, então os valores marcados como *estimativa* são calculados (saldo × taxa) e devem ser conferidos na série do BCB.

| Recorte | Valor | Tipo |
|---|---|---|
| Dívidas negativadas de pessoas físicas (Serasa, todas as origens: bancos, varejo, contas de consumo etc.) | **R$ 597,4 bilhões** | dado publicado (set/2026) |
| Parte dessas dívidas com bancos, cartões e financeiras (~47%) | **~R$ 280 bilhões** | estimativa |
| Crédito livre PF com atraso acima de 90 dias (R$ 2,6 tri × ~6%) | **~R$ 155 bilhões** | estimativa |
| Cartão de crédito com atraso acima de 90 dias (R$ 400 bi × ~10%) | **~R$ 40 bilhões** | estimativa |
| Nubank: carteira com atraso acima de 90 dias (US$ 39,4 bi × 7,3%) | **~US$ 2,9 bilhões** | estimativa (carteira do 2T26, índice do 3T26) |

**Como ler:** os R$ 597 bi da Serasa são o estoque de tudo o que está negativado, inclusive dívidas antigas e de contas de consumo. Para dimensionar o produto, o número mais útil é o do **cartão e crédito pessoal**: **dezenas de bilhões de reais por ano em atraso grave**. Mesmo capturando uma fração pequena da perda evitada, o mercado é grande.

### 2.3 Inadimplência por instituição (atraso acima de 90 dias, 3T26)

| Instituição | Índice | Observação |
|---|---|---|
| **PicPay** | **10,7%** | Pior índice entre os grandes |
| **Nubank** | **7,3%** | Subindo há três trimestres: 6,5% → 6,9% → 7,3% |
| **Inter** | **5,7%** | |
| **Bradesco** | **4,6%** | Maior entre os bancões |
| **Santander** | **3,4%** | Estágio 3 |
| **Itaú** | **2,0%** | Estágio 3 |

**Cuidado na comparação:** os bancões têm muito consignado e crédito imobiliário, que quase não dão calote, enquanto os digitais concentram cartão e crédito pessoal. A diferença reflete o **tipo de carteira**, não só a qualidade do risco. Itaú e Santander também usam o critério de estágio 3, diferente do atraso acima de 90 dias.

**O que isso diz para o produto:** os bancos digitais (PicPay, Nubank, Inter) são justamente os que mais sofrem com inadimplência e os que mais concentram cartão.

**O que esses números dizem sobre a tese:**
- **O problema está piorando.** A inadimplência bateu recorde em 2026 tanto na série da Serasa quanto na do BCB, e o argumento de "prevenir em vez de cobrar depois" fica mais forte.
- **O dado já está disponível.** São cerca de 154 milhões de CPFs com algum consentimento ativo no Open Finance, ou seja, a maioria da população adulta bancarizada já passou por isso. O gargalo deixou de ser a infraestrutura e passou a ser a finalidade do consentimento.
- **O trilho de pagamento está decolando.** O Pix Automático cresceu cerca de 10 vezes em 2026, mas ainda representa uma fração pequena do Pix, então ainda dá para chegar cedo.
- **O cartão é o alvo óbvio.** Com o rotativo acima de 60% de inadimplência e juros perto de 450% a.a., qualquer ponto percentual de atraso evitado vale muito.

### 2.4 Fatores estruturais

| Fator | Por que importa |
|---|---|
| **Inadimplência estrutural alta** | Recorde histórico em 2026 (ver 2.1). Cartão e rotativo concentram boa parte do problema. |
| **Open Finance Brasil maduro** | Fases de dados cadastrais, transacionais, crédito e iniciação de pagamento já estão no ar, com centenas de milhões de consentimentos ativos. A infraestrutura existe; o desafio é usar os dados de forma útil. |
| **Pix Automático** (lançado em 2025, oferta obrigatória pelas instituições desde 2026) | Permite débito recorrente via Pix, com valor e data flexíveis, autorizado pelo pagador. É o **trilho natural** para cobrança variável sem depender de boleto ou débito em conta tradicional. |
| **Pressão regulatória sobre o rotativo** | A Lei 14.690/2023 (Desenrola) limitou juros e encargos do rotativo a 100% do principal. Isso reduz a receita de juros do atraso e aumenta o incentivo para **prevenir** a inadimplência em vez de lucrar com ela. |
| **Renda variável crescente** | Trabalho por aplicativo, MEI e informalidade tornam o modelo de parcela fixa cada vez menos aderente. |

---

## 3. Concorrência

**Já existe concorrência direta.** Em outubro de 2026 a Belvo lançou um produto de cobrança via Open Finance muito próximo desta ideia. O produto da Belvo decide **o dia de debitar a parcela cheia**. Ninguém faz ainda o *redesenho da dívida*: **quanto** cobrar em cada mês e um **novo plano oferecido antes do atraso**, com explicação. Mas a janela está se fechando.

### 3.1 Concorrentes diretos

| Empresa | O que faz | Ameaça |
|---|---|---|
| **Belvo, "Cobrança Inteligente"** (lançado out/2026) | Monitora o saldo do cliente via Open Finance e faz o débito recorrente no melhor momento, com uma autorização única. Também tem um agente de IA no WhatsApp que negocia dívidas e que, segundo a própria empresa, aumenta a recuperação em 30%. Tem ~21 mi de consentimentos (~10% do ecossistema). | **Muito alta.** Já tem o produto, os dados e os clientes. |
| **Celcoin** | Infraestrutura de crédito com cobrança automatizada e "recuperação preditiva" com ML e dados de Open Finance, vendida para fintechs. | **Alta.** Mesmo público-alvo. |
| **Symend** (Canadá) | Plataforma de prevenção antes do atraso, com ciência comportamental e IA, para bancos grandes. Lançou um agente conversacional em mai/2026. | **Baixa no Brasil hoje**, mas é a prova de que bancos pagam por esse modelo. |
| **FICO, Sutherland, AKUVO** | Estratégias e plataformas de *pre-delinquency* e de cobrança com IA. | **Baixa/média.** Fortes lá fora, pouco presentes aqui no segmento. |

### 3.2 Concorrentes adjacentes

| Categoria | Exemplos | O que fazem | Ameaça |
|---|---|---|---|
| **Bureaus de crédito** | Serasa Experian, Boa Vista (Equifax), Quod, SPC | Score, prevenção, cobrança (Serasa Limpa Nome), já usam Open Finance em produtos de score | **Alta.** Têm a base, os contratos com bancos e dinheiro para copiar. |
| **Agregadores / infraestrutura Open Finance** | Pluggy, Belvo, Klavi, Quanto, Iniciador | Conectores e enriquecimento de dados, alguns já com score e análise de renda | **Média/alta.** Podem subir na cadeia de valor e oferecer "insights de cobrança". |
| **Motores de decisão de crédito** | Neurotech (B3), Provu, plataformas de policy engine | Concessão, limite, prevenção a fraude | **Média.** Focam na concessão, mas a cobrança é extensão natural. |
| **Plataformas de cobrança / renegociação** | Acordo Certo, Quiteja, assessorias (Paschoalotto, Zanc, Ativos) e régua digital de cobrança | Cobrança após o atraso, régua de mensagens, acordos | **Média.** Atuam *depois* do atraso; você atua *antes*. Podem virar parceiros ou concorrentes. |
| **Billing / recebíveis** | Asaas, Iugu, Kobana, Vindi | Emissão de cobrança, recorrência, Pix Automático | **Baixa/média.** São trilho, não inteligência; bons parceiros de distribuição. |
| **Times internos dos bancos** | Nubank, Itaú, Bradesco, Inter, Mercado Pago | Ciência de dados própria, já personalizam limite e cobrança | **Alta nos grandes.** O Nubank, em especial, tem condições de construir isso internamente (ver seção 4). |

### 3.3 Referências internacionais (inspiração, não concorrência direta)
- **Earned wage access / renda variável** (EUA): Earnin, Brigit, que ajustam saque ao fluxo de caixa.
- **Revenue-based financing** (Wayflyer, Clearco), em que o pagamento varia com a receita. É o mesmo princípio aplicado a empresas.
- **Microcrédito em mercados emergentes** (Tala, Branch), com cobrança e limites ajustados por dados alternativos do celular.

### 3.4 Diferencial possível (principalmente contra a Belvo)
1. **Redesenhar a dívida, não só o débito.** A Belvo otimiza *quando debitar* a parcela cheia. A Tempi decide **quanto** cobrar em cada mês, redistribuindo a dívida entre meses bons e apertados, e **oferece um novo plano antes do atraso** quando o aperto vai durar (seção 1.1). A data entra só como detalhe do plano. É o principal diferencial, e o mais difícil de copiar, porque exige previsão de sobra mensal, otimização com regras e desenho contratual.

   | | Débito inteligente (ex.: Belvo) | Tempi |
   |---|---|---|
   | O que decide | O dia de debitar a parcela cheia | Quanto cobrar em cada mês e o plano dos próximos meses |
   | Quando age | No dia do débito | Antes do atraso, quando prevê o aperto |
   | Explica a decisão | Não | Sim, pelo calendário financeiro |
2. **Saída acionável**: em vez de mais um score, entregar um cronograma pronto para o sistema do banco executar via Pix Automático.
3. **Neutralidade de agregador**: funcionar com dados de qualquer fonte (Belvo, Pluggy, Klavi ou o próprio banco), sem prender o cliente a um fornecedor.
4. **Prova causal**: vender com teste A/B mostrando redução de inadimplência. Nem Belvo nem Celcoin publicam estudos independentes, só números próprios.
5. **Especialização em renda variável** (autônomos, apps, MEI), onde os modelos tradicionais erram mais.
6. **Explicação de cada parcela**: o calendário financeiro diz por que cada valor foi cobrado (seção 1.2). Scores e débito inteligente não explicam a decisão.

---

## 4. Público-alvo e o caso Nubank

### 4.1 O dado que valida a tese
O Nubank informou que **clientes que usam o Nu como conta principal têm cerca de metade da inadimplência da média da carteira**.

Duas conclusões:
- **Conhecer o fluxo de caixa do cliente corta a inadimplência pela metade.** É a tese central do produto, observada no maior banco digital do país.
- **O cliente que dá mais calote é o que recebe o salário em outro banco.** É justamente para ele que o credor não tem o dado de renda, e o Open Finance é a forma de obter esse dado.

**Frase de pitch:** *"O maior banco digital do país mostra que conhecer o fluxo de caixa do cliente corta a inadimplência pela metade. Nós damos esse conhecimento para quem não é o banco principal do cliente."*

### 4.2 Nubank como cliente: prós e contras

| A favor | Contra |
|---|---|
| Inadimplência alta e subindo (7,3% no 3T26) | Tem um dos maiores times de dados e crédito da América Latina |
| Grande parte dos clientes não tem o Nu como conta principal | Já é participante do Open Finance e pode construir a solução internamente |
| O problema está no núcleo do negócio (cartão) | Processo de contratação de fornecedor longo e exigente para uma startup sem histórico |

**Conclusão:** o Nubank tem o problema, mas é um **cliente difícil para o primeiro ano**. Vale como **cliente-alvo da fase de escala** e como **referência de mercado** no pitch.

### 4.3 Ordem de ataque recomendada

| Fase | Alvo | Por quê |
|---|---|---|
| **1. Entrada** | Fintechs de crédito e bancos digitais menores, em **renegociação de dívida** e **empréstimo pessoal para renda variável** | Na renegociação, o credor já está perdendo dinheiro e aceita testar algo novo; é também a defesa mais natural na Res. 4.966. Decidem rápido e têm time de dados pequeno |
| **2. Expansão** | Financeiras de varejo (crediário, BNPL no checkout), cooperativas, FIDCs | Com resultado real na mão, vender para a financeira por trás do varejo. Carteira grande e pouca capacidade de construir internamente |
| **3. Escala** | PicPay, Inter, Nubank, Mercado Pago (segmento de clientes "não principais") | Maior dor em volume, mas só com cases e certificações em mãos, ou via parceria com agregador/bureau que já atenda esses bancos |

### 4.4 Dentro do credor ou no checkout do varejo?

| | Dentro do credor (renegociação, empréstimo pessoal) | No checkout (crediário, BNPL, ex.: Casas Bahia, Mercado Livre) |
|---|---|---|
| Dados | Já tem o extrato da conta; Open Finance para as outras | Consentimento no meio da compra |
| Atrito | Baixo: ajuste num contrato que já existe | **Alto**: cada passo a mais no checkout tira vendas |
| Público | Variado | Exatamente o público-alvo (renda informal, sem limite no cartão) |
| Tamanho do contrato | Maior e mais longo; o ajuste faz diferença | Pequeno; o ganho por contrato é menor que o custo de integrar |
| Concorrência | A parcela fixa | O parcelado sem juros no cartão, que domina compras como um iPhone |
| Seleção adversa | Menor | **Maior**: "parcela que cabe no seu mês" atrai quem já espera ficar apertado |
| Risco legal | Res. CMN 4.966 | O mesmo, mais Lei do Superendividamento e Procon, por financiar compra não essencial com parcela variável |

**Conclusão:** começar dentro do credor. O checkout fica para a fase 2, vendido para a financeira por trás do varejo. Onde loja e conta digital são a mesma empresa (ex.: Mercado Pago), o atrito do Open Finance some.

---

## 5. Forças (e fraquezas), em formato SWOT

| **Forças** | **Fraquezas** |
|---|---|
| Problema real, caro e mensurável (PDD, perda, custo de cobrança) | Depende de consentimento do cliente final no Open Finance |
| Infraestrutura pronta (Open Finance + Pix Automático) | Ciclo de venda B2B para instituições financeiras é longo (6–18 meses) |
| Ganha-ganha: o banco perde menos e o cliente paga sem sufoco | Precisa de integração com core bancário e sistemas de cobrança |
| Saída simples de entender ("este mês, cobre R$ 300; mês que vem, R$ 650. O aperto vai durar: ofereça este novo plano") | Startup sem histórico tem dificuldade de passar em due diligence de segurança/compliance |
| ESG/crédito responsável é pauta regulatória e de marketing | Sem dados próprios no início para treinar o modelo |

| **Oportunidades** | **Ameaças** |
|---|---|
| Teto do rotativo empurra bancos para prevenção | **A Belvo já lançou produto similar (out/2026)**, e outros agregadores e bureaus podem seguir |
| Inadimplência recorde nos bancos digitais (PicPay 10,7%, Nubank 7,3%) | |
| Crescimento de BNPL e crediário digital no varejo (fase 2) | Mudança regulatória no Open Finance ou no Pix Automático |
| Renegociação preventiva: credores pagam assessorias por resultado | Concorrência vender "data certa" como se fosse a mesma coisa |
| Cooperativas e bancos médios sem time de dados robusto | Bancos grandes desenvolverem internamente |
| Expansão para cobrança B2B (MEI/PJ) e para FIDCs | Crise de crédito que derrube orçamento de inovação nos clientes |

---

## 6. Furos na ideia (o que pode dar errado)

Esta é a parte mais importante. Cada item é uma pergunta que um investidor ou banco vai fazer.

### 6.1 Furos de produto e tese
1. **O banco já tem esses dados.** Se o cliente tem conta corrente no próprio banco, o banco já vê o fluxo de caixa. O valor do Open Finance só aparece quando a renda está **em outra instituição**. Isso restringe o mercado-alvo a credores sem conta principal do cliente (cartão de varejo, BNPL, fintech de crédito, cooperativa) ou ao **segmento de clientes "não principais"** dos bancos digitais. O dado do Nubank (seção 4.1) indica que esse segmento é exatamente onde a inadimplência se concentra, o que torna o furo um argumento a favor.
2. **Parcela variável não muda o tamanho da dívida.** Se a pessoa está superendividada, mudar a data só adia o problema. O ganho real fica concentrado em quem tem **descasamento de fluxo** e não em quem tem **insolvência**. É preciso separar esses dois grupos e não prometer o que não entrega. **O protótipo confirmou este furo** (seção 1.3): a inadimplência 90+ cai ~8%, e prever melhor quase não aumenta esse efeito. Daí o posicionamento da seção 1.4.
3. **Seleção adversa no consentimento.** Quem aceita compartilhar dados tende a ser o bom pagador. Os clientes mais arriscados podem recusar, e o efeito medido pode ficar inflado.
4. **Risco moral.** Se o cliente souber que "o banco ajusta quando estou apertado", ele pode passar a gastar mais nos meses bons, já que a parcela vai acompanhar.
5. **Previsibilidade de caixa do credor.** Bancos, e principalmente FIDCs que compram carteira, precificam com fluxo fixo. Parcela variável complica a modelagem de liquidez, a securitização e a contabilização (IFRS 9 / Res. CMN 4.966). O piso e o teto por parcela e a compensação dentro da carteira (seção 1.1) reduzem o problema, mas o efeito precisa ser medido.
6. **Comparar com o que já existe.** Muitos bancos já deixam o cliente escolher a data de vencimento, e a Belvo já debita no melhor dia. Por isso a Tempi não vende a data. O ganho incremental do **valor variável** e do **novo plano** sobre "escolha sua data" precisa ser provado no piloto, com um braço só de data no A/B.
7. **Erro de previsão no adiantamento.** Se o modelo prevê um mês bom e erra, a parcela maior pode *causar* o atraso que deveria evitar. Por isso a margem de segurança usa o cenário pessimista, e o cliente pode recusar o ajuste.
8. **Adiantar pode parecer cobrar mais.** Mesmo com o total igual, o cliente pode sentir que "a parcela subiu". A comunicação precisa mostrar o desconto pelo adiantamento e o alívio que vem depois.
9. **Renda espalhada em vários bancos.** O primeiro extrato real (seção 1.5) mostrou que uma conta só pode esconder a maior parte da renda. Se o cliente consentir só a conta do credor, a previsão fica cega, e a parcela pode ser calculada sobre uma sobra que não existe. Exigir ou incentivar o consentimento de todas as contas aumenta o atrito e pode piorar a seleção adversa do item 3.
10. **O novo plano depende de aceitação.** Se poucos clientes aceitam a oferta, o efeito some. A simulação precisa testar taxas de aceitação (50%, 70%, 100%), e o piloto precisa medir a real.
11. **O cliente pode aprender a "parecer apertado".** Tirar dinheiro das contas conectadas para ganhar alívio. Defesa: total preservado em valor presente, limite de 1 ou 2 novos planos por contrato e pedir todas as contas.

### 6.2 Furos regulatórios e jurídicos
1. **Contrato e CET.** Crédito com parcelas variáveis exige que o Custo Efetivo Total e o cronograma estejam claros na contratação. Mudar o cronograma depois pode ser interpretado como **novação/renegociação**, com obrigações próprias de informação ao consumidor (CDC e normas do BCB). Caminho provável: **contratos novos com cláusula de parcela flexível** (faixa de variação, regra de juros e direito de recusa definidos na contratação) e, nas carteiras antigas, o ajuste oferecido como **renegociação opcional**. Precisa de parecer jurídico antes do piloto.
2. **Finalidade do consentimento (LGPD + regras do Open Finance).** O consentimento é dado para uma finalidade específica e com prazo. Usar dados para "otimizar cobrança" precisa estar explicitamente declarado e não pode virar ferramenta de **cobrança abusiva** (ex.: debitar exatamente no dia em que o salário cai).
3. **Percepção de vigilância.** "O banco sabe quando eu recebo e me cobra na hora" pode ser visto como predatório, mesmo que a intenção seja ajudar. Isso é risco de imagem e de reclamação no BCB/Procon.
4. **Decisão automatizada.** A LGPD (art. 20) garante revisão de decisões automatizadas. Se o modelo afeta condições de crédito, precisa de explicabilidade.
5. **Dados de voluntários para treinar o modelo.** Treinar com extratos de pessoas físicas, mesmo pseudonimizados, é tratamento de dado pessoal: exige consentimento específico, prazo, exclusão e atendimento aos direitos do titular. O extrato também traz dados de terceiros (quem paga e quem recebe), que precisam ser pseudonimizados antes de qualquer uso. Estrutura descrita na seção 1.6.
6. **Papel regulatório da empresa.** Para acessar dados direto do Open Finance, a empresa precisa ser instituição participante ou operar **via parceiro autorizado** (agregador ou o próprio banco cliente). Isso define a arquitetura e o modelo de negócio.

### 6.2.1 Viabilidade jurídica do valor variável (pesquisa de nov/2026, não é parecer)

**Conclusão provisória:** viável em **contratos novos** desenhados para isso; difícil em contratos antigos. O maior risco não é o consumidor, é a **regra contábil de provisão** (Res. CMN 4.966).

| Ponto | O que diz a regra | Como a Tempi se encaixa |
|---|---|---|
| **Parcela desigual é permitida?** | Nada obriga parcelas iguais: tabela SAC, parcelas intercaladas e carência já são comuns. | Sem impedimento de princípio. |
| **Informação ao consumidor** (CDC arts. 52 e 54-B, Lei 14.181/2021) | Antes de contratar, informar CET, número, periodicidade e **montante das prestações**. | Contrato com **cronograma-base** (com CET) e **cláusula de ajuste** com regras fixas. Cada ajuste é avisado antes, com novo demonstrativo. |
| **CET** (Res. CMN 4.881/2020) | O CET é a taxa que iguala o valor liberado ao fluxo de pagamentos, mesmo com parcelas desiguais. | Se adiantamentos e alívios forem corrigidos pela taxa do contrato, a taxa efetiva **não muda**. Conferir o efeito do IOF e das tarifas. |
| **Provisão** (Res. CMN 4.966/2021) | "Reestruturação" é a renegociação com concessões feitas **por causa da piora relevante** do crédito do cliente. Ativo reestruturado é tratado como problemático, o que exige mais provisão. | **Risco principal.** Se o "alívio" for visto como concessão a quem piorou, o banco terá de provisionar mais, e o produto perde o sentido. Defesa: flexibilidade contratada **desde a origem**, aplicada por **regra objetiva a todos**, sem perda de valor presente. Isso **precisa de parecer contábil** (auditoria). |
| **Pix Automático** (Res. BCB 402/2024, IN BCB 513/2024) | Aceita autorização com **valor variável e teto** definido pelo pagador. Cobrança acima do teto é recusada. Periodicidade semanal, mensal, trimestral etc. | Encaixe direto: autorização mensal com teto igual a 150% da parcela-base. |
| **Novo plano antes do atraso** | Oferecido porque o cliente vai piorar, pode ser lido como concessão por piora, ou seja, reestruturação. | Regra objetiva no contrato desde a origem, no máximo 1 ou 2 vezes, valor presente preservado e escolha do cliente. Entra no parecer contábil. |
| **Contratos antigos** | Mudar o cronograma depois é aditivo ou renegociação, com consentimento e informações novas. Tende a cair na definição de reestruturação. | Oferecer só como **renegociação opcional**. O foco do produto são contratos novos. |

**Precedentes de mercado:** a Pontte (home equity) vende crédito "flexível", em que o cliente pode mudar o contrato, segundo o Brazil Journal. O revenue-based financing, em que o pagamento varia com a receita, é comum em crédito para empresas.

**Próximo passo:** dois pareceres antes do piloto. Um **jurídico** (direito bancário e do consumidor) sobre a cláusula de ajuste, e um **contábil** (auditoria) sobre a classificação pela Res. 4.966.

### 6.3 Furos de execução
1. **Medição causal é difícil e lenta.** Inadimplência leva meses para se materializar. Um piloto precisa de no mínimo 6–12 meses e uma carteira grande para mostrar diferença estatisticamente significativa.
2. **Integração.** O banco precisa conseguir *executar* a recomendação (mudar vencimento, valor, régua). Se o core bancário não suporta parcela variável, a recomendação morre no PowerPoint.
3. **Cold start de dados.** Sem histórico de "cobrança adaptada vs. resultado", o primeiro modelo será heurístico. Isso é aceitável, mas tem que ser dito.

### 6.4 E se a Tempi aumentar a inadimplência?

É a pergunta que todo gestor de risco vai fazer. A resposta é limitar o prejuízo **antes** de começar:

| Como pode falhar | Proteção |
|---|---|
| A previsão erra para cima e a Tempi cobra mais do que cabe | Regra assimétrica e cenário pessimista; na primeira fase, **só alivia** (nunca acima da original) |
| O cliente muda de comportamento | Grupo de controle sorteado; limite de novos planos; total preservado |
| Ajudar não adianta (renda caiu de vez) | Trava de alívio; novo plano; renegociação humana; superendividados fora |

E no piloto:
1. **Grupo de controle sorteado**, num número limitado de contratos.
2. **Critério de parada definido antes:** se o atraso 30+ do grupo Tempi passar o do controle em X pontos, o sistema volta para a parcela fixa.
3. **Só onde ajuda:** renda de aplicativo, sazonal e comissionada. Para CLT, a simulação não mostra ganho (90+ de 2,5% para 2,6%).
4. **Preço que divide o risco:** a perda de crédito é do credor; parte do preço da Tempi só é paga se o piloto melhorar os números (seção 9).

---

## 7. Riscos (resumo priorizado)

| # | Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|---|
| 1 | Ciclo de venda longo esgotar o caixa da startup | Alta | Alto | Começar por fintechs de crédito, na renegociação (o credor já está perdendo dinheiro e decide rápido); piloto pago e de baixo custo |
| 2 | Regulação de parcelas variáveis/CET travar o produto | Média | Alto | Parecer jurídico antes do piloto; valor variável em **contratos novos com cláusula de parcela flexível** (BNPL, crediário, crédito pessoal de fintech); nas carteiras antigas, como renegociação opcional; se o jurídico atrasar, começar pelo **novo plano como renegociação opcional**, que já é prática do credor |
| 2b | Erro de previsão fazer a parcela maior causar atraso | **Alta** | Alto | Margem de segurança no cenário pessimista, teto por parcela e direito de recusa do cliente. No primeiro extrato real, a margem furou em 38% dos meses (alvo: 20%), seção 1.5. Calibrar com extratos reais antes de aumentar parcela; até lá, a Tempi só **alivia** |
| 2c | Cliente consentir só parte das contas | Alta | Alto | Pedir todas as contas relevantes, mostrar quais faltam (transferências próprias de bancos não conectados), não aumentar parcela quando a visão estiver incompleta |
| 3 | Concorrência direta (Belvo já no mercado; outros agregadores e bureaus podem seguir) | **Alta** | Alto | Não vender a data. Diferenciar pelo valor variável e pelo novo plano antes do atraso, explicação, neutralidade de agregador, nicho de renda variável e prova A/B |
| 4 | Efeito pequeno na inadimplência grave (o protótipo indica ~8%) | **Alta** | Alto | Não vender redução grande da inadimplência 90+. Vender pagamento em dia, custo de cobrança, novo plano antes do atraso e crédito para renda variável (seção 1.4). Medir o piloto primeiro pelo atraso de 1–30 dias |
| 4b | Alívio e novo plano serem tratados como reestruturação (Res. CMN 4.966) | Média | Alto | Regra objetiva prevista no contrato desde a origem e igual para todos, sem perda de valor presente. Novo plano no máximo 1 ou 2 vezes, por escolha do cliente. Parecer contábil antes do piloto |
| 4c | A Tempi aumentar a inadimplência no piloto | Média | Alto | Começar só aliviando, grupo de controle, critério de parada, só renda variável, preço que divide o risco (seção 6.4) |
| 4d | Poucos clientes aceitarem o novo plano | Média | Médio | Simular com 50–100% de aceitação; testar a mensagem; medir no piloto |
| 5 | Incidente de segurança com dados financeiros | Baixa | Crítico | Extrato original nunca gravado em disco: só a versão pseudonimizada, com a chave separada (seção 1.6). Criptografia, acesso restrito, SOC 2 / ISO 27001 no roadmap |
| 6 | Uso do produto para cobrança agressiva (reputação) | Média | Médio | Política de uso no contrato; limites no produto (ex.: nunca recomendar débito no dia exato do crédito do salário sem folga) |
| 7 | Baixa taxa de consentimento | Média | Médio | Incentivo para o cliente final (desconto, isenção de multa, plano que cabe no mês) |

---

## 8. Ganhos possíveis

### 8.1 Para o credor (o que você vende)
Em ordem de confiança (seção 1.3):
- **Mais pagamentos em dia e cobrança mais barata**: menos ligações, régua de cobrança, multas contestadas e assessoria. É o ganho mais sólido.
- **Crescimento da carteira**: aprovar mais clientes de renda variável com risco controlado.
- **Novo plano antes do atraso**, que dá mais certo que o acordo depois da negativação.
- **Redução de perda e de PDD**: menos clientes chegam a 90+ dias de atraso, em escala modesta.
- **Retenção e LTV**: cliente que não foi negativado continua comprando e tomando crédito.
- **Narrativa de crédito responsável** para regulador, investidores e marketing.

**Exemplo ilustrativo (não é dado real):** uma carteira de R$ 500 milhões com perda anual de 8% perde R$ 40 milhões/ano.
- Uma redução de 5% dessa perda (de 8% para 7,6%, perto do que o protótipo indica) vale **R$ 2 milhões/ano**.
- Somando a economia em cobrança e a margem de novos clientes de renda variável, que precisam ser medidas no piloto, o contrato fica na faixa de **R$ 300–800 mil/ano**.
- O success fee deve ser atrelado às métricas que mudam rápido (pagamento em dia, atraso de 1–30 dias), não só à perda.

**Cada camada se liga a uma métrica que vira fee:**

| Camada | O que o credor ganha | Métrica |
|---|---|---|
| Ajuste do valor (aperto pontual) | Menos ligação, menos régua, menos atraso curto | Pagamento em dia, atraso 30+ |
| Novo plano antes do atraso | Menos contratos indo para cobrança judicial ou assessoria | Perda evitada (90+); na renegociação, acordos mantidos em dia após 6 meses |

### 8.2 Para o cliente final
- Parcela que cabe no fluxo de caixa real.
- Menos juros de mora e menos negativação.
- Sensação de ser tratado como pessoa, não como CPF.

---

## 9. Modelos de negócio

| Modelo | Como funciona | Prós | Contras |
|---|---|---|---|
| **SaaS por conta analisada** | R$ X por cliente/mês monitorado | Receita previsível | Difícil justificar preço antes de provar resultado |
| **Success fee** | % da inadimplência evitada vs. grupo de controle | Alinhamento total, fácil de vender | Exige medição acordada e confiança; receita demora |
| **Híbrido (recomendado)** | Mensalidade baixa de plataforma + success fee sobre a redução medida | Cobre custo fixo e captura o upside | Contrato mais complexo |
| **API por chamada** | Paga por recomendação gerada | Simples para fintechs integrarem | Comoditiza o produto |
| **White label para agregadores/billing** | Pluggy, Asaas etc. revendem como módulo | Distribuição rápida | Margem menor, depende do parceiro |
| **Gestão de carteira (fase futura)** | Comprar ou cogerir carteiras com o modelo aplicado (via FIDC) | Margem muito maior | Exige capital e licença; outro negócio |

**Recomendação:** começar com o **híbrido** em pilotos pagos com fintechs de crédito, na renegociação e no empréstimo pessoal. O cliente final não paga nada. Usar os resultados como case para depois chegar no varejo, em bancos médios e em parceiros de distribuição.

**Três cuidados no success fee:**
1. **Grupo de controle permanente** (ex.: 5–10% dos contratos sempre na parcela fixa). Sem ele, cada renovação vira briga sobre quanto do ganho veio da Tempi.
2. **Calcular sobre o que aparece rápido** (em dia, atraso 30+) e acertar a diferença com a perda real no fim do ano. A inadimplência 90+ leva um ano para aparecer.
3. **Crescimento de carteira fica fora do fee** por enquanto: é difícil atribuir. Usar como argumento de venda.

**Valores por fase** (estimativas, não validadas com credores; "[__]" = a definir):

| Fase | Quem paga | O que a Tempi cobra | Receita | Valuation (seção 13.3) |
|---|---|---|---|---|
| Pré-seed: validação | Ninguém | Nada (piloto de dados) | R$ 0 | R$ 6–12 mi |
| Seed: piloto | 1–2 fintechs de crédito | Piloto pago: R$ [__] | Só os pilotos | R$ 25–50 mi |
| Produção | Fintechs de crédito e digitais menores | Mensalidade R$ [__] + 15–20% do ganho | R$ 300–800 mil/ano por credor | – |
| Série A | 10–15 credores, incluindo financeiras de varejo | O mesmo | R$ 5–10 mi/ano | R$ 100–250 mi |
| Escala | Grandes digitais, agregadores | + API por chamada e white label | Teto Brasil: R$ 90–260 mi/ano | Saída típica R$ 50–200 mi |

---

## 10. Passos para implementação

### Fase 0 — Validação (0–3 meses)
- [ ] 15–20 entrevistas com gestores de risco e cobrança (fintechs, varejo, cooperativas). Perguntas principais: *"vocês mudariam o valor da parcela ou ofereceriam um novo plano antes do atraso se tivessem uma recomendação confiável?"* e *"quanto vale para vocês um acordo de renegociação que se mantém em dia?"*
- [ ] Parecer jurídico sobre parcela variável, CET, renegociação e finalidade de consentimento.
- [ ] Mapear o caminho de acesso a dados: parceria com agregador (Pluggy, Belvo, Klavi) ou via a própria instituição cliente.
- [x] **Protótipo com dados sintéticos** (feito em nov/2026): extratos no formato do Open Finance, calendário financeiro, modelo de ML, regras de valor, alívio e prorrogação, simulador e demo em Streamlit. Resultados na seção 1.3. É o material para as entrevistas.
- [x] **Integração com Open Finance** (feito em nov/2026): cliente da API da Pluggy, conversor de extrato real, sandbox e uma conta pessoal real conectada via MeuPluggy. Resultados na seção 1.5.
- [ ] **Validar o calendário com extratos reais de 20–50 pessoas** (todas as contas de cada uma, consentimento por escrito, dados só locais). Primeiro resultado (1 pessoa): o erro triplica e a margem pessimista não segura. Meta antes de qualquer piloto com credor: a margem segurar ~80% dos meses em extratos reais.
- [x] **Estrutura do piloto de dados** (feito em nov/2026): termo de consentimento (rascunho), pseudonimização antes de gravar e página de conexão com o widget da Pluggy, testada no sandbox. Seção 1.6.
- [ ] Pedir à Pluggy a liberação de contas reais de terceiros ("Liberar dados reais") e confirmar o plano para um piloto não comercial.
- [ ] Revisão jurídica do termo de consentimento (LGPD).
- [ ] Testar a página com outra conta real da responsável antes do primeiro voluntário.
- [ ] **Simular o novo plano** em `tempi/politicas.py` contra o ajuste mensal, com taxas de aceitação de 50%, 70% e 100%.
- [ ] Definir o **MVP**: **valor variável** (começando só com alívio) + **novo plano antes do atraso** + explicação de cada decisão. A data entra como parte do plano, não como produto. Se o parecer jurídico atrasar, começar pelo novo plano como renegociação opcional.

### Fase 1 — MVP e primeiro piloto (3–9 meses)
- [ ] Pipeline de dados: ingestão de transações via agregador, categorização (salário, Pix recebido, contas fixas), previsão de saldo diário e de sobra mensal.
- [ ] Modelo v1: heurísticas e modelos simples (detecção de recorrência de renda, séries temporais de saldo) com probabilidade de atraso por valor candidato.
- [ ] **Modelo da chance de atraso**, que dispara a oferta do novo plano (sinais do calendário: renda que não caiu, fatura maior, sobra baixa à frente).
- [ ] Otimizador v1: distribui a dívida entre os meses respeitando total, piso, teto, margem de segurança e neutralidade de juros.
- [ ] API de recomendação + painel para o time de cobrança do cliente + **tela do plano** para o cliente final (próximos meses e opções).
- [ ] Piloto com **grupo de controle** sorteado (A/B) e **critério de parada** definido antes. Começa só aliviando e oferecendo o novo plano; cobrar a mais só com a margem calibrada. Para pagamento em dia e atraso de 30+ dias, bastam poucos milhares de contratos por grupo e 3–4 meses.
- [ ] Segurança básica: criptografia, controle de acesso, logs, política LGPD, DPO.

### Fase 2 — Prova de resultado (9–18 meses)
- [ ] Medir atraso de 1–30, 30–60 e 90+ dias no grupo de teste vs. controle. Para enxergar uma queda de ~10% na inadimplência 90+ (ex.: de 13% para 11,7%), são precisos **~10 mil contratos por grupo** e 12 meses ou mais.
- [ ] Executar o **valor variável** via Pix Automático em escala, com contratos de parcela flexível.
- [ ] Modelos mais robustos (gradient boosting, uplift modeling para estimar *quem* se beneficia da mudança).
- [ ] Explicabilidade por cliente (por que esse valor e esse plano).
- [ ] Primeiro case publicável.

### Fase 3 — Escala (18+ meses)
- [ ] Certificações (ISO 27001 / SOC 2).
- [ ] Integrações prontas com cores bancários e plataformas de billing.
- [ ] Parcerias de distribuição (agregadores, billing, bureaus médios).
- [ ] Expansão para PJ/MEI e para FIDCs.

### Time mínimo inicial
- Fundador de negócio com rede em crédito/cobrança (o mais crítico).
- Cientista de dados com experiência em risco de crédito.
- Engenheiro de backend/dados.
- Jurídico/compliance terceirizado com experiência em BCB e LGPD.

---

## 11. Perguntas em aberto

1. ~~Qual é o primeiro cliente ideal?~~ **Decidido (v0.8):** fintechs de crédito e bancos digitais menores, na renegociação e no empréstimo pessoal. Varejo na fase 2 (seção 4.4).
2. O produto **recomenda** (o credor decide) ou **executa** (integra e muda a cobrança)? Recomendar é mais simples de regular; executar captura mais valor.
3. Como o **cliente final** percebe o produto? Vale testar comunicação: "ajustamos sua parcela ao seu mês" vs. "analisamos sua conta". E a mensagem do novo plano: quantos aceitam?
4. ~~Existe espaço para um produto B2C?~~ **Premissa atual (v0.8):** ferramenta de cobrança para o credor. B2C seria outro negócio e criaria dois clientes com interesses opostos. Confirmar.
5. **Quem assume o erro de previsão** quando a parcela maior gera atraso: o credor, a Tempi (via success fee menor) ou ninguém (o cliente pode recusar)?
6. Qual a **faixa de variação** que os credores aceitam? 60–150% é um ponto de partida para validar nas entrevistas.
7. **Quantas contas o cliente precisa conectar?** Se a renda está espalhada (seção 1.5), uma conta não basta. Vale testar incentivos (desconto, isenção de multa) para conectar todas, e uma regra: sem visão completa, a Tempi só alivia, nunca aumenta.
8. **Quantas vezes o novo plano** pode ser oferecido por contrato: 1 ou 2?
9. **Preço:** valor do piloto e da mensalidade (mínimo: o custo dos dados do agregador), e o tamanho do success fee.

---

## 12. Próximos passos sugeridos

1. Validar o roteiro de entrevistas e falar com os primeiros 5 gestores de risco/cobrança.
2. Confirmar os números das seções 2.1 a 2.3 nas fontes primárias (Estatísticas Monetárias e de Crédito do BCB, Mapa da Inadimplência da Serasa, dashboard do Open Finance Brasil) e montar o TAM/SAM/SOM por modalidade (cartão private label, BNPL, crediário, fintechs).
3. Consultar um advogado de direito bancário sobre parcela variável e Pix Automático.
4. ~~Construir o protótipo com dados sintéticos~~ (feito). ~~Conectar o Open Finance~~ (feito, seção 1.5). Agora:
   - liberar contas de terceiros na Pluggy e revisar o termo de consentimento (seção 1.6);
   - juntar extratos reais de 20–50 voluntários, com todas as contas de cada um, para calibrar a margem pessimista;
   - modelar uma a uma as entradas esporádicas grandes;
   - medir o efeito de conectar todos os bancos.
5. Nas entrevistas, perguntar quanto vale para o credor **aprovar mais clientes de renda variável**, **reduzir o custo de cobrança** e **manter acordos de renegociação em dia**, além da perda. Isso calibra o preço.
6. Implementar a regra do **novo plano** no simulador e comparar com o ajuste mensal; depois, o modelo da chance de atraso e a tela do plano na demo.
7. Consultar a marca **Tempi** no INPI (classes 36 e 42) e registrar um domínio disponível (`tempi.com.br` já está registrado; `usetempi.com.br` e `tempi.tec.br` estavam livres em nov/2026).

---

## 13. Chances de sucesso e valor da empresa

> Estimativas próprias, para orientar decisões. Não são uma avaliação formal. As faixas de valuation e de múltiplos são típicas do mercado de venture capital, mas variam muito com o momento do mercado e com o time.

### 13.1 Quanto dinheiro existe para capturar

Conta de baixo para cima (todos os números são estimativas):

| Passo | Valor |
|---|---|
| Carteira endereçável: cartão (~R$ 400 bi), mais crédito pessoal de fintechs, BNPL e crediário | ~R$ 500 bi |
| Parte em que o credor **não é o banco principal** do cliente (onde o Open Finance agrega dado novo) | ~45% → ~R$ 225 bi |
| Perda anual nessa carteira (~7%) | ~R$ 16 bi/ano |
| Perda evitada se o produto reduzir 4–8% dela (faixa indicada pelo protótipo) | R$ 0,6–1,3 bi/ano |
| Receita possível para o mercado de soluções (15–20% do ganho) | **R$ 90–260 mi/ano** |
| *Fora da conta:* economia em cobrança e crescimento de carteira em renda variável | a medir no piloto |

**Leitura:** só pela perda evitada, o mercado ficou um pouco menor que na versão anterior (era de R$ 120–320 mi). O que pode aumentá-lo são os ganhos que não dependem da perda: cobrança mais barata e, principalmente, **crédito para renda variável**, que faz o credor crescer. Continua sendo um mercado bom para uma empresa de software de **dezenas de milhões de reais de receita anual**. Não é sozinho um mercado de bilhões. Para chegar a esse porte, seria preciso expandir para outros países da América Latina, para crédito de empresas (MEI/PJ) ou para gestão de carteiras via FIDC.

### 13.2 Cenários em 7 anos

Supondo um time completo (fundador com rede em crédito, cientista de dados de risco e engenheiro) e um protótipo pronto:

| Cenário | Chance | O que acontece | Receita anual | Valor da empresa |
|---|---|---|---|---|
| **Não decola** | ~60% | Não consegue piloto pago ou não prova o efeito. Fecha ou vira contratação do time por outra empresa. | até R$ 2 mi | R$ 0–5 mi |
| **Nicho e aquisição** | ~25% | 10 a 25 clientes médios (fintechs de crédito, financeiras de varejo, cooperativas). Comprada por bureau, agregador ou plataforma de crédito, ou segue lucrativa e pequena. | R$ 10–30 mi | R$ 50–200 mi (5–7x a receita) |
| **Sucesso forte** | ~12% | Case público com grupo de controle, contratos com bancos digitais, referência em cobrança preventiva no Brasil. | R$ 60–120 mi | R$ 500 mi–1,2 bi (8–10x) |
| **Excepcional** | ~3% | Expansão para a América Latina ou entrada em gestão de carteiras. | R$ 200 mi+ | R$ 2 bi+ (unicórnio só no topo dessa faixa) |

**Leitura honesta:** o resultado mais provável é não dar certo, como na maioria das startups. Mas, se der, o resultado típico é uma **aquisição de R$ 50 a 200 milhões**, e há uma chance real, embora pequena, de passar de R$ 500 milhões. Sem um fundador com rede no setor de crédito, as chances de sucesso caem pela metade ou mais, porque a venda para instituições financeiras depende de confiança e contatos.

### 13.3 Quanto a empresa vale em cada etapa

| Etapa | O que precisa ter | Captação típica | Valor típico (pós-rodada) |
|---|---|---|---|
| **Hoje** (ideia, marca e análise) | — | — | Sem valor de mercado. O valor está na opção de executar. |
| **Pré-seed** | Time completo, protótipo e 2–3 cartas de intenção de credores | R$ 1–2 mi | R$ 6–12 mi |
| **Seed** | 1–2 pilotos pagos com sinal positivo contra o controle | R$ 5–12 mi | R$ 25–50 mi |
| **Série A** | R$ 5–10 mi de receita anual e resultado A/B publicável | R$ 30–80 mi | R$ 100–250 mi |

### 13.4 O que mais muda as chances

| Fator | Efeito |
|---|---|
| Fundador com rede em crédito e cobrança | O maior fator isolado. Encurta o ciclo de venda, que é o principal motivo de morte. |
| Primeiro piloto pago em até 12 meses | Prova que alguém paga. Sem isso, a captação seed fica muito difícil. |
| Valor variável e novo plano validados juridicamente | São o diferencial contra a Belvo. Se o contrato flexível for viável, a empresa vale mais; se não, a Tempi vira mais um produto de data, que a concorrência já vende. |
| Taxa de aceitação do novo plano | Se o cliente aceita, a Tempi resolve o caso que o ajuste mensal não resolve (renda que caiu) e chega antes do atraso. |
| Resultado causal (A/B) publicável | Transforma a venda: de "confie em nós" para "veja o número". O primeiro número deve ser pagamento em dia e atraso curto, que aparecem rápido. |
| Provar o caso de **crédito para renda variável** | Se o credor aprovar mais desse público com risco controlado, o valor por cliente sobe muito: o ganho passa a ser crescimento, não só perda evitada. |
| Reação da Belvo e dos bureaus | Se lançarem valor variável antes, a janela fecha. Velocidade importa. |

---

## 14. Fontes

Pesquisa feita em nov/2026. Muitas são reportagens ou agregadores que citam dados da Serasa e do BCB.

**Inadimplência (Serasa)**
- [Serasa: 84,2 milhões em setembro (O Cafezinho)](https://www.ocafezinho.com/2026-11-02/serasa-inadimplencia-bate-recorde-e-atinge-842-milhoes-de-brasileiros-em-setembro/)
- [Inadimplência atinge mais da metade dos adultos (Diário do Comércio)](https://diariodocomercio.com.br/economia/inadimplencia-atinge-metade-adultos/)
- [83,9 milhões em agosto (Radiumweb)](https://www.radiumweb.com.br/post/inadimplencia-brasil-839-milhoes-serasa-agosto-2026)
- [Inadimplentes crescem 38% em 10 anos (Exame)](https://exame.com/invest/minhas-financas/inadimplentes-no-brasil-crescem-38-em-10-anos-e-chegam-a-80-milhoes/)
- [10 anos do Mapa da Inadimplência (Serasa)](https://www.serasa.com.br/imprensa/10-anos-do-mapa-de-inadimplencia/)
- [5 em cada 10 adultos inadimplentes (Serasa)](https://www.serasa.com.br/imprensa/5-em-cada-10-brasileiros-adultos-estao-inadimplentes-no-brasil-aponta-serasa/)
- [Inadimplência cresce em junho (Serasa)](https://www.serasa.com.br/imprensa/inadimplencia-cresce-em-junho-serasa/)
- [49% têm múltiplas dívidas no mesmo banco (Serasa)](https://www.serasa.com.br/imprensa/49-dos-endividados-tem-multiplas-dividas-no-mesmo-banco-diz-serasa/)
- [Consumidores negativados em bancos e fintechs ao mesmo tempo (Serasa Experian)](https://www.serasaexperian.com.br/sala-de-imprensa/indicadores/quase-9-milhoes-de-consumidores-tem-dividas-negativadas-em-bancos-e-fintechs-ao-mesmo-tempo-revela-serasa-experian/)

**Crédito e rotativo (BCB)**
- [Inadimplência recorde em agosto (Neofin)](https://www.neofin.com.br/blog/inadimplencia-recorde-agosto-2026-banco-central)
- [Inadimplência chega a 5% (TMC)](https://tmc.com.br/economia/inadimplencia-recorde-banco-central-eleicoes/)
- [Rotativo: inadimplência chega a 66,2% (Seu Crédito Digital)](https://seucreditodigital.com.br/inadimplencia-rotativo-cartao-agosto-2026/)
- [Rotativo a 449,4% a.a. (Ceilândia News)](https://ceilandianews.com.br/18/04/inadimplencia-no-cartao-de-credito-atinge-4494-ao-ano-apos-novo-reajuste-da-taxa-rotativa/)
- [Inadimplência recorde e rotativo a 436% (Let's Money)](https://www.letsmoney.com.br/noticias/inadimplencia-recorde-rotativo-436-bc-julho-2026/)
- [Rotativo soma R$ 311 bilhões em 2026 (Brasil em Folhas)](https://www.brasilemfolhas.com.br/2026/10/rotativo-do-cartao-de-credito-bate-recorde-e-soma-r-311-bilhoes-em-2026/)

**Open Finance**
- [Open Finance em números (FintechNode)](https://www.fintechnode.com.br/dados/open-finance/)
- [Open Finance passa de 208 milhões de consentimentos (Let's Money)](https://www.letsmoney.com.br/noticias/open-finance-208-milhoes-consentimentos-governanca/)
- [Open Finance chega a 211 milhões (ABBC)](https://abbc.org.br/open-finance-chega-a-211-milhoes-de-consentimentos-ativos/)

**Pix Automático**
- [Pix Automático: 8,9 milhões de transações/mês (FintechNode)](https://www.fintechnode.com.br/fintech/pix-automatico-8-9-milhoes-cobrancas-mes/)
- [Pix Automático em setembro de 2026 (HaiPay)](https://www.haipay.net/news/pix-automatico-recurring-payments-september-2026)
- [Pix Automático movimenta R$ 3,5 bi (Seu Crédito Digital)](https://seucreditodigital.com.br/pix-automatico-movimenta-r-35-bi/)

**BNPL e crédito digital**
- [BNPL pode movimentar R$ 205 bilhões por ano (Finsiders)](https://finsidersbrasil.com.br/pagamentos/bnpl-pode-movimentar-r-205-bilhoes-no-brasil-por-ano/)
- [Pagaleve e Pix parcelado (Finsiders)](https://finsidersbrasil.com.br/reportagem-exclusiva-fintechs/a-pagaleve-quer-ser-sinonimo-de-pix-parcelado-no-e-commerce-e-em-breve-no-varejo-fisico/)
- [Pesquisa Crédito Digital 2026 (PwC)](https://www.pwc.com.br/pt/estudos/setores-atividades/financeiro/2026/pesquisa-credito-digital-2026.pdf)

**Concorrência direta**
- [Belvo lança cobrança por saldo via Open Finance (Let's Money)](https://www.letsmoney.com.br/credito/belvo-cobranca-inteligente-open-finance/)
- [Belvo lança solução de cobrança automática (Inforchannel)](https://inforchannel.com.br/2026/10/26/belvo-lanca-solucao-de-cobranca-automatica-em-meio-a-recorde-de-inadimplencia/)
- [Belvo: casos de uso de cobrança](https://belvo.com/pt-br/casos-uso/cobranca/)
- [Celcoin: plataforma de cobrança automatizada de crédito](https://celcoin.com.br/articles/plataforma-cobranca-automatizada-credito/)
- [Bancos e fintechs apostam em Open Finance e IA contra calote (Finsiders)](https://finsidersbrasil.com.br/economia-open/mercado-aposta-em-open-finance-para-antecipar-calote-das-empresas/)
- [Symend: plataforma para serviços financeiros](https://www.symend.com/solutions/financial-services)
- [FICO: gestão do aumento de inadimplência](https://marketplace.fico.com/blogs/how-manage-rise-credit-delinquencies)
- [Sutherland: IA em cobrança](https://www.sutherlandglobal.com/insights/blog/ai-and-the-new-science-of-collections)
- [AKUVO: modelo preditivo de cobrança](https://www.cuinsight.com/press-release/akuvo-introduces-a-new-predictive-data-model-marking-a-new-era-in-intelligent-collections/)

**Nubank e bancos (3T26)**
- [Nubank 2T26: inadimplência e conta principal (Seu Dinheiro)](https://www.seudinheiro.com/2026/empresas/nubank-roxo34-balanco-lucro-rentabilidade-roe-provisoes-inadimplencia-2t26-miql/)
- [Nubank: inadimplência chega a 6,9% (Economic News Brasil)](https://economicnewsbrasil.com.br/2026/08/13/nubank-e-inadimplencia-lucro-recorde/)
- [Nubank 3T26 (Euqueroinvestir)](https://euqueroinvestir.com/mercados/nubank-balanco-3t26-lucro-recorde)
- [Nubank 3T26 (BPMoney)](https://bpmoney.com.br/?p=436213)
- [Nubank 2T26: carteira e lucro (Safra)](https://oespecialista.safra.com.br/analise/nubank-lucro-crescimento-rentabilidade-2t26/)
- [Piora do crédito separa os bancões no 3T26 (Money Times)](https://www.moneytimes.com.br/piora-do-credito-separa-os-bancoes-no-3t26-quem-tem-mais-folego-para-proteger-lucros-e-dividendos-em-2027-miql/)
- [Qual banco atravessa a piora do crédito (Seu Dinheiro)](https://www.seudinheiro.com/2026/empresas/nem-o-itau-passou-ileso-mas-banco-do-brasil-paga-conta-bem-mais-salgada-afinal-qual-banco-consegue-atravessar-a-piora-do-credito-miql/)
- [PicPay: lucro com inadimplência em alta (TV Sim Brasil)](https://tvsimbrasil.com.br/brasil/negocios/noticia/2026/11/16/por-que-lucro-picpay-vem-inadimplencia-alta)

**Saldos de crédito (BCB)**
- [Inadimplência das famílias sobe em agosto (Agência Brasil)](https://agenciabrasil.ebc.com.br/radioagencia-nacional/economia/audio/2026-09/inadimplencia-das-familias-sobe-em-agosto-diz-banco-central)
- [Crédito e inadimplência em 2026 (Grupo EA)](https://grupoea.com.br/credito-cresce-inadimplencia-avanca-o-que-os-dados-de-2026-revelam-para-credores/)
- [Apresentação Galípolo, Febraban Tech 2026 (BCB)](https://www.bcb.gov.br/conteudo/home-ptbr/TextosApresentacoes/Apresentacao_GabrielGalipolo_FebrabanTech_24.8.2026.pdf)
- [Desaceleração do crédito e piora da inadimplência (Safra)](https://oespecialista.safra.com.br/bacen-credito-inadimplencia-analise-safra/)

**Viabilidade jurídica do valor variável (seção 6.2.1)**
- [Resolução CMN 4.881/2020, cálculo do CET (BCB)](https://www.bcb.gov.br/content/estabilidadefinanceira/especialnor/Resolu%C3%A7%C3%A3o4881.pdf)
- [Lei 14.181/2021, superendividamento (Planalto)](https://www.planalto.gov.br/ccivil_03/_Ato2019-2022/2021/lei/L14181.htm)
- [CDC art. 54-B (LegJur)](https://www.legjur.com/legislacao/art/LEI_00080781990-54-B)
- [Resolução CMN 4.966, guia PwC](https://www.pwc.com.br/pt/setores-de-atividade/financeiro/2023/resolucao-4966_23-VF-15-12.pdf)
- [IN BCB 643/2025, conceito de reestruturação (Okai)](https://okai.com.br/documento/2025-07-17/instrucao-normativa-bcb-n-643)
- [McKinsey: novas regras de provisionamento](https://www.mckinsey.com/br/our-insights/muito-alem-do-contabil)
- [Guia do Pix Automático (BCB)](https://www.bcb.gov.br/content/estabilidadefinanceira/pix/automatico/guia_pix_automatico.pdf)
- [IN BCB 513/2024, Pix Automático (Normas Brasil)](https://www.normasbrasil.com.br/norma/instrucao-normativa-513-2024_463899.html)
- [Pontte, a fintech dos empréstimos flexíveis (Brazil Journal)](https://braziljournal.com/pontte-a-fintech-dos-emprestimos-flexiveis)
