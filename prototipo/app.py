"""Demo da Tempi: parcela fixa vs. Tempi numa carteira sintética.

Rodar:  streamlit run app.py
"""

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from tempi.calendario import Calendario
from tempi.dados import DIAS, gerar_carteira
from tempi.modelo import ModeloSobra
from tempi.otimizador import Regras
from tempi.politicas import ParcelaFixa, PlanoNaContratacao, RevisaoMensal
from tempi.previsao import prever
from tempi.simulador import metricas, simular

ULTRA, LIMA, NOITE, TINTA, ULTRA_CLARO, ULTRA_ESCURO, CORAL = (
    "#4B2EFF", "#C6F24E", "#140F3D", "#17133A", "#8E7BFF", "#2A2170", "#FF6B4A")
FIXA, DATA, PLANO, SEM_TRAVA, TEMPI = ("Parcela fixa", "Só data ideal", "Plano na contratação",
                                     "Revisão sem trava", "Tempi")
CORES = {FIXA: TINTA, DATA: ULTRA_CLARO, PLANO: "#B9B5E0", SEM_TRAVA: ULTRA_ESCURO, TEMPI: ULTRA}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
PERFIS = {"clt": "CLT", "app": "Aplicativo", "comissionado": "Comissionado", "sazonal": "Sazonal"}
METRICAS = [
    ("parcelas_em_dia_%", "Parcelas pagas em dia", "%", True),
    ("contratos_atraso_30_%", "Atraso de 30+ dias", "% dos contratos", False),
    ("contratos_inad_90_%", "Inadimplência 90+ dias", "% dos contratos", False),
    ("nao_recebido_%_do_principal", "Valor não recebido", "% do emprestado", False),
]

st.set_page_config(page_title="Tempi · Demo", page_icon="📅", layout="wide")
st.markdown(f"""
<style>
  .tempi-logo {{ font-family: 'Sora', sans-serif; font-weight: 700; font-size: 44px; color: {TINTA};
                 letter-spacing: -1.5px; line-height: 1; }}
  .tempi-logo span {{ color: {ULTRA}; }}
  .tempi-tag {{ color: #5B5875; font-size: 17px; margin-top: 4px; }}
  .aviso {{ background: #F1EFFC; border-left: 4px solid {ULTRA}; padding: 10px 14px; border-radius: 6px;
            color: {TINTA}; font-size: 14px; }}
</style>
<link href="https://fonts.googleapis.com/css2?family=Sora:wght@600;700&display=swap" rel="stylesheet">
""", unsafe_allow_html=True)


# ---------- dados e simulação (com cache) ----------

@st.cache_resource(show_spinner="Gerando clientes e prevendo a partir do histórico...")
def carteira(n: int, seed: int):
    c = gerar_carteira(n=n, seed=seed)
    return c, prever(c)


@st.cache_resource(show_spinner="Treinando o modelo de sobra do mês com o histórico dos clientes...")
def modelo_ml(n: int, seed: int):
    return ModeloSobra(carteira(n, seed)[0], calendario=calendario(n, seed))


@st.cache_resource(show_spinner="Montando o calendário financeiro de cada cliente...")
def calendario(n: int, seed: int):
    return Calendario(carteira(n, seed)[0])


PREVISOES = {
    "ml": "ML + calendário financeiro (recomendado)",
    "cal": "Calendário financeiro (sem ML)",
    "estat": "Estatística simples (só totais do mês)",
}


@st.cache_resource(show_spinner="Simulando os cenários dia a dia...")
def rodar(n, seed, piso, teto, margem, folga_minima, aviso, previsao, prorrogacao_max, meses_aperto):
    c, prev = carteira(n, seed)
    modelo = {"ml": lambda: modelo_ml(n, seed), "cal": lambda: calendario(n, seed),
              "estat": lambda: None}[previsao]()
    regras = Regras(piso=piso, teto=teto, margem=margem)
    politicas = {
        FIXA: (c.dia_padrao, ParcelaFixa(c)),
        DATA: (prev.dia_ideal, ParcelaFixa(c)),
        PLANO: (prev.dia_ideal, PlanoNaContratacao(c, prev, regras)),
        SEM_TRAVA: (prev.dia_ideal, RevisaoMensal(c, prev, regras, aviso=aviso, margem=margem,
                                                  alivio_condicional=False, modelo=modelo)),
        TEMPI: (prev.dia_ideal, RevisaoMensal(c, prev, regras, aviso=aviso, margem=margem,
                                              folga_minima=folga_minima, modelo=modelo,
                                              prorrogacao_max=prorrogacao_max, meses_aperto=meses_aperto)),
    }
    res = {nome: simular(c, nome, dia, pol) for nome, (dia, pol) in politicas.items()}
    tempi = politicas[TEMPI][1]
    return (res, tempi.sinalizado.copy(), {k: v[0] for k, v in politicas.items()},
            tempi.capacidade_na_decisao.copy(), tempi.prorrogado.copy())


# ---------- barra lateral ----------

with st.sidebar:
    st.markdown("### Carteira")
    n = st.select_slider("Clientes", options=[1000, 2000, 3000, 5000], value=2000)
    seed = st.number_input("Semente (outra carteira)", 1, 999, 42)
    incluir_super = st.toggle("Incluir superendividados", value=False,
                              help="Clientes cujas contas fixas consomem quase toda a renda. "
                                   "Não são o público da Tempi.")
    st.markdown("### Regras da Tempi")
    piso, teto = st.slider("Faixa da parcela (% da original)", 30, 200, (60, 150), step=5)
    margem = st.slider("Margem de segurança (% da capacidade do mês)", 50, 100, 85, step=5) / 100
    folga = st.slider("Trava de alívio: folga mínima nos meses seguintes", 1.0, 1.5, 1.15, step=0.05,
                      help="Só alivia se a sobra prevista dos meses restantes for pelo menos "
                           "esse múltiplo da parcela neutra. Maior = alivia menos e sinaliza mais.")
    st.markdown("### Prorrogação (pouca flexibilidade)")
    prorrog = st.slider("Prazo extra máximo (meses, uma vez por contrato)", 0, 6, 3,
                        help="Para quem não consegue pagar nem o piso e não tem folga nos meses "
                             "seguintes. 0 desliga a prorrogação.")
    meses_aperto = st.slider("Meses seguidos de aperto antes de prorrogar", 1, 3, 2,
                             help="Quanto maior, menos contratos são prorrogados.")
    st.markdown("### Previsão")
    previsao = st.radio("Como prever a sobra do mês", list(PREVISOES), format_func=PREVISOES.get,
                        help="Calendário: descobre no extrato rendas, contas, fatura do cartão, outras "
                             "dívidas e o ritmo de gastos de cada cliente. ML: modelo treinado só com o "
                             "histórico, que usa o calendário como entrada.")
    aviso = st.slider("Aviso ao cliente (dias antes do vencimento)", 2, 10, 3,
                      help="O Pix Automático pede de 2 a 10 dias de antecedência.")
    st.caption("Clientes sintéticos: o resultado mostra a lógica, não o ganho real.")

res, sinalizado, dias, cap_decisao, prorrogado = rodar(n, int(seed), piso / 100, teto / 100, margem, folga,
                                                       aviso, previsao, prorrog, meses_aperto)
c, prev = carteira(n, int(seed))
filtro = np.ones(c.n, dtype=bool) if incluir_super else ~c.superendividado

# ---------- cabeçalho ----------

st.markdown('<div class="tempi-logo">temp<span>i</span></div>'
            '<div class="tempi-tag">A parcela certa, na hora certa. · Demo com carteira sintética</div>',
            unsafe_allow_html=True)
st.write("")

aba_carteira, aba_cliente, aba_como = st.tabs(["📊 Carteira", "👤 Cliente", "⚙️ Como funciona"])

# ---------- aba carteira ----------

with aba_carteira:
    df = pd.DataFrame([metricas(r, c, filtro) for r in res.values()])
    fixa, tempi = df.set_index("cenario").loc[FIXA], df.set_index("cenario").loc[TEMPI]

    st.markdown(f"#### Parcela fixa vs. Tempi · {int(filtro.sum()):,} contratos".replace(",", "."))
    cols = st.columns(4)
    for col, (chave, titulo, unidade, maior_melhor) in zip(cols, METRICAS):
        dif = tempi[chave] - fixa[chave]
        rel = 100 * dif / fixa[chave] if fixa[chave] else 0
        col.metric(titulo, f"{tempi[chave]:.2f}%".replace(".", ","),
                   f"{dif:+.2f} pp ({rel:+.0f}%)".replace(".", ","),
                   delta_color="normal" if maior_melhor else "inverse",
                   help=f"Tempi, em {unidade}. A variação é contra a parcela fixa ({fixa[chave]:.2f}%).")
    sin = 100 * sinalizado[filtro].mean()
    sin_txt = f"{sin:.1f}".replace(".", ",")
    pr = prorrogado[filtro]
    pr_txt = f"{100 * (pr > 0).mean():.1f}".replace(".", ",")
    extra_txt = f"{pr[pr > 0].mean():.1f}".replace(".", ",") if (pr > 0).any() else "0"
    st.markdown(f'<div class="aviso"><b>{pr_txt}%</b> dos contratos foram prorrogados (em média '
                f'+{extra_txt} meses) e <b>{sin_txt}%</b> foram sinalizados para renegociação: '
                f'aperto sem folga para recuperar.</div>', unsafe_allow_html=True)
    st.write("")

    st.markdown("#### Todos os cenários")
    longo = df.melt(id_vars="cenario", value_vars=[m[0] for m in METRICAS])
    longo["métrica"] = longo["variable"].map({m[0]: m[1] for m in METRICAS})
    grafico = alt.Chart(longo).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        x=alt.X("cenario:N", sort=list(CORES), title=None, axis=alt.Axis(labelAngle=-30)),
        y=alt.Y("value:Q", title=None),
        color=alt.Color("cenario:N", scale=alt.Scale(domain=list(CORES), range=list(CORES.values())),
                        legend=None),
        tooltip=["cenario", "métrica", alt.Tooltip("value:Q", format=".2f")],
    ).properties(width=230, height=230).facet(
        facet=alt.Facet("métrica:N", sort=[m[1] for m in METRICAS], title=None), columns=4,
    ).resolve_scale(y="independent")
    st.altair_chart(grafico)

    with st.expander("Tabela completa"):
        st.dataframe(df.set_index("cenario").round(2), width="stretch")

    st.markdown("#### Inadimplência 90+ por perfil")
    linhas = []
    for p, nome_p in list(PERFIS.items()) + [("super", "Superendividado")]:
        f = c.superendividado if p == "super" else (c.perfil == p) & ~c.superendividado
        if not f.any():
            continue
        for cen in (FIXA, TEMPI):
            am = np.nanmax(res[cen].dias_atraso[f], axis=1)
            linhas.append({"perfil": nome_p, "cenário": cen, "inad_90": 100 * (am >= 90).mean()})
    perfis = pd.DataFrame(linhas)
    st.altair_chart(alt.Chart(perfis).mark_bar(cornerRadiusEnd=3).encode(
        y=alt.Y("perfil:N", title=None), x=alt.X("inad_90:Q", title="% dos contratos com 90+ dias"),
        yOffset="cenário:N",
        color=alt.Color("cenário:N", scale=alt.Scale(domain=[FIXA, TEMPI], range=[TINTA, ULTRA]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=["perfil", "cenário", alt.Tooltip("inad_90:Q", format=".1f")],
    ).properties(height=260), width="stretch")

# ---------- aba cliente ----------

with aba_cliente:
    af = np.nanmax(res[FIXA].dias_atraso, axis=1)
    at = np.nanmax(res[TEMPI].dias_atraso, axis=1)
    c1, c2 = st.columns([1, 1])
    perfil_sel = c1.selectbox("Perfil", list(PERFIS), format_func=PERFIS.get, index=1)
    situacao = c2.selectbox("Mostrar clientes que…", [
        "atrasam 30+ na fixa e não na Tempi", "atrasam nas duas", "pagam em dia nas duas",
        "tiveram o prazo prorrogado", "todos"])
    cond = {
        "atrasam 30+ na fixa e não na Tempi": (af >= 30) & (at < 30),
        "atrasam nas duas": (af >= 30) & (at >= 30),
        "pagam em dia nas duas": (af == 0) & (at == 0),
        "tiveram o prazo prorrogado": prorrogado > 0,
        "todos": np.ones(c.n, dtype=bool),
    }[situacao]
    ids = np.where((c.perfil == perfil_sel) & filtro & cond)[0]
    if len(ids) == 0:
        st.info("Nenhum cliente com esse filtro nesta carteira.")
    else:
        i = st.select_slider(f"Cliente ({len(ids)} encontrados)", options=list(ids[:300]),
                             format_func=lambda x: f"#{x}")
        k = int(res[TEMPI].n_parcelas[i])  # pode ser maior que o original, se prorrogado
        meses = c.mes_inicio_emprestimo + 1 + np.arange(k)

        def ate_k(arr, inteiro=False):  # completa com vazio as parcelas que não existem
            v = np.full(k, np.nan)
            n_ok = min(k, arr.shape[1])
            v[:n_ok] = arr[i, :n_ok]
            if arr is res[FIXA].valores:
                v[int(c.n_parcelas[i]):] = np.nan
            return pd.array(np.where(np.isnan(v), None, v), dtype="Int64") if inteiro else v

        sobra = (c.mensal(c.entradas) - c.mensal(c.saidas_fixas))[i, meses]
        tab = pd.DataFrame({
            "mês": [f"{j + 1}. {MESES[(c.mes_calendario_0[i] + m) % 12]}" for j, m in enumerate(meses)],
            "Sobra real do mês": sobra,
            "Prevista na contratação": prev.sobra_provavel[i, meses],
            "Estimada na decisão": ate_k(cap_decisao),
            "Parcela fixa": ate_k(res[FIXA].valores),
            "Atraso fixa (dias)": ate_k(res[FIXA].dias_atraso, inteiro=True),
            "Parcela Tempi": ate_k(res[TEMPI].valores),
            "Atraso Tempi (dias)": ate_k(res[TEMPI].dias_atraso, inteiro=True),
        })

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Renda típica", f"R$ {c.renda_base[i]:,.0f}".replace(",", "."))
        m2.metric("Parcela original", f"R$ {c.parcela_base[i]:,.0f}".replace(",", "."))
        m3.metric("Vencimento fixo → Tempi", f"dia {dias[FIXA][i]} → dia {dias[TEMPI][i]}")
        m4.metric("Pior atraso: fixa → Tempi", f"{int(af[i])} → {int(at[i])} dias")

        barras = tab.melt(id_vars="mês", value_vars=["Parcela fixa", "Parcela Tempi"],
                          var_name="cobrança", value_name="valor")
        ordem = list(tab["mês"])
        base = alt.Chart(barras).encode(x=alt.X("mês:N", sort=ordem, title=None))
        graf_barras = base.mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
            y=alt.Y("valor:Q", title="R$"), xOffset="cobrança:N",
            color=alt.Color("cobrança:N", scale=alt.Scale(domain=["Parcela fixa", "Parcela Tempi"],
                                                          range=[TINTA, ULTRA]),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["mês", "cobrança", alt.Tooltip("valor:Q", format=",.0f")])
        linha = alt.Chart(tab).mark_line(point=True, color=CORAL, strokeDash=[5, 3]).encode(
            x=alt.X("mês:N", sort=ordem), y="Sobra real do mês:Q",
            tooltip=["mês", alt.Tooltip("Sobra real do mês:Q", format=",.0f")])
        st.altair_chart((graf_barras + linha).properties(height=320), width="stretch")
        st.caption("Barras: valor cobrado em cada mês. Linha tracejada: quanto realmente sobrou no mês "
                   "depois das contas fixas. Na tabela, \"Estimada na decisão\" é a capacidade que a Tempi "
                   "calculou no dia do aviso, com o que já tinha entrado no mês e a previsão do resto: "
                   "é o número que ela usou para decidir.")

        def destaca(v):
            return f"color: {CORAL}; font-weight: 600" if pd.notna(v) and v > 0 else ""

        st.dataframe(
            tab.style.format({col: "R$ {:,.0f}" for col in
                              ["Sobra real do mês", "Prevista na contratação", "Estimada na decisão",
                               "Parcela fixa", "Parcela Tempi"]}, na_rep="–")
               .map(destaca, subset=["Atraso fixa (dias)", "Atraso Tempi (dias)"]),
            width="stretch", hide_index=True)
        st.markdown("#### Como a Tempi viu o mês")
        j_sel = st.selectbox("Parcela", list(range(k)), format_func=lambda j: tab["mês"][j],
                             help="A agenda que o calendário montou no dia do aviso desta parcela.")
        m_sel = c.mes_inicio_emprestimo + 1 + j_sel
        d_sel = int(max(1, dias[TEMPI][i] - aviso) - 1)
        agenda = calendario(n, int(seed)).agenda(i, m_sel, d_sel)
        a1, a2, a3, a4 = st.columns(4)
        reais = lambda v: f"R$ {v:,.0f}".replace(",", ".") if pd.notna(v) else "–"
        a1.metric(f"Dia do aviso", f"dia {d_sel + 1}")
        a2.metric("Capacidade estimada", reais(tab["Estimada na decisão"][j_sel]),
                  help="Sobra do mês estimada pelo método escolhido na barra lateral, já descontado o "
                       "cheque especial do início do mês.")
        a3.metric("Sobra real do mês", reais(tab["Sobra real do mês"][j_sel]))
        a4.metric("Parcela cobrada", reais(tab["Parcela Tempi"][j_sel]))
        st.dataframe(
            agenda.style.format({"já no mês": "R$ {:,.0f}", "ainda previsto": "R$ {:,.0f}",
                                 "certeza": "{:.0%}"}),
            width="stretch", hide_index=True)
        st.caption("O que o calendário sabia no dia do aviso: o que já tinha entrado e saído no mês e o que "
                   "ainda esperava de cada fluxo, pelo padrão dos meses anteriores. A fatura do cartão fica "
                   "conhecida quando fecha (8 dias antes do vencimento). Valores negativos são saídas.")
        st.write("")

        if prorrogado[i]:
            st.markdown(f'<div class="aviso">Prazo <b>prorrogado em {prorrogado[i]} meses</b> '
                        f'({int(c.n_parcelas[i])} → {k} parcelas): o cliente ficou meses seguidos sem '
                        f'conseguir pagar nem o piso. O total continua o mesmo em valor presente.</div>',
                        unsafe_allow_html=True)
            st.write("")
        if sinalizado[i]:
            st.markdown('<div class="aviso">Este contrato foi <b>sinalizado para renegociação</b>: '
                        'num dos meses, o aperto não tinha folga para ser recuperado depois.</div>',
                        unsafe_allow_html=True)

TEXTO_PREVISAO = {
    "ml": "A previsão vem de um **modelo de aprendizado de máquina** (gradient boosting) que usa o **calendário "
          "financeiro** de cada cliente como entrada e foi treinado só com o histórico de todos os clientes. Dá uma "
          "estimativa central e uma pessimista (percentil 20), usada como margem de segurança.",
    "cal": "A previsão vem do **calendário financeiro**: no extrato do Open Finance, a Tempi descobre as rendas "
           "recorrentes (salário, repasses semanais, comissão), as contas com vencimento, a fatura do cartão, outras "
           "dívidas e o ritmo de gastos do dia a dia, e soma o que ainda falta acontecer no mês.",
    "estat": "A previsão usa a **regra estatística**: mediana do histórico, sazonalidade e correção pelos últimos meses, "
             "olhando só os totais de entradas e saídas.",
}

# ---------- aba como funciona ----------

with aba_como:
    st.markdown(f"""
#### O que a Tempi decide
Para cada parcela, **quando** cobrar (o dia do mês) e **quanto** cobrar, sem mudar o total da dívida.

#### Como decide
1. **Dia de vencimento:** refaz os 12 meses de histórico do cliente como se ele já pagasse a parcela em
   cada dia possível e escolhe o dia que teria gerado menos atraso.
2. **Valor:** **{aviso} dias antes** de cada vencimento, olha o que já entrou e saiu no mês (Open Finance),
   prevê o resto e ajusta a parcela neutra para mais ou para menos.
   {TEXTO_PREVISAO[previsao]}
3. **Regras:** parcela entre **{piso}% e {teto}%** da original; nunca mais que **{margem:.0%}** da
   capacidade estimada do mês; total preservado em valor presente, à taxa do contrato.
4. **Trava de alívio:** só alivia se os meses seguintes tiverem folga (≥ {folga:.2f}× a parcela neutra)
   para recuperar. Se não tiverem, mantém a parcela e sinaliza o contrato para renegociação.

5. **Prorrogação, com pouca flexibilidade:** se o cliente passa **{meses_aperto} {"mês" if meses_aperto == 1 else "meses"}
   seguidos** sem conseguir pagar nem o piso e sem folga à frente, o prazo pode crescer em até **{prorrog} meses**,
   **uma única vez** por contrato, sem deixar a parcela cair abaixo do piso. Juros à taxa do contrato (total igual
   em valor presente). Quem continua sem folga depois disso vai para renegociação.
   É limitada de propósito: pela Res. CMN 4.966, alongar prazo por piora do cliente pode ser visto como
   reestruturação, que exige mais provisão. Por isso, regra objetiva, prevista no contrato desde a origem.

#### Os cenários
- **Parcela fixa:** como é hoje. Mesmo valor, vencimento em um dia padrão (5, 10, 15, 20 ou 25).
- **Só data ideal:** mesmo valor, no dia escolhido pela Tempi.
- **Plano na contratação:** valores variáveis definidos uma vez, na contratação.
- **Revisão sem trava:** revisão mensal sem a trava de alívio.
- **Tempi:** revisão mensal com a trava.

#### Limites
Os clientes são **sintéticos**. A simulação mostra como as regras se comportam, não o tamanho real do ganho,
que só um piloto com grupo de controle pode medir. O cliente sempre aceita o ajuste e paga a parcela
inteira ou nada.
""")
