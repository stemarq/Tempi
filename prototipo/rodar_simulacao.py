"""Roda a comparação "parcela fixa vs. Tempi" numa carteira sintética.

Uso:
    python rodar_simulacao.py            # 5.000 clientes
    python rodar_simulacao.py --n 20000 --seed 7

Gera em resultados/:
    metricas.csv, metricas_publico_alvo.csv, metricas_por_perfil.csv,
    exemplo_cliente.csv, comparacao.png
"""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from tempi.dados import gerar_carteira
from tempi.calendario import Calendario
from tempi.modelo import ModeloSobra
from tempi.politicas import ParcelaFixa, PlanoNaContratacao, RevisaoMensal
from tempi.previsao import prever
from tempi.simulador import metricas, simular

PASTA = Path(__file__).parent / "resultados"
FIXA, DATA, PLANO, SEM_TRAVA, TEMPI = ("Parcela fixa", "Só data ideal", "Plano na contratação",
                                     "Revisão sem trava", "Tempi")
CORES = {FIXA: "#17133A", DATA: "#8E7BFF", PLANO: "#B9B5E0", SEM_TRAVA: "#2A2170", TEMPI: "#4B2EFF"}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def exemplo(c, prev, res_fixa, res_tempi):
    """Um cliente de aplicativo que chega a 30+ dias de atraso na parcela fixa e não na Tempi."""
    af = np.nanmax(res_fixa.dias_atraso, axis=1)
    at = np.nanmax(res_tempi.dias_atraso, axis=1)
    cand = np.where((c.perfil == "app") & ~c.superendividado & (af >= 30) & (at < 30) & (c.n_parcelas == 6)
                    & (res_tempi.n_parcelas == c.n_parcelas))[0]
    if len(cand) == 0:
        return None
    i = cand[0]
    k = int(c.n_parcelas[i])
    meses = c.mes_inicio_emprestimo + 1 + np.arange(k)
    sobra_real = (c.mensal(c.entradas) - c.mensal(c.saidas_fixas))[i, meses]
    return pd.DataFrame({
        "mes": [MESES[(c.mes_calendario_0[i] + m) % 12] for m in meses],
        "sobra_real_do_mes": sobra_real.round(0),
        "parcela_fixa": res_fixa.valores[i, :k].round(0),
        "atraso_fixa_dias": res_fixa.dias_atraso[i, :k],
        "parcela_tempi": res_tempi.valores[i, :k].round(0),
        "atraso_tempi_dias": res_tempi.dias_atraso[i, :k],
    })


def grafico(df, caminho, titulo):
    fig, eixos = plt.subplots(1, 4, figsize=(19, 5.2))
    colunas = [("parcelas_em_dia_%", "Parcelas pagas em dia (%)"),
               ("contratos_atraso_30_%", "Contratos com atraso de 30+ dias (%)"),
               ("contratos_inad_90_%", "Contratos inadimplentes 90+ dias (%)"),
               ("nao_recebido_%_do_principal", "Valor não recebido (% do principal)")]
    for ax, (col, sub) in zip(eixos, colunas):
        barras = ax.bar(range(len(df)), df[col], color=[CORES[x] for x in df["cenario"]])
        ax.set_xticks(range(len(df)), df["cenario"], rotation=20, ha="right", fontsize=9)
        ax.set_title(sub, fontsize=11)
        ax.bar_label(barras, fmt="%.2f" if "recebido" in col else "%.1f", fontsize=9)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle(titulo, fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--prorrogacao", type=int, default=3, help="prazo extra máximo em meses (0 desliga)")
    ap.add_argument("--meses-aperto", type=int, default=2, help="meses seguidos de aperto antes de prorrogar")
    ap.add_argument("--previsao", choices=["ml", "calendario", "estatistica"], default="calendario",
                    help="como prever a sobra do mês: ML + calendário, só calendário, ou estatística simples")
    args = ap.parse_args()
    PASTA.mkdir(exist_ok=True)

    print(f"Gerando {args.n} clientes sintéticos...")
    c = gerar_carteira(n=args.n, seed=args.seed)
    prev = prever(c)
    modelo = None
    if args.previsao in ("calendario", "ml"):
        print("Montando o calendário financeiro (rendas, contas, cartão, gastos)...")
        modelo = Calendario(c)
    if args.previsao == "ml":
        print("Treinando o modelo de sobra do mês (só com o histórico)...")
        modelo = ModeloSobra(c, calendario=modelo)

    cenarios = {
        FIXA: (c.dia_padrao, ParcelaFixa(c)),
        DATA: (prev.dia_ideal, ParcelaFixa(c)),
        PLANO: (prev.dia_ideal, PlanoNaContratacao(c, prev)),
        SEM_TRAVA: (prev.dia_ideal, RevisaoMensal(c, prev, alivio_condicional=False, modelo=modelo)),
        TEMPI: (prev.dia_ideal, RevisaoMensal(c, prev, modelo=modelo, prorrogacao_max=args.prorrogacao,
                                              meses_aperto=args.meses_aperto)),
    }
    res = {}
    for nome, (dia, politica) in cenarios.items():
        print(f"Simulando: {nome}")
        res[nome] = simular(c, nome, dia, politica)

    sinalizados = cenarios[TEMPI][1].sinalizado
    prorrogados = cenarios[TEMPI][1].prorrogado
    alvo = ~c.superendividado
    df =pd.DataFrame([metricas(r, c) for r in res.values()]).round(2)
    df_alvo = pd.DataFrame([metricas(r, c, alvo) for r in res.values()]).round(2)
    df.to_csv(PASTA / "metricas.csv", index=False)
    df_alvo.to_csv(PASTA / "metricas_publico_alvo.csv", index=False)

    linhas = []
    for perfil in sorted(set(c.perfil)) + ["superendividado"]:
        f = c.superendividado if perfil == "superendividado" else (c.perfil == perfil) & alvo
        for nome in (FIXA, TEMPI):
            am = np.nanmax(res[nome].dias_atraso[f], axis=1)
            linhas.append({"perfil": perfil, "cenario": nome, "clientes": int(f.sum()),
                           "atraso_30_%": round(100 * (am >= 30).mean(), 2),
                           "inad_90_%": round(100 * (am >= 90).mean(), 2)})
    por_perfil = pd.DataFrame(linhas)
    por_perfil.to_csv(PASTA / "metricas_por_perfil.csv", index=False)

    ex = exemplo(c, prev, res[FIXA], res[TEMPI])
    if ex is not None:
        ex.to_csv(PASTA / "exemplo_cliente.csv", index=False)
    grafico(df_alvo, PASTA / "comparacao.png",
            "Carteira sintética (sem superendividados): parcela fixa vs. Tempi")

    pd.set_option("display.width", 170)
    print("\n=== Carteira inteira ===")
    print(df.to_string(index=False))
    print("\n=== Público-alvo (sem superendividados) ===")
    print(df_alvo.to_string(index=False))
    print("\n=== Por perfil ===")
    print(por_perfil.to_string(index=False))
    print(f"\nContratos sinalizados pela Tempi para renegociação (aperto sem folga): "
          f"{100 * sinalizados[alvo].mean():.1f}% do público-alvo, "
          f"{100 * sinalizados[c.superendividado].mean():.1f}% dos superendividados")
    pa = prorrogados[alvo]
    print(f"Contratos com prazo prorrogado: {100 * (pa > 0).mean():.1f}% do público-alvo "
          f"(em média +{pa[pa > 0].mean() if (pa > 0).any() else 0:.1f} meses)")
    if ex is not None:
        print("\n=== Exemplo: cliente de aplicativo ===")
        print(ex.to_string(index=False))
    print(f"\nArquivos salvos em {PASTA}")


if __name__ == "__main__":
    main()
