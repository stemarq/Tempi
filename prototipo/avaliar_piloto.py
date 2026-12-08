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
"""

import argparse
import csv
import hashlib
import re
import sys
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
    pessoas, previsoes = [], []
    for codigo, dados in downloads.items():
        perfil = perfis.get(codigo, "")
        info, t = avaliar_pessoa(dados, perfil)
        info.update(codigo=codigo, perfil=perfil or "não informado",
                    variavel_declarada=perfil in RENDA_VARIAVEL if perfil else None,
                    variavel_medida=bool(info["cv_renda"] > CV_VARIAVEL))
        pessoas.append(info)
        if len(t):
            previsoes.append(t.assign(codigo=codigo))
    pessoas = pd.DataFrame(pessoas)
    if not previsoes:
        return {"pessoas": pessoas, "previsoes": pd.DataFrame(), "k": np.nan}
    t, k = recalibrar(pd.concat(previsoes, ignore_index=True))
    return {"pessoas": pessoas, "previsoes": t, "k": k}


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
    print("\n6) Critérios de sucesso (PILOTO.md)")
    for nome, valor, v in criterios(r):
        print(f"   {v:<20} {nome}: {valor}")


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
    print(f"\nDetalhe por pessoa em {saida} (fora do git).")


if __name__ == "__main__":
    main()
