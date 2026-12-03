# Protótipo Tempi

Simulação de "parcela fixa vs. Tempi" numa carteira **sintética**: quando e quanto cobrar cada parcela.

> Os clientes são inventados. O resultado mostra que a lógica funciona e como cada regra se comporta, **não** o tamanho real do ganho. Isso só vem de dados reais (piloto ou histórico de uma carteira).

## Como rodar

```bash
pip install -r requirements.txt
python rodar_simulacao.py                       # 5.000 clientes, previsão pelo calendário financeiro
python rodar_simulacao.py --previsao ml         # ML + calendário (treino leva ~1 min)
python rodar_simulacao.py --previsao estatistica  # só totais do mês (versão antiga)
python rodar_simulacao.py --prorrogacao 0       # sem prorrogação de prazo (padrão: até 3 meses)
python rodar_simulacao.py --n 20000 --seed 7
python -m unittest discover -s testes           # testes das regras
```

Resultados em `resultados/`: métricas em CSV, gráfico `comparacao.png` e um cliente de exemplo.

### Demo visual (Streamlit)

```bash
streamlit run app.py        # abre em http://localhost:8501
```

- **Carteira:** parcela fixa vs. Tempi, todos os cenários e inadimplência por perfil. As regras (faixa, margem, trava, prorrogação, aviso) e o método de previsão mudam na barra lateral e a simulação roda de novo.
- **Cliente:** mês a mês, a sobra real, a prevista, a estimada no dia da decisão, a parcela fixa, a parcela da Tempi e os atrasos. Em **"Como a Tempi viu o mês"**, a agenda do calendário financeiro no dia do aviso: cada renda, conta, fatura e o ritmo de gastos, com o que já aconteceu, o que ainda era esperado e a certeza.
- **Como funciona:** as regras em texto, para apresentar.

### Extratos reais (Open Finance via Pluggy)

Testa o calendário financeiro com extratos de verdade. A Pluggy usa a mesma API para os dois casos:

| Caso | Como conectar | Comando |
|---|---|---|
| **Sandbox** (dados fictícios do "Pluggy Bank") | Só as chaves da API | `python validar_extrato.py --sandbox` |
| **Suas contas** (MeuPluggy) | Conecte os bancos em meu.pluggy.ai; no painel, crie um item com o conector MeuPluggy | `python validar_extrato.py --item <ITEM_ID>` |
| Download já salvo | – | `python validar_extrato.py --arquivo dados_reais/<arquivo>.json` |

1. Crie a conta em https://dashboard.pluggy.ai e copie o Client ID e o Client Secret.
2. Copie `.env.exemplo` para `.env` e preencha. O `.env` e a pasta `dados_reais/` estão no `.gitignore`: chaves e dados financeiros nunca vão para o git.
3. Rode um dos comandos acima. O relatório mostra:
   - os fluxos reconhecidos (renda, contas, fatura...);
   - o erro da previsão da sobra do mês nos meses passados, contra uma previsão simples;
   - a agenda do mês atual.

O MeuPluggy é grátis e para **uso pessoal** (até 5 conexões, sem uso comercial). Para contas de outras pessoas, é preciso o consentimento delas e um plano da Pluggy que permita isso.

**Página para participantes do piloto** (`conectar.py`, roda no computador da responsável):

    python conectar.py              # contas reais (exige "dados reais" liberado na Pluggy)
    python conectar.py --sandbox    # teste com o Pluggy Bank

Abre em http://localhost:8600 e só aceita conexões do próprio computador.

**Pelo celular de cada participante.** Os dados continuam só no seu computador; um túnel HTTPS dá um endereço público ao servidor. A Pluggy exige HTTPS (e não aceita localhost) para devolver a pessoa à página depois da autorização no app do banco.

    cloudflared tunnel --url http://localhost:8600            # endereço novo a cada vez (bom para testar)
    python conectar.py --publico https://<endereco-do-tunel>  # outro terminal
    python conectar.py --publico https://<endereco-do-tunel> --convite 5   # 5 links, um por pessoa

- Com `--publico`, só entra quem tem um **link de convite** (vale 14 dias). Os convites ficam em `dados_reais/convites.json`, com o consentimento e o perfil marcados (sem dado pessoal).
- O estado de cada participante fica no servidor. Quem volta do app do banco, ou abre o link de novo, continua de onde parou.
- A conexão é registrada por três caminhos, porque a Pluggy não documenta como a página recupera a conexão na volta do banco: o widget avisa a página, a página consulta o servidor e a Pluggy avisa o servidor por webhook (`/api/webhook`). O mesmo banco nunca é baixado duas vezes.
- Para o piloto de verdade, use um endereço fixo. O caminho da equipe é o servidor Linux próprio com Tailscale Funnel: copie a pasta `prototipo` (com `.env` e `.chave_pseudonimos`) e rode `bash servidor/instalar.sh`. O script cria o serviço `tempi-piloto` no systemd e publica a página em `https://<máquina>.<tailnet>.ts.net` (com `NOME=tempi`, a máquina vira `tempi`). Os convites se geram no painel, em `https://<máquina>.<tailnet>.ts.net:8443`, que só abre nos aparelhos da sua rede Tailscale. Se o endereço mudar, o convite continua valendo: troque só o começo do link.
- Banco que não conecta: a pessoa pode **enviar o extrato em arquivo** (OFX, CSV ou PDF, 6 meses ou mais; o ideal são 12). O servidor lê e pseudonimiza na memória, grava no mesmo arquivo da pessoa e conta como mais um banco; o arquivo original não é guardado. Leitura em `tempi/fontes/arquivo.py`. PDF é lido por heurística (linhas com data, descrição e valor); se não der, a página pede OFX ou CSV.
- O painel tem a aba **Dashboard** (`#dashboard`), com o mesmo login: meta de participantes (1 banco ok já conta; com `TEMPI_META_MIN_BANCOS=2`, só 2+ bancos diferentes), funil, convites parados, conexões por banco e saúde do servidor. Só contagens e o começo de cada convite. Meta, prazo e fim do trial da Pluggy ficam no `.env` (`TEMPI_META_QUALIFICADOS`, `TEMPI_META_MIN_BANCOS`, `TEMPI_META_DATA`, `TEMPI_PLUGGY_TRIAL_FIM`). Avisos da Pluggy e coletas são registrados em `dados_reais/eventos.jsonl`, sem convite, código ou nome. Os números estão em `dashboard.py`.
- Se o painel da Pluggy restringe os domínios que podem abrir o widget, inclua o domínio do túnel. A página fica em `conexao/` (HTML, CSS e JS sem build, no visual da marca) e o servidor usa só a biblioteca padrão do Python. As etapas:
1. **Início:** o que é o piloto, em uma tela.
2. **Seus dados:** para que servem, o que não fazemos, o que é coletado, como chega (Open Finance via Pluggy), como protegemos (com um exemplo de transação antes e depois da pseudonimização), prazo e direitos, mais perguntas comuns.
3. **Consentimento:** duas autorizações obrigatórias e duas opcionais. O servidor só gera o token da Pluggy com elas marcadas.
4. **Sua renda:** perfil de renda (só a categoria), gravado em `dados_reais/perfis.csv` para as cotas.
5. **Bancos:** widget oficial da Pluggy, um banco por vez. Cada extrato é baixado e pseudonimizado na memória e gravado em `dados_reais/`, juntando todos os bancos da mesma pessoa num arquivo. A página avisa de quais bancos vêm transferências próprias ainda não conectadas. O consentimento fica em `dados_reais/consentimentos.csv`, sem nome nem CPF.
6. **Pronto:** o código do participante, para pedir os dados ou a exclusão. "Encerrar e limpar a tela" deixa a página pronta para a próxima pessoa; nada fica guardado no navegador.

A coleta fica em `tempi/fontes/coleta.py`.

**Protocolo e avaliação do piloto:** critérios de entrada, cotas, métricas e critérios de sucesso em [`PILOTO.md`](PILOTO.md). `python avaliar_piloto.py` mede o erro da previsão e a margem pessimista em todos os participantes, com um terço reservado para o teste final (`--final`).


**Pseudonimização:** o download é pseudonimizado na memória e só essa versão vai para `dados_reais/`.
- Saem nomes, descrições livres e números de conta.
- CPF/CNPJ viram códigos do mesmo tamanho, sempre iguais para o mesmo documento.
- A chave dos códigos fica em `.chave_pseudonimos`, também fora do git.
- A previsão é idêntica com e sem pseudonimização (testado).
- Para converter arquivos antigos: `python -m tempi.fontes.pseudonimizar dados_reais/<arquivo>.json --apagar-original`.

Módulos: `tempi/fontes/pluggy.py` (cliente da API), `tempi/fontes/pseudonimizar.py` e `tempi/fontes/extrato.py`. O segundo junta as contas, remove transferências entre contas próprias e aplicações, agrupa por CPF/CNPJ ou descrição e separa fatura, fluxos recorrentes e gasto do dia a dia.

## Como funciona

| Módulo | O que faz |
|---|---|
| `tempi/dados.py` | Gera o **extrato** de cada cliente no formato do Open Finance: transações por contraparte (salário, repasses semanais de aplicativo, comissão, 13º, seguro-desemprego, Pix de família; aluguel com reajuste anual, luz mais cara no verão, água, internet, escola, parcela de outro banco, fatura do cartão maior em janeiro, IPVA e emergências), com atrasos ocasionais no pagamento das contas, e o **gasto essencial do dia a dia** (mais alto no fim de semana e logo depois que o dinheiro entra). 12 meses de histórico + empréstimo de 6, 10 ou 12 parcelas. Perfis: CLT, aplicativo, comissionado, sazonal e ~10% de superendividados. |
| `tempi/calendario.py` | **Calendário financeiro.** Sem saber o que cada contraparte é, descobre no histórico o que é recorrente (mensal, semanal), o valor e o dia típicos e a variação. No dia da decisão soma o que já aconteceu no mês com o que ainda falta de cada fluxo e dá uma estimativa central e uma pessimista. Sabe que a fatura do cartão fica conhecida no fechamento, que o 13º vem do mesmo CNPJ do salário e avisa quando a renda não caiu no dia de costume. Também prevê os meses seguintes e monta a **agenda** que explica cada decisão. |
| `tempi/modelo.py` | **Modelo de aprendizado de máquina** (gradient boosting, scikit-learn) para a sobra do mês, treinado só com os meses do histórico de todos os clientes. Usa o calendário como entrada e corrige o que ele erra. Estimativa central (mediana) e pessimista (percentil 20). |
| `tempi/previsao.py` | Previsão estatística simples (mediana + sazonalidade dos totais) e escolha do **dia de vencimento**, refazendo o histórico com cada dia possível. |
| `tempi/otimizador.py` | Plano de valores feito na contratação (proporcional à capacidade prevista, valor presente preservado). |
| `tempi/politicas.py` | Regras de cobrança. A **Tempi** (`RevisaoMensal`) decide o valor 3 dias antes de cada vencimento. |
| `tempi/simulador.py` | Simula dia a dia: entradas, contas, gastos, pagamento (parcela inteira, mais antiga primeiro), multa de 2% e mora de 1% ao mês, prorrogações. |

### Regras da Tempi (`RevisaoMensal`)

1. **Previsão do mês:** no dia do aviso, estima quanto vai sobrar no mês (calendário financeiro + ML) e os meses seguintes (calendário).
2. Parte da **parcela neutra** (anuidade do saldo devedor) e repassa metade da diferença entre a capacidade estimada do mês e a esperada.
3. **Regra assimétrica:** cobrar menos basta haver sinal de aperto; cobrar mais só com folga confirmada no cenário pessimista. Na dúvida, parcela neutra. Nunca passa de 85% da capacidade estimada.
4. Cada parcela fica entre **60% e 150%** da original.
5. **Total preservado** em valor presente, à taxa do contrato.
6. **Trava de alívio:** só alivia se os meses seguintes tiverem folga para recuperar. Se o aperto parece permanente, mantém a parcela neutra.
7. **Prorrogação, com pouca flexibilidade:** se o cliente passa **2 meses seguidos** sem conseguir pagar nem o piso e sem folga à frente, o prazo cresce em até **3 meses**, **uma única vez** por contrato. Usa o menor acréscimo que faz a parcela caber e nunca deixa a parcela abaixo do piso. Juros à taxa do contrato (total igual em valor presente). Quem continua sem folga depois disso é **sinalizado para renegociação**.
   É limitada de propósito: pela Res. CMN 4.966, alongar prazo por piora do cliente pode caracterizar reestruturação (ativo problemático, mais provisão). A defesa é ser uma regra objetiva, prevista no contrato desde a origem, para todos.

## Resultados

### Qualidade da previsão da sobra do mês (no dia da decisão, meses do empréstimo, seed 42, 3.000 clientes)

| Método | Erro mediano | Real abaixo do pessimista (alvo 20%) |
|---|---|---|
| Estatística (só totais) | R$ 243 | 37% (margem de segurança furada) |
| Calendário financeiro, sem treino | R$ 216 | 16% |
| ML só com totais | R$ 212 | 18% |
| **ML + calendário** | **R$ 196** | **21%** |

Sobra real mediana: R$ 1.109. Para os **meses seguintes** (usados na trava e na prorrogação), o calendário erra R$ 427 contra R$ 541 da estatística.

### Inadimplência (média de 3 carteiras de 3.000 clientes, sem superendividados)

| Cenário | Em dia | Atraso 30+ | Inadimplência 90+ | Não recebido | Prorrogados | Sinalizados |
|---|---|---|---|---|---|---|
| Parcela fixa | 70,5% | 28,1% | 13,5% | 0,52% | – | – |
| Tempi, previsão estatística | 78,0% | 25,6% | 12,7% | 0,54% | 23,1% | 20,5% |
| Tempi, calendário | 77,9% | 25,7% | 12,8% | 0,52% | 21,4% | 20,0% |
| **Tempi, ML + calendário** | **78,1%** | **25,3%** | **12,4%** | **0,52%** | **20,3%** | **18,4%** |

Por perfil (seed 42, 5.000 clientes, ML + calendário), inadimplência 90+ fixa → Tempi: aplicativo 25,8% → 24,3%, sazonal 26,7% → 24,9%, comissionado 6,8% → 5,9%, CLT 2,5% → 2,6%.

### Efeito da prorrogação (versão anterior dos dados, previsão estatística)

| Tempi… | Atraso 30+ | Inadimplência 90+ | Não recebido | Prorrogados | Sinalizados |
|---|---|---|---|---|---|
| sem prorrogação | 25,7% | 12,4% | 0,34% | – | 34,8% |
| prorroga após 1 mês de aperto | 22,9% | 11,0% | 0,38% | 34,4% | 29,4% |
| **prorroga após 2 meses (padrão)** | 24,3% | 11,7% | 0,36% | 22,4% | 19,6% |
| prorroga após 3 meses | 25,3% | 12,5% | 0,34% | 14,3% | 12,4% |

## O que aprendemos

- **A data certa** aumenta muito as parcelas pagas em dia (+8 a +11 pontos), mas quase não reduz a inadimplência grave.
- **Com a Tempi completa**, atraso 30+ cai ~10% e inadimplência 90+ ~8% em relação à parcela fixa, com o mesmo valor não recebido. O ganho fica em renda de aplicativo, sazonal e comissionada. Com o calendário, CLT deixou de ser prejudicado de forma relevante.
- **O calendário financeiro prevê bem sem treino nenhum** e, como entrada do ML, reduz o erro em ~20% em relação à estatística. Mais importante: a **margem de segurança passa a funcionar** (o real fica abaixo do pessimista ~20% das vezes, como deveria, contra 37% antes). E cada decisão fica **explicável** pela agenda (fatura, aluguel, salário que não caiu...).
- **Prever melhor ajuda pouco na inadimplência.** Do método estatístico para ML + calendário, a inadimplência 90+ cai só ~2% relativos. Em ~65% das parcelas que passam da sobra real, o sistema já sabia que não ia caber, e em ~55% a sobra real ficou abaixo até do piso. O gargalo é o cliente cuja renda caiu de vez: isso pede renegociação (prazo maior), não ajuste de valor.
- **Cobrar a mais com base numa previsão otimista é o maior risco** (caso do cliente #1114 na versão anterior). Por isso a previsão móvel, a regra assimétrica e a margem pessimista calibrada.
- **Sem a trava, aliviar piora a perda**: a dívida é empurrada para o fim e parte não volta.
- **Prorrogar ajuda quem tem renda que caiu, mas custa um pouco de perda.** Quanto mais fácil a prorrogação, maior o ganho em atraso e maior a perda; por isso ela fica com pouca flexibilidade. ~20% do público-alvo prorrogado ainda é muito; num mundo real menos estressado (aqui 28% dos contratos atrasam 30+ na parcela fixa), deve ser bem menos.
- **Superendividados não são ajudados** (~78% de inadimplência em qualquer cenário).

## Limites

- Comportamento do cliente simplificado (paga a parcela inteira ou nada; gasta uma fração fixa da sobra livre; não reage à mudança de valor além do orçamento; sempre aceita o ajuste).
- Gasto **discricionário** (lazer, compras) não é previsto: a capacidade é renda menos saídas obrigatórias (contas, dívidas, cartão, gasto essencial).
- No mundo real, separar contrapartes e reconhecer o que é cada transação exige tratar descrições e CNPJs; aqui cada contraparte já vem agrupada.
- Sem custo de cobrança, sem renegociação de fato, sem efeito de IOF e tarifas.
- Resultados variam com a seed. Rode com outras seeds antes de citar números.

## Próximos passos

1. Calibrar com dados reais (sandbox de Open Finance, depois histórico de uma carteira), incluindo a classificação das transações por descrição e CNPJ.
2. Parecer contábil sobre a prorrogação (Res. 4.966).
3. Modelo para a chance de pagar e para quem vai precisar de renegociação.
4. API (FastAPI).
