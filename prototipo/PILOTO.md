# Protocolo do piloto de dados

*Versão 1 (30/11/2026). Complementa a seção 1.6 de `analise-de-negocio.md`.*

## 1. Objetivo

Medir e calibrar a **previsão da sobra do mês** com extratos reais de voluntários, antes de qualquer decisão de parcela com cliente de verdade.

Perguntas que o piloto responde:

1. **O calendário financeiro prevê melhor que uma regra simples** (média dos 3 meses anteriores) em renda real?
2. **A margem pessimista protege?** Hoje a sobra real fica abaixo dela em 38% dos meses, contra o alvo de 20%. Quanto ela precisa crescer?
3. **Onde a previsão quebra?** Em que perfil de renda, em que dia do mês e por qual comportamento (como a fatura paga antes do vencimento).

Perguntas que o piloto **não** responde: se a Tempi reduz atraso ou inadimplência, se o cliente aceita o novo plano e quanto o credor ganha. Ninguém recebe crédito nem cobrança. Essas perguntas são do piloto com credor.

## 2. Antes de começar (bloqueios)

| Item | Responsável | Status |
|---|---|---|
| Revisão jurídica do termo de consentimento (LGPD), `conexao/termo.html` v2 | advogado(a) | pendente |
| Pluggy liberar contas reais de terceiros ("Liberar dados reais") e plano compatível | Tempi + Pluggy | pendente |
| Computador da coleta com disco criptografado; `.env`, `.chave_pseudonimos` e `dados_reais/` fora do git e de nuvens sincronizadas | responsável | conferir |
| Critérios de sucesso (seção 6) congelados neste arquivo, com commit, **antes** da Fase 1 | equipe | este documento |

## 3. Fases

| Fase | Pessoas | Objetivo | Duração | Segue se... |
|---|---|---|---|---|
| **0. Ensaio** | 5–10 próximas | Testar o fluxo de ponta a ponta: termo, conexão, quantos bancos cada pessoa tem, tempo por pessoa, erros da Pluggy | 1–2 semanas | ≥ 80% conectam sem ajuda técnica além da sessão e ≥ 70% conectam todos os bancos (C0) |
| **1. Coleta** | 30–50 com cotas | Responder às 3 perguntas | 4–6 semanas | — |
| **2. Ajuste** | os mesmos | Recalibrar a margem e corrigir regras **só com o grupo de desenvolvimento**; no fim, rodar uma vez no grupo reservado | 2–4 semanas | — |

Como o Open Finance entrega até 12 meses de histórico, **não é preciso esperar meses**: a avaliação refaz o passado. Cada pessoa com 12 meses gera cerca de 48 previsões (8 meses testáveis × 6 dias de decisão).

Os dados da Fase 0 entram na Fase 1 se o termo for o mesmo.

## 4. Quem entra

**Critérios de entrada**
- 18 anos ou mais, conta em banco que esteja no Open Finance.
- Usa a conta conectada no dia a dia há pelo menos **6 meses** (o script exige 6 meses completos).
- Topa conectar **todos os bancos onde recebe ou paga coisas**. Uma conta só engana: o extrato real testado recebia dinheiro de 5 bancos não conectados.
- Aceitou o termo de consentimento na página (versão registrada pelo servidor).

**Não entram**
- Quem trabalha na Tempi ou tem acesso aos dados da coleta (exceto na Fase 0).
- Contas de empresa (PJ). MEI entra só se usa a conta PF para a vida pessoal.

**Saem da análise, sem sair do piloto**
- Menos de 6 meses completos de extrato.
- Bancos faltando: entram, mas são analisados à parte (o script mostra o C0).

## 5. Cotas por perfil

O ganho da Tempi está na renda variável. Se a amostra for só de amigos CLT, o piloto mede o caso fácil.

| Perfil (pergunta na página de conexão) | Meta na Fase 1 (de 40) |
|---|---|
| Aplicativo ou entregas | 8 |
| Comissão ou vendas | 6 |
| Autônomo, MEI ou bicos | 6 |
| Renda de temporada | 2+ (se aparecer) |
| **Subtotal renda variável** | **≥ 20 (metade)** |
| Salário fixo (CLT, servidor, estágio) | até 14 |
| Bolsa, mesada, aposentadoria, outro | até 6 |

- O perfil é **declarado** na página (só a categoria, sem valores) e gravado em `dados_reais/perfis.csv`.
- O script também mede a renda: é **variável** se o desvio das entradas mensais passa de 25% da média. As duas classificações aparecem no relatório. Quando a pessoa não declarou, vale a medida.
- Recrutamento de renda variável: grupos de motoristas e entregadores, conhecidos em vendas e indicação dos próprios participantes. Se a cota não fechar, o resultado da renda variável fica como "amostra pequena" e não é vendido como validado.

## 6. Critérios de sucesso (definidos antes de ver os dados)

Cada pessoa pesa igual: primeiro a mediana por pessoa, depois entre pessoas. Os erros são medidos em **% da entrada mensal típica** da pessoa, para juntar rendas diferentes. Com menos de **10 pessoas** elegíveis o script mostra os números sem veredito.

| | Critério | Meta | Ponto de partida (1 conta real, nov/2026) |
|---|---|---|---|
| C0 | Pessoas com todos os bancos conectados | ≥ 70% | 0 de 1 |
| C1 | Sobra real abaixo da **margem recalibrada**, medida sem olhar a própria pessoa (deixa-uma-fora) | entre 15% e 25% | 38% com a margem atual |
| C2 | Erro do calendário menor que o da média de 3 meses | ≥ 20% menor | 3% menor |
| C3 | C2 só nas pessoas de renda variável | ≥ 20% menor, com ≥ 10 pessoas | — |
| C4 | Identificação antecipada: a Tempi aponta o **primeiro aperto** antes do mês começar (ver abaixo) | alarme em ≥ 50% dos primeiros apertos, com alarme em ≤ 25% dos meses sem aperto; veredito só com ≥ 15 primeiros apertos | 2 primeiros apertos no grupo de desenvolvimento: alarme pegou 1, com 27% de alarme falso (dez/2026) |

**C4 – identificar antes da dívida.** A tese é primeiro achar quem vai apertar e só depois sugerir o plano. C1 a C3 medem se a sobra é bem prevista; o C4 mede se isso serve para achar a pessoa a tempo.

- **Aperto:** mês com transação nas categorias da Pluggy *Late payment and overdraft costs* (multa por atraso, cheque especial) ou *Interests charged* (juros). Ainda a acrescentar: fatura paga perto do mínimo (as faturas trazem `minimumPaymentAmount`).
- **Primeiro aperto:** aperto depois de pelo menos 2 meses sem aperto. É o caso que importa: quem já está apertando é achado pela regra óbvia "apertou no mês passado" (no grupo de desenvolvimento ela pega 13 de 16 apertos, com 81% de acerto), e para essa pessoa a Tempi já chega tarde.
- **Sem olhar o futuro:** a previsão usa só os dados até o dia 1 do mês. Juros e multas também são saídas no extrato, então nada do próprio mês entra.
- **Pontuação:** queda da sobra prevista em relação à sobra típica da própria pessoa (não o valor absoluto: com banco faltando, a sobra pessimista fica abaixo de zero em quase todos os meses e o alarme vira ruído). O corte do alarme é ajustado só no grupo de desenvolvimento.
- **Quem tem banco faltando** entra à parte: os juros podem estar no banco não conectado.
- **Tamanho:** primeiros apertos são raros (2 em 7 pessoas e 53 meses no grupo de desenvolvimento). Com 25–50 pessoas o C4 provavelmente fica **descritivo**; a validação de verdade é na carteira de um credor, onde o desfecho é o atraso real da parcela.

**O que fazer com o resultado**

| Resultado | Decisão |
|---|---|
| C1, C2 e C3 passam | Margem recalibrada vira padrão. Seguir para o piloto com credor, aliviando primeiro. |
| C1 passa, C2 não | A margem funciona, mas o calendário não supera a regra simples. Usar a regra mais simples na previsão central, manter o calendário para **explicar** a decisão e investigar por dia (depois do fechamento da fatura ele costuma ganhar). |
| C1 não passa nem recalibrada | A incerteza é grande demais para decidir valor. Restringir o produto ao **novo plano** (renegociação) e aos dias depois do fechamento da fatura, e só aliviar, nunca cobrar a mais. |
| C3 falha e C2 passa | A Tempi funciona onde menos importa. Rever o posicionamento "crédito para renda variável" antes do pitch. |
| C4 passa | A Tempi acha o aperto antes dele: é o argumento central para o credor ("aja antes da dívida"). |
| C4 falha com amostra suficiente | A previsão de sobra serve para **dimensionar** o plano, mas não para **achar** quem vai apertar. Identificar exige outros sinais (atraso em outras contas, uso crescente do limite) ou o histórico do credor. |
| C4 sem amostra suficiente | Mostrar como descritivo e levar a pergunta para o piloto com credor. |

## 7. Análise

```bash
python avaliar_piloto.py            # durante a Fase 2: só o grupo de desenvolvimento (C0 a C4)
python avaliar_piloto.py --final    # UMA vez, no fim, com o grupo reservado
python validar_extrato.py --arquivo dados_reais/participante_<CÓDIGO>.json   # olhar uma pessoa
```

- **Grupo reservado:** um terço das pessoas, sorteado pelo código do participante (sempre o mesmo grupo). Ninguém olha esses extratos nem ajusta regras com eles. Os números de C1 a C3 que vão para pitch ou investidores são os do `--final`.
- **Recalibração:** o script mostra o fator da margem pessimista que dá 20% (hoje 0,84 desvio) e quanto ela fura quando o fator é medido sem a pessoa. Mudar `Z_PESSIMISTA` em `tempi/calendario.py` só com o grupo de desenvolvimento.
- **Por dia:** o relatório separa os dias 1, 6, 11, 16, 21 e 26. A hipótese é que a previsão melhora muito depois do fechamento da fatura (dia ~21).
- **Saída:** na tela, só números agregados. O detalhe por pessoa vai para `dados_reais/avaliacao/`, fora do git.
- **ML:** com 30–50 pessoas não dá para treinar o modelo de gradient boosting só com dados reais. Os dados reais servem para avaliar e calibrar. Treinar de verdade fica para quando houver centenas de pessoas (carteira de um credor).

## 8. Roteiro da sessão de coleta

**A distância, pelo celular (padrão para a Fase 1):** gere o link no painel e mande para a pessoa ("Copiar mensagem"). O termo está na própria página (`conexao/termo.html`), e o aceite fica registrado com a versão. A página explica tudo e a pessoa conecta os bancos sozinha. Combine um horário em que o servidor e o túnel estejam ligados e fique disponível por mensagem. Depois, confira em `dados_reais/` se o arquivo chegou e quantos bancos ficaram faltando.

**Presencial (~20 min, no computador da responsável):**

1. Explicar o piloto em 1 minuto: só treinar a IA, ninguém recebe oferta, pode sair quando quiser.
2. Mostrar o termo (link na etapa de consentimento) e dar tempo para a pessoa ler. Não é preciso assinar papel: o aceite fica registrado com data, hora e versão.
3. Abrir `python conectar.py` e entregar o computador. A pessoa lê como os dados são usados, marca o consentimento e escolhe o perfil de renda.
4. Antes de conectar, perguntar: **"Em quais bancos você recebe ou paga coisas?"** Anotar só o número de bancos, sem nomes.
5. Conectar um banco por vez. Se a página avisar de transferências vindas de outro banco, pedir para conectar esse também.
6. Conferir que a pessoa anotou o código do participante e clicar em **Encerrar e limpar a tela** antes da próxima.
7. Registrar numa planilha separada, **sem nome**: código, bancos declarados, bancos conectados, tempo gasto e problemas.

## 9. Dados e LGPD

- Prazo máximo de 6 meses; tudo é apagado em até 30 dias depois do fim do piloto, inclusive `dados_reais/avaliacao/` e a chave de pseudônimos.
- Pedidos chegam por stemarq.contato@gmail.com (o contato que a página mostra) ou por quem enviou o link. Prazo prometido: 15 dias.
- A própria pessoa pode sair na hora: pelo link dela, o botão "Sair do piloto e apagar meus dados" faz a mesma exclusão do painel, e o link deixa de funcionar. Em `exclusoes.csv`, a coluna `pedido_por` diz se veio da pessoa (`participante`) ou do painel.
- Pedido de exclusão por e-mail: no painel, ache a pessoa pelo código ou pelo rótulo e clique em **Excluir dados**. O botão apaga as conexões dela na Pluggy, os `participante_<CÓDIGO>*.json`, as linhas dela em `perfis.csv` e em `dados_reais/avaliacao/`, e o rótulo e o código no convite. Ficam só `consentimentos.csv` e `exclusoes.csv`, com o código, como prova. Se alguma conexão na Pluggy falhar, o botão continua lá para tentar de novo.
- Depois de uma exclusão, rode a avaliação de novo. Se o modelo já tiver sido treinado, o próximo treino sai sem a pessoa.
- No fim do piloto, os dados de todos são apagados; o que fica é a previsão treinada (números gerais), como a página avisa.
- Ninguém recebe relatório, análise nem resultado individual. A participação é só para treinar e avaliar a previsão.

## 10. Cronograma sugerido

| Semana | O quê |
|---|---|
| 0 | Termo revisado, Pluggy liberada, critérios congelados (commit deste arquivo) |
| 1–2 | Fase 0 com 5–10 pessoas; ajustes no fluxo |
| 3–8 | Fase 1: recrutamento com cotas e coleta |
| 9–11 | Fase 2: análise, recalibração e rodada final no grupo reservado |
| 12 | Resultado na `analise-de-negocio.md` e decisão (seção 6) |
