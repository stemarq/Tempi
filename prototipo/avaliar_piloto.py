"""Avalia o piloto de dados: a previsão da sobra do mês nos extratos dos voluntários.

Uso:
    python avaliar_piloto.py              # só o grupo de desenvolvimento
    python avaliar_piloto.py --final      # inclui o grupo reservado (rodar UMA vez, no fim do piloto)
    python avaliar_piloto.py --sandbox    # testa o script com os arquivos do sandbox

Lê dados_reais/participante_<CÓDIGO>*.json (vários arquivos do mesmo código são juntados)
e dados_reais/perfis.csv. Na tela aparecem só números agregados. O detalhe por pessoa e por
previsão vai para dados_reais/avaliacao/, que fica fora do git.

Para cada pessoa, cada mês completo com 3+ meses antes e cada dia de decisão (1, 6, ..., 26):
- erro da previsão central do calendário e de uma previsão simples (média dos 3 meses
  anteriores), em % da entrada mensal típica da pessoa, para poder juntar rendas diferentes;
- se a sobra real ficou abaixo da estimativa pessimista (o alvo é 20% das vezes);
- quanto a margem pessimista precisaria crescer para acertar os 20%, medido sem olhar a
  própria pessoa (deixa-uma-fora).

Cada pessoa pesa igual: primeiro a mediana por pessoa, depois a mediana entre pessoas.
Os intervalos são reamostrando pessoas (bootstrap). Critérios de sucesso: PILOTO.md.

C4 (identificar antes da dívida): para cada mês, a previsão do dia 1 aponta se vai haver aperto
(juros, multa, cheque especial ou fatura paga perto do mínimo)? O que conta é o PRIMEIRO aperto,
depois de 2+ meses sem; quem já aperta é achado pela regra "apertou no mês passado".
"""

import argparse
import csv
import hashlib
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from tempi.calendario import Z_PESSIMISTA, Calendario
from tempi.fontes import extrato, pluggy
from tempi.fontes.coleta import RENDA_VARIAVEL, juntar
from validar_extrato import teste_no_passado

PASTA = Path(__file__).parent / "dados_reais"
MIN_MESES = 6              # meses completos de extrato para entrar na análise
ALVO_PESSIMISTA = 0.20
FAIXA_PESSIMISTA = (0.15, 0.25)
GANHO_MINIMO = 0.20        # o calendário precisa errar 20% menos que a média de 3 meses
CV_VARIAVEL = 0.25         # renda medida como variável: desvio / média das entradas mensais
MIN_PESSOAS = 10           # abaixo disso, mostra os números mas não dá veredito
MIN_COMPLETOS = 0.70       # fração das pessoas sem banco faltando
# C4: aperto = categoria da Pluggy de juros/multa/cheque especial, ou fatura paga perto do mínimo
CATEGORIAS_APERTO = {"Late payment and overdraft costs", "Interests charged"}
PERTO_DO_MINIMO = 1.05     # pagou até 5% acima do mínimo...
MINIMO_RELEVANTE = 0.5     # ...e o mínimo era menos da metade da fatura
JANELA_PAGAMENTO = (7, 5)  # dias antes e depois do vencimento em que o pagamento conta
LIMPOS_ANTES = 2           # primeiro aperto: depois de 2+ meses sem aperto
ALARME_FALSO = 0.25        # o alarme dispara em no máximo 25% dos meses sem aperto
ACERTO_C4 = 0.50           # e pega pelo menos metade dos primeiros apertos
MIN_PRIMEIROS = 15         # abaixo disso, o C4 é só descritivo
JANELA_TIPICA = 6          # sobra típica: mediana dos 6 meses anteriores
pct = lambda v: "–" if v is None or not np.isfinite(v) else f"{v:.0%}"


# ---------------- leitura ----------------

def grupo(codigo: str) -> str:
    """Um terço das pessoas fica reservado, sorteado pelo código (sempre o mesmo grupo)."""
    return "reserva" if int(hashlib.sha256(codigo.encode()).hexdigest(), 16) % 3 == 0 else "desenvolvimento"


def ler_participantes(pasta: Path, prefixo: str = "participante") -> dict[str, dict]:
    """{código: download}, juntando os arquivos do mesmo código (o mais novo prevalece)."""
    por_codigo: dict[str, list[Path]] = {}
    for a in pasta.glob(f"{prefixo}_*.json"):
        m = re.fullmatch(rf"{prefixo}_([A-Z]+)(?:_\d{{8}})?\.json", a.name)
        if m:
            por_codigo.setdefault(m.group(1), []).append(a)
    out = {}
    for codigo, arqs in sorted(por_codigo.items()):
        arqs.sort(key=lambda p: p.stat().st_mtime)
        dados = pluggy.ler(arqs[0])
        for a in arqs[1:]:
            dados = juntar(dados, pluggy.ler(a))
        out[codigo] = dados
    return out


def ler_perfis(pasta: Path) -> dict[str, str]:
    """{código: perfil declarado}; vale a última resposta."""
    arq = pasta / "perfis.csv"
    if not arq.exists():
        return {}
    with arq.open(encoding="utf-8") as f:
        return {linha["participante"]: linha["perfil"] for linha in csv.DictReader(f)}


# ---------------- cálculo ----------------

def avaliar_pessoa(dados: dict, perfil: str = "") -> tuple[dict, pd.DataFrame]:
    """Resumo da pessoa e as previsões do teste no passado (vazio se não é elegível).

    O perfil declarado entra só como chance de 13º (tempi/calendario.py), nunca como valor."""
    ex = extrato.montar([dados])
    ex.perfil = np.array([perfil])
    completos = ex.meses - 1
    ent = ex.mensal(ex.entradas)[0, :-1]
    escala = max(float(np.median(ent)), 100.0) if completos else 100.0
    info = {"meses": completos, "escala": escala,
            "cv_renda": float(np.std(ent) / max(np.mean(ent), 1.0)) if completos else np.nan,
            "faltam_bancos": ", ".join(ex.bancos_nao_conectados[0])}
    info["elegivel"] = completos >= MIN_MESES
    if not info["elegivel"]:
        return info, pd.DataFrame()
    t = teste_no_passado(Calendario(ex), ex, 0)
    t["err_cal"] = (t["calendario"] - t["real"]).abs() / escala
    t["err_simples"] = (t["simples"] - t["real"]).abs() / escala
    t["abaixo"] = t["real"] < t["pessimista"]
    # distância até a sobra real em "desvios" do calendário: real < central - k*desvio  <=>  z > k
    desvio = np.maximum((t["calendario"] - t["pessimista"]) / Z_PESSIMISTA, 0.01 * escala)
    t["z"] = (t["calendario"] - t["real"]) / desvio
    return info, t


def meses_aperto(dados: dict) -> set[str]:
    """Meses ("AAAA-MM") com sinal de aperto: juros, multa ou cheque especial (categoria da Pluggy)
    ou fatura paga perto do mínimo. Fatura sem pagamento achado não conta (pode ter sido paga
    por um banco não conectado)."""
    meses = set()
    for lst in dados["transacoes"].values():
        for t in lst:
            if (t.get("category") or "") in CATEGORIAS_APERTO and t.get("status") != "PENDING":
                meses.add(t["date"][:7])
    tipo = {c["id"]: c.get("type") for c in dados["contas"]}
    dia = lambda t: date.fromisoformat(t["date"][:10])
    # pagamento da fatura: crédito na conta do cartão; se não houver, débito "Credit card payment" no banco
    no_cartao = [(dia(t), abs(float(t["amount"]))) for k, l in dados["transacoes"].items() if tipo.get(k) == "CREDIT"
                 for t in l if t.get("type") == "CREDIT"]
    no_banco = [(dia(t), abs(float(t["amount"]))) for k, l in dados["transacoes"].items() if tipo.get(k) == "BANK"
                for t in l if t.get("type") == "DEBIT" and (t.get("category") or "") == "Credit card payment"]
    pagamentos = no_cartao or no_banco
    antes, depois = (timedelta(days=d) for d in JANELA_PAGAMENTO)
    for lst in (dados.get("faturas") or {}).values():
        for f in lst:
            total, minimo = float(f.get("totalAmount") or 0), float(f.get("minimumPaymentAmount") or 0)
            if total <= 0 or minimo <= 0 or minimo >= MINIMO_RELEVANTE * total:
                continue
            venc = date.fromisoformat(f["dueDate"][:10])
            pago = sum(v for d, v in pagamentos if venc - antes <= d <= venc + depois)
            if 0 < pago <= PERTO_DO_MINIMO * minimo:
                meses.add(f["dueDate"][:7])
    return meses


def apertos_pessoa(dados: dict, perfil: str = "") -> pd.DataFrame:
    """Um mês por linha (os mesmos do teste no passado): houve aperto, houve no mês anterior, é o
    primeiro aperto, e a pontuação de risco feita no dia 1: quanto a sobra prevista fica abaixo da
    sobra típica da pessoa, em % da entrada típica. Vazio se a pessoa não é elegível."""
    ex = extrato.montar([dados])
    ex.perfil = np.array([perfil])
    if ex.meses - 1 < MIN_MESES:
        return pd.DataFrame()
    aperto = meses_aperto(dados)
    rotulo = lambda m: f"{ex.inicio.year + (ex.inicio.month - 1 + m) // 12}-{(ex.inicio.month - 1 + m) % 12 + 1:02d}"
    ap_mes = [rotulo(m) in aperto for m in range(ex.meses)]
    escala = max(float(np.median(ex.mensal(ex.entradas)[0, :-1])), 100.0)
    sobra, cal = ex.sobra_mensal()[0], Calendario(ex)
    linhas = []
    for m in range(3, ex.meses - 1):
        central, _ = cal.prever(m, 0, np.array([0]))
        tipica = float(np.median(sobra[max(0, m - JANELA_TIPICA):m]))
        limpos = m >= LIMPOS_ANTES and not any(ap_mes[m - LIMPOS_ANTES:m])
        linhas.append({"mes": m, "aperto": ap_mes[m], "antes": ap_mes[m - 1], "limpos_antes": limpos,
                       "primeiro": limpos and ap_mes[m], "risco": (tipica - float(central[0])) / escala,
                       "banco_faltando": bool(ex.bancos_nao_conectados[0])})
    return pd.DataFrame(linhas)


def auc(score, y) -> float:
    """Chance de um mês com aperto ter pontuação maior que um sem (0,5 = sorte)."""
    y, s = np.asarray(y, bool), np.asarray(score, float)
    if y.all() or not y.any():
        return np.nan
    r = pd.Series(s).rank().to_numpy()
    return float((r[y].sum() - y.sum() * (y.sum() + 1) / 2) / (y.sum() * (~y).sum()))


def alarmes(a: pd.DataFrame) -> pd.DataFrame:
    """Coluna alarme: o corte de cada pessoa é medido nas OUTRAS (deixa-uma-fora), como o que deixa
    o alarme disparar em ALARME_FALSO dos meses sem aperto."""
    a = a.copy()
    a["alarme"] = False
    for c in a["codigo"].unique():
        sel = a["codigo"] == c
        sem = a.loc[~sel & ~a["aperto"], "risco"]
        if len(sem):
            a.loc[sel, "alarme"] = a.loc[sel, "risco"] > np.quantile(sem, 1 - ALARME_FALSO)
    return a


def resumo_c4(a: pd.DataFrame) -> dict:
    if not len(a):
        return {"pessoas": 0, "meses": 0, "apertos": 0, "primeiros": 0}
    p, sem = a[a["primeiro"]], a[~a["aperto"]]
    return {"pessoas": a["codigo"].nunique(), "meses": len(a), "apertos": int(a["aperto"].sum()),
            "pessoas_com_aperto": int(a.groupby("codigo")["aperto"].any().sum()), "primeiros": len(p),
            "pega_primeiros": p["alarme"].mean() if len(p) else np.nan,
            "alarme_falso": sem["alarme"].mean() if len(sem) else np.nan,
            "auc_tempi": auc(a["risco"], a["aperto"]), "auc_mes_passado": auc(a["antes"], a["aperto"]),
            "auc_primeiro": auc(a.loc[a["limpos_antes"], "risco"], a.loc[a["limpos_antes"], "aperto"]),
            "mes_passado_pega": a.loc[a["aperto"], "antes"].mean() if a["aperto"].any() else np.nan}


def por_pessoa(t: pd.DataFrame) -> pd.DataFrame:
    return t.groupby("codigo").agg(err_cal=("err_cal", "median"), err_simples=("err_simples", "median"),
                                   abaixo=("abaixo", "mean"), abaixo_recal=("abaixo_recal", "mean"))


def resumo(p: pd.DataFrame) -> dict:
    if len(p) == 0:
        return {"pessoas": 0, "err_cal": np.nan, "err_simples": np.nan, "ganho": np.nan,
                "abaixo": np.nan, "abaixo_recal": np.nan}
    ec, es = p["err_cal"].median(), p["err_simples"].median()
    return {"pessoas": len(p), "err_cal": ec, "err_simples": es, "ganho": 1 - ec / es if es > 0 else np.nan,
            "abaixo": p["abaixo"].mean(), "abaixo_recal": p["abaixo_recal"].mean()}


def intervalo(p: pd.DataFrame, chave: str, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """Intervalo de 90% reamostrando pessoas."""
    if len(p) < 3:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    vals = [resumo(p.iloc[rng.integers(0, len(p), len(p))])[chave] for _ in range(n)]
    return tuple(np.nanquantile(vals, [0.05, 0.95]))


def recalibrar(t: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Margem pessimista recalibrada: o fator k (no lugar de 0,84) que deixa 20% das previsões abaixo.

    Para avaliar sem trapaça, o k de cada pessoa é medido nas OUTRAS pessoas (deixa-uma-fora).
    Devolve as previsões com a coluna abaixo_recal e o k medido em todas, para usar no modelo.
    """
    q = 1 - ALVO_PESSIMISTA
    k_todos = float(np.quantile(t["z"], q))
    t = t.copy()
    t["abaixo_recal"] = np.nan
    codigos = t["codigo"].unique()
    if len(codigos) >= 2:
        for c in codigos:
            sel = t["codigo"] == c
            k = np.quantile(t.loc[~sel, "z"], q)
            t.loc[sel, "abaixo_recal"] = (t.loc[sel, "z"] > k).astype(float)
    return t, k_todos


def avaliar(downloads: dict[str, dict], perfis: dict[str, str]) -> dict:
    pessoas, previsoes, apertos = [], [], []
    for codigo, dados in downloads.items():
        perfil = perfis.get(codigo, "")
        info, t = avaliar_pessoa(dados, perfil)
        a = apertos_pessoa(dados, perfil) if info["elegivel"] else pd.DataFrame()
        if len(a):
            apertos.append(a.assign(codigo=codigo))
        info.update(codigo=codigo, perfil=perfil or "não informado",
                    variavel_declarada=perfil in RENDA_VARIAVEL if perfil else None,
                    variavel_medida=bool(info["cv_renda"] > CV_VARIAVEL))
        pessoas.append(info)
        if len(t):
            previsoes.append(t.assign(codigo=codigo))
    pessoas = pd.DataFrame(pessoas)
    a = alarmes(pd.concat(apertos, ignore_index=True)) if apertos else pd.DataFrame()
    if not previsoes:
        return {"pessoas": pessoas, "previsoes": pd.DataFrame(), "k": np.nan, "apertos": a}
    t, k = recalibrar(pd.concat(previsoes, ignore_index=True))
    return {"pessoas": pessoas, "previsoes": t, "k": k, "apertos": a}


# ---------------- relatório ----------------

def criterios(r: dict) -> list[tuple[str, str, str]]:
    """(critério, resultado, veredito) — ver PILOTO.md, seção 6."""
    pessoas, t = r["pessoas"], r["previsoes"]
    eleg = pessoas[pessoas["elegivel"]]
    n = len(eleg)
    pp = por_pessoa(t) if len(t) else pd.DataFrame()
    geral = resumo(pp)
    veredito = lambda ok: "—  amostra pequena" if n < MIN_PESSOAS else ("✓" if ok else "✗")
    out = []
    completos = (eleg["faltam_bancos"] == "").mean() if n else np.nan
    out.append(("C0  Pessoas com todos os bancos conectados ≥ 70%", pct(completos),
                veredito(completos >= MIN_COMPLETOS)))
    a = geral["abaixo_recal"]
    out.append(("C1  Margem recalibrada fura 15–25% das vezes (deixa-uma-fora)", pct(a),
                veredito(FAIXA_PESSIMISTA[0] <= a <= FAIXA_PESSIMISTA[1])))
    lo, _ = intervalo(pp, "ganho")
    out.append(("C2  Calendário erra ≥ 20% menos que a média de 3 meses",
                f"{pct(geral['ganho'])} (90%: a partir de {pct(lo)})", veredito(geral["ganho"] >= GANHO_MINIMO)))
    var = eleg["codigo"][eleg["variavel_declarada"].fillna(eleg["variavel_medida"]).astype(bool)]
    rv = resumo(pp.loc[pp.index.isin(var)]) if len(pp) else resumo(pp)
    ok = rv["ganho"] >= GANHO_MINIMO
    out.append((f"C3  Idem na renda variável ({rv['pessoas']} pessoas)", pct(rv["ganho"]),
                "—  amostra pequena" if rv["pessoas"] < MIN_PESSOAS else ("✓" if ok else "✗")))
    c4 = resumo_c4(r.get("apertos", pd.DataFrame()))
    ok = c4["primeiros"] and c4["pega_primeiros"] >= ACERTO_C4 and c4["alarme_falso"] <= ALARME_FALSO
    out.append((f"C4  Alarme pega ≥ 50% dos primeiros apertos ({c4['primeiros']}), "
                f"com alarme falso ≤ 25%", f"{pct(c4.get('pega_primeiros'))}, falso {pct(c4.get('alarme_falso'))}",
                f"—  amostra pequena (< {MIN_PRIMEIROS})" if c4["primeiros"] < MIN_PRIMEIROS else ("✓" if ok else "✗")))
    return out


def tabela(t: pd.DataFrame, por: str | None = None) -> pd.DataFrame:
    if por is None:
        linhas = {"todas": resumo(por_pessoa(t))}
    else:
        linhas = {v: resumo(por_pessoa(g)) for v, g in t.groupby(por)}
    df = pd.DataFrame(linhas).T[["pessoas", "err_cal", "err_simples", "ganho", "abaixo", "abaixo_recal"]]
    df["pessoas"] = df["pessoas"].astype(int)
    for c in ("err_cal", "err_simples", "ganho", "abaixo", "abaixo_recal"):
        df[c] = df[c].map(pct)
    return df.rename(columns={"err_cal": "erro calendário", "err_simples": "erro média 3m", "ganho": "ganho",
                              "abaixo": "fura pessimista (hoje)", "abaixo_recal": "fura (recalibrada)"})


def imprimir(r: dict) -> None:
    pessoas, t = r["pessoas"], r["previsoes"]
    eleg = pessoas[pessoas["elegivel"]] if len(pessoas) else pessoas
    print(f"\nParticipantes lidos: {len(pessoas)}. Elegíveis (≥ {MIN_MESES} meses completos): {len(eleg)}.")
    if len(pessoas):
        print("Perfil declarado: " + ", ".join(f"{k} {v}" for k, v in pessoas["perfil"].value_counts().items()))
        print(f"Renda variável medida (desvio > {CV_VARIAVEL:.0%} da média): "
              f"{int(pessoas['variavel_medida'].sum())} de {len(pessoas)}")
    if not len(t):
        print("Ainda não há previsões para avaliar.")
        return
    print(f"Previsões avaliadas: {len(t)} (mês × dia de decisão).")
    print("\nErros em % da entrada mensal típica de cada pessoa; mediana por pessoa, depois entre pessoas.")
    print("\n1) Geral")
    print(tabela(t).to_string())
    print("\n2) Por dia da decisão")
    print(tabela(t, "dia").to_string())
    t2 = t.merge(pessoas[["codigo", "perfil", "variavel_medida"]], on="codigo")
    t2["renda medida"] = np.where(t2["variavel_medida"], "variável", "estável")
    print("\n3) Por renda medida")
    print(tabela(t2, "renda medida").to_string())
    print("\n4) Por perfil declarado")
    print(tabela(t2, "perfil").to_string())
    print(f"\n5) Margem pessimista: hoje usa {Z_PESSIMISTA:.2f} desvio(s); para furar 20% das vezes "
          f"nestes dados seriam {r['k']:.2f}.")
    a = r.get("apertos", pd.DataFrame())
    c4 = resumo_c4(a)
    num = lambda v: "–" if v is None or not np.isfinite(v) else f"{v:.2f}"
    print(f"\n6) Apertos (juros, multa, cheque especial, fatura perto do mínimo): {c4['apertos']} de "
          f"{c4['meses']} meses, em {c4.get('pessoas_com_aperto', 0)} de {c4['pessoas']} pessoas; "
          f"primeiros apertos: {c4['primeiros']}.")
    if c4["meses"]:
        print(f"   Quem acha melhor os meses de aperto (0,50 = sorte): \"apertou no mês passado\" "
              f"{num(c4['auc_mes_passado'])}, Tempi {num(c4['auc_tempi'])}; "
              f"só depois de {LIMPOS_ANTES} meses sem aperto, Tempi {num(c4['auc_primeiro'])}.")
        print(f"   \"Apertou no mês passado\" já avisa {pct(c4['mes_passado_pega'])} dos apertos. "
              f"Com banco faltando: {int(a['banco_faltando'].groupby(a['codigo']).first().sum())} pessoa(s) "
              "(os juros podem estar no banco não conectado).")
    print("\n7) Critérios de sucesso (PILOTO.md)")
    for nome, valor, v in criterios(r):
        print(f"   {v:<26} {nome}: {valor}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # console do Windows
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--final", action="store_true", help="inclui o grupo reservado")
    ap.add_argument("--sandbox", action="store_true", help="usa os arquivos sandbox_*.json")
    args = ap.parse_args()
    downloads = ler_participantes(PASTA, "sandbox" if args.sandbox else "participante")
    if not args.final and not args.sandbox:
        reservados = [c for c in downloads if grupo(c) == "reserva"]
        downloads = {c: d for c, d in downloads.items() if c not in reservados}
        print(f"Grupo reservado fora da análise: {len(reservados)} pessoa(s). Use --final só no fim do piloto.")
    r = avaliar(downloads, ler_perfis(PASTA))
    imprimir(r)
    saida = PASTA / "avaliacao"
    saida.mkdir(parents=True, exist_ok=True)
    r["pessoas"].to_csv(saida / "pessoas.csv", index=False)
    if len(r["previsoes"]):
        r["previsoes"].to_csv(saida / "previsoes.csv", index=False)
    if len(r["apertos"]):
        r["apertos"].to_csv(saida / "apertos.csv", index=False)
    print(f"\nDetalhe por pessoa em {saida} (fora do git).")


if __name__ == "__main__":
    main()
