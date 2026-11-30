"""Gerador de carteira sintética, no formato que o Open Finance entrega.

Cada cliente tem um extrato de `meses` meses de 30 dias:
- os 12 primeiros meses são o histórico que a Tempi "lê" via Open Finance;
- depois o cliente contrata um empréstimo e paga as parcelas;
- os últimos meses servem para observar atrasos e prorrogações.

O extrato é feito de **fluxos**: cada fluxo é uma contraparte (a empresa que
paga o salário, a imobiliária, a distribuidora de energia, o aplicativo...).
O Open Finance mostra, para cada transação, data, valor, tipo e contraparte,
mas não diz o que ela é: quem descobre o que é recorrente é o calendário
(`tempi/calendario.py`). As exceções são a fatura do cartão e as parcelas de
outros empréstimos, que vêm de APIs próprias e já chegam identificadas.

Além dos fluxos, há o **gasto essencial do dia a dia** (mercado, transporte,
farmácia), muitas compras pequenas que aparecem como um ritmo diário.

Os números são inventados, mas seguem padrões plausíveis do Brasil:
salário com 13º e risco de desemprego, repasses semanais de aplicativo,
comissão variável, renda sazonal, aluguel com reajuste anual, conta de luz
mais cara no verão, fatura do cartão maior em janeiro, IPVA/IPTU e
emergências. Rendas variáveis têm sequências de meses bons e ruins (AR(1)).
"""

from dataclasses import dataclass

import numpy as np

DIAS = 30
MESES_HISTORICO = 12
PERFIS = ("clt", "app", "comissionado", "sazonal")
PESOS_PERFIS = (0.40, 0.30, 0.15, 0.15)

# Multiplicador da renda de aplicativo por mês do calendário (jan..dez).
SAZONALIDADE_APP = np.array([0.82, 0.85, 0.95, 1.00, 1.00, 0.97, 1.05, 1.00, 0.97, 1.00, 1.06, 1.25])
# Multiplicador da comissão por mês do calendário (jan..dez).
SAZONALIDADE_COMISSAO = np.array([0.70, 0.75, 0.95, 1.00, 1.05, 0.95, 0.90, 1.00, 1.00, 1.05, 1.30, 1.45])

PRAZO_EXTRA_MAX = 6  # meses a mais que uma prorrogação pode durar (reserva no horizonte simulado)
DIAS_PADRAO = (5, 10, 15, 20, 25)  # vencimentos usuais no modelo atual
FECHAMENTO_CARTAO = 8  # a fatura fecha (e o valor fica conhecido) 8 dias antes do vencimento

# Fluxos (contrapartes). O índice é só a posição no array: o calendário não usa
# o significado dele, exceto para os fluxos com rótulo vindo do Open Finance.
FLUXOS = (
    "renda_principal", "renda_secundaria", "decimo_terceiro", "seguro_desemprego", "pix_recebido",
    "moradia", "energia", "agua", "internet_celular", "escola_assinaturas",
    "outro_emprestimo", "fatura_cartao", "diversos",
)
F = len(FLUXOS)
FL = {nome: k for k, nome in enumerate(FLUXOS)}
ROTULO_OPEN_FINANCE = {FL["outro_emprestimo"]: "empréstimo", FL["fatura_cartao"]: "cartão"}
# Fluxos pagos pela mesma contraparte (mesmo CNPJ) de outro: o 13º vem do empregador do salário.
MESMA_CONTRAPARTE = {FL["decimo_terceiro"]: FL["renda_principal"]}

_DESCRICAO_RENDA = {
    "clt": ("SALÁRIO {emp}", "ADIANTAMENTO {emp}"),
    "app": ("REPASSE APP DE ENTREGAS", "REPASSE APP DE CORRIDAS"),
    "comissionado": ("SALÁRIO FIXO {emp}", "COMISSÃO {emp}"),
    "sazonal": ("PIX RECEBIDO VENDAS", "PIX RECEBIDO VENDAS 2"),
}
_DESCRICAO_FIXA = {
    "decimo_terceiro": "13º SALÁRIO {emp}", "seguro_desemprego": "SEGURO-DESEMPREGO CAIXA",
    "pix_recebido": "PIX RECEBIDO (FAMÍLIA/BICOS)", "moradia": "ALUGUEL / FINANCIAMENTO",
    "energia": "CONTA DE LUZ", "agua": "CONTA DE ÁGUA", "internet_celular": "INTERNET E CELULAR",
    "escola_assinaturas": "ESCOLA / ASSINATURAS", "outro_emprestimo": "PARCELA EMPRÉSTIMO OUTRO BANCO",
    "fatura_cartao": "FATURA DO CARTÃO", "diversos": "DIVERSOS (IPVA, SAÚDE, CONSERTOS)",
}
ESSENCIAL = "GASTOS DO DIA A DIA (MERCADO, TRANSPORTE, FARMÁCIA)"


@dataclass
class Eventos:
    """Transações dos fluxos, uma linha por transação (valor > 0 entra, < 0 sai)."""
    cliente: np.ndarray  # int32
    fluxo: np.ndarray    # int8
    dia: np.ndarray      # int32, dia absoluto (0 .. meses*DIAS-1)
    valor: np.ndarray    # float64


@dataclass
class Carteira:
    n: int
    meses: int
    perfil: np.ndarray           # (n,) nome do perfil
    mes_calendario_0: np.ndarray  # (n,) mês do calendário (0=jan) do mês 0 da simulação
    renda_base: np.ndarray       # (n,) renda mensal típica
    entradas: np.ndarray         # (n, meses*DIAS) dinheiro que entra em cada dia (soma dos fluxos)
    saidas_fixas: np.ndarray     # (n, meses*DIAS) saídas obrigatórias: contas, dívidas, gasto essencial
    propensao: np.ndarray        # (n,) fração da sobra livre que a pessoa gasta
    superendividado: np.ndarray  # (n,) bool: contas fixas consomem quase toda a renda
    saldo_inicial: np.ndarray    # (n,)
    # Extrato detalhado (o que o Open Finance mostra)
    eventos: Eventos
    gasto_essencial: np.ndarray  # (n, meses*DIAS) float32, gasto do dia a dia
    descricao: np.ndarray        # (n, F) descrição de cada fluxo no extrato ("" se não existe)
    dia_venc_cartao: np.ndarray  # (n,) vencimento da fatura (1..28)
    # Empréstimo
    taxa: float                  # juros ao mês
    n_parcelas: np.ndarray       # (n,)
    parcela_base: np.ndarray     # (n,) parcela fixa (tabela Price)
    principal: np.ndarray        # (n,)
    dia_padrao: np.ndarray       # (n,) vencimento no modelo atual (1..30)

    @property
    def mes_inicio_emprestimo(self) -> int:
        """Mês da contratação. A parcela j (0, 1, ...) vence no mês inicio + 1 + j."""
        return MESES_HISTORICO

    def mensal(self, diario: np.ndarray) -> np.ndarray:
        return diario.reshape(self.n, self.meses, DIAS).sum(axis=2)


def _ar1(rng, meses: int, rho: float, sigma: float) -> np.ndarray:
    """Multiplicadores lognormais com persistência (média ~1)."""
    z = np.empty(meses)
    z[0] = rng.normal()
    for m in range(1, meses):
        z[m] = rho * z[m - 1] + np.sqrt(1 - rho**2) * rng.normal()
    return np.exp(sigma * z - sigma**2 / 2)


def gerar_carteira(n: int = 5000, seed: int = 42, taxa: float = 0.035) -> Carteira:
    rng = np.random.default_rng(seed)
    n_parcelas = rng.choice([6, 10, 12], size=n, p=[0.3, 0.3, 0.4])
    meses = MESES_HISTORICO + 12 + PRAZO_EXTRA_MAX + 4  # histórico + parcelas + prorrogação + observação
    T = meses * DIAS

    perfil = rng.choice(PERFIS, size=n, p=PESOS_PERFIS)
    mes_cal_0 = rng.integers(0, 12, size=n)
    renda_base = rng.lognormal(np.log(3200), 0.45, size=n)
    superendividado = rng.random(n) < 0.10
    # Saídas obrigatórias (moradia, contas, dívidas, cartão, gasto essencial) como fração da renda típica.
    frac_fixos = np.where(superendividado, rng.uniform(0.88, 1.05, n), rng.uniform(0.45, 0.75, n))
    propensao = rng.uniform(0.93, 1.0, n)
    dia_venc_cartao = rng.integers(1, 29, size=n)

    ev_c, ev_f, ev_t, ev_v = [], [], [], []
    gasto_essencial = np.zeros((n, T), dtype=np.float32)
    descricao = np.full((n, F), "", dtype=object)
    dia_semana = np.arange(T) % 7

    def ev(i, fluxo, t, valor):
        if 0 <= t < T and valor != 0:
            ev_c.append(i); ev_f.append(fluxo); ev_t.append(t); ev_v.append(valor)

    for i in range(n):
        base, p = renda_base[i], perfil[i]
        empresa = f"EMPRESA {rng.integers(100, 999)}"
        fixos = frac_fixos[i] * base

        # --- composição das saídas obrigatórias (participações somam 1) ---
        tem_escola = rng.random() < 0.5
        tem_divida = superendividado[i] or rng.random() < 0.45
        partes = np.array([
            rng.uniform(0.30, 0.45),                                     # moradia
            0.06, 0.03, 0.04,                                            # energia, água, internet
            rng.uniform(0.05, 0.12) if tem_escola else 0.015,            # escola / assinaturas
            (rng.uniform(0.15, 0.30) if superendividado[i] else rng.uniform(0.08, 0.20)) if tem_divida else 0,
            rng.uniform(0.08, 0.20),                                     # fatura do cartão (média)
            rng.uniform(0.12, 0.22),                                     # gasto essencial
        ])
        partes /= partes.sum()
        moradia, energia, agua, internet, escola, divida, cartao, essencial = partes * fixos

        dia_moradia = rng.integers(5, 11)
        dia_energia, dia_agua, dia_internet = rng.integers(8, 26), rng.integers(8, 26), rng.integers(1, 29)
        dia_escola, dia_divida = rng.integers(5, 11), rng.integers(1, 29)
        atrasa_contas = rng.uniform(0, 0.25)   # chance de pagar uma conta 1-3 dias depois
        mes_reajuste = rng.integers(0, 12)
        choque_cartao = _ar1(rng, meses, 0.5, 0.30)
        pico_verao = 0 if rng.random() < 0.8 else 6  # maioria no hemisfério do verão em jan

        dia_salario = rng.integers(1, 9)
        tem_adiantamento = p == "clt" and rng.random() < 0.35
        dois_apps = p == "app" and rng.random() < 0.3
        dia_comissao = rng.integers(15, 26)
        pico_sazonal = rng.integers(0, 12)
        desempregado_ate = -1
        choque = {"app": _ar1(rng, meses, 0.6, 0.25), "comissionado": _ar1(rng, meses, 0.5, 0.40),
                  "sazonal": _ar1(rng, meses, 0.5, 0.15)}.get(p)

        d_renda = _DESCRICAO_RENDA[p]
        descricao[i, FL["renda_principal"]] = d_renda[0].format(emp=empresa)
        if tem_adiantamento or dois_apps or p == "comissionado":
            descricao[i, FL["renda_secundaria"]] = d_renda[1].format(emp=empresa)
        for nome in ("pix_recebido", "moradia", "energia", "agua", "internet_celular",
                     "escola_assinaturas", "fatura_cartao", "diversos"):
            descricao[i, FL[nome]] = _DESCRICAO_FIXA[nome]
        if p == "clt":
            descricao[i, FL["decimo_terceiro"]] = _DESCRICAO_FIXA["decimo_terceiro"].format(emp=empresa)
        if tem_divida:
            descricao[i, FL["outro_emprestimo"]] = _DESCRICAO_FIXA["outro_emprestimo"]

        dias_renda = []  # dias com entrada de renda (para o gasto subir logo depois)
        for m in range(meses):
            cal = (mes_cal_0[i] + m) % 12
            o = m * DIAS

            # ---------------- rendas ----------------
            if p == "clt":
                if m <= desempregado_ate:
                    ev(i, FL["seguro_desemprego"], o + 9 + rng.integers(0, 3), 0.6 * base)
                    descricao[i, FL["seguro_desemprego"]] = _DESCRICAO_FIXA["seguro_desemprego"]
                else:
                    if rng.random() < 0.012:
                        desempregado_ate = m + rng.integers(2, 6)
                    salario = base * rng.normal(1.0, 0.04)
                    dia = o + dia_salario - 1 + rng.integers(0, 3)  # "5º dia útil" varia
                    if tem_adiantamento:
                        ev(i, FL["renda_principal"], dia, 0.6 * salario)
                        ev(i, FL["renda_secundaria"], o + 19, 0.4 * salario)
                    else:
                        ev(i, FL["renda_principal"], dia, salario)
                    dias_renda.append(dia)
                    if cal == 10:
                        ev(i, FL["decimo_terceiro"], o + 29, 0.5 * base)
                    if cal == 11:
                        ev(i, FL["decimo_terceiro"], o + 19, 0.5 * base)
            elif p == "app":
                total = base * SAZONALIDADE_APP[cal] * choque[m]
                semanas = rng.dirichlet(np.ones(4) * 6) * total
                for k, dia in enumerate((6, 13, 20, 27)):
                    dia = o + dia + rng.integers(0, 2)
                    if dois_apps:
                        ev(i, FL["renda_principal"], dia, 0.65 * semanas[k])
                        ev(i, FL["renda_secundaria"], dia, 0.35 * semanas[k])
                    else:
                        ev(i, FL["renda_principal"], dia, semanas[k])
                    dias_renda.append(dia)
            elif p == "comissionado":
                dia = o + dia_salario - 1 + rng.integers(0, 3)
                ev(i, FL["renda_principal"], dia, 0.55 * base)
                ev(i, FL["renda_secundaria"], o + dia_comissao - 1,
                   0.45 * base * SAZONALIDADE_COMISSAO[cal] * choque[m])
                dias_renda.append(dia)
            else:  # sazonal
                fase = 2 * np.pi * (cal - pico_sazonal) / 12
                dia = o + 9 + rng.integers(-3, 4)
                ev(i, FL["renda_principal"], dia, base * (1 + 0.45 * np.cos(fase)) * choque[m])
                dias_renda.append(dia)
            if rng.random() < 0.12:  # ajuda da família, bico
                ev(i, FL["pix_recebido"], o + rng.integers(0, DIAS), rng.uniform(0.05, 0.2) * base)

            # ---------------- contas e dívidas ----------------
            def paga(fluxo, dia, valor):
                atraso = rng.integers(1, 4) if rng.random() < atrasa_contas else 0
                ev(i, fluxo, o + min(dia - 1 + atraso, DIAS - 1), -valor)

            anos = (m + (mes_cal_0[i] - mes_reajuste) % 12) // 12  # reajustes de aluguel já aplicados
            paga(FL["moradia"], dia_moradia, moradia * 1.05 ** anos)
            verao = np.cos(2 * np.pi * (cal - pico_verao) / 12)
            paga(FL["energia"], dia_energia, energia * (1 + 0.2 * verao) * rng.normal(1, 0.08))
            paga(FL["agua"], dia_agua, agua * rng.normal(1, 0.06))
            paga(FL["internet_celular"], dia_internet, internet)
            paga(FL["escola_assinaturas"], dia_escola, escola)
            if tem_divida:
                ev(i, FL["outro_emprestimo"], o + dia_divida - 1, -divida)  # débito automático
            janeiro = 1.25 if cal == 0 else 1.0  # compras de fim de ano
            ev(i, FL["fatura_cartao"], o + dia_venc_cartao[i] - 1, -cartao * choque_cartao[m] * janeiro)
            if cal == 0 and rng.random() < 0.45:  # IPVA, IPTU, material escolar
                ev(i, FL["diversos"], o + 14, -rng.uniform(0.2, 0.5) * base)
            if rng.random() < 0.06:  # emergências (saúde, conserto, família)
                ev(i, FL["diversos"], o + rng.integers(0, DIAS), -rng.uniform(0.2, 0.6) * base)

        # ---------------- gasto essencial do dia a dia ----------------
        diario = essencial / DIAS * rng.lognormal(-0.35**2 / 2, 0.35, T)
        diario *= np.where(dia_semana >= 5, 1.3, 0.88)  # fim de semana
        for t in dias_renda:  # mercado do mês logo depois que o dinheiro entra
            diario[t:t + 3] *= 1.6
        gasto_essencial[i] = diario * (essencial * meses / max(diario.sum(), 1e-9))

    eventos = Eventos(cliente=np.asarray(ev_c, dtype=np.int32), fluxo=np.asarray(ev_f, dtype=np.int8),
                      dia=np.asarray(ev_t, dtype=np.int32), valor=np.asarray(ev_v, dtype=float))
    entradas = np.zeros((n, T))
    saidas = gasto_essencial.astype(float)
    pos = eventos.valor > 0
    np.add.at(entradas, (eventos.cliente[pos], eventos.dia[pos]), eventos.valor[pos])
    np.add.at(saidas, (eventos.cliente[~pos], eventos.dia[~pos]), -eventos.valor[~pos])

    # Empréstimo (tabela Price). Para quem não é superendividado, a parcela
    # fica entre 35% e 95% da sobra típica do mês: cabe na média, mas
    # aperta nos meses ruins. Para os superendividados, 8% a 20% da renda.
    sobra_tipica = renda_base * (1 - frac_fixos)
    parcela_base = np.where(superendividado,
                            rng.uniform(0.08, 0.20, n) * renda_base,
                            rng.uniform(0.35, 0.95, n) * sobra_tipica)
    principal = parcela_base * (1 - (1 + taxa) ** -n_parcelas.astype(float)) / taxa

    return Carteira(
        n=n, meses=meses, perfil=perfil, mes_calendario_0=mes_cal_0, renda_base=renda_base,
        entradas=entradas, saidas_fixas=saidas, propensao=propensao,
        superendividado=superendividado, saldo_inicial=rng.uniform(0, 0.3, n) * renda_base,
        eventos=eventos, gasto_essencial=gasto_essencial, descricao=descricao,
        dia_venc_cartao=dia_venc_cartao,
        taxa=taxa, n_parcelas=n_parcelas, parcela_base=parcela_base, principal=principal,
        dia_padrao=rng.choice(DIAS_PADRAO, size=n),
    )
