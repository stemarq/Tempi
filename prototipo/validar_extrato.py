"""Testa o calendário financeiro com extratos de verdade (Open Finance via Pluggy).

Uso:
    python validar_extrato.py --sandbox              # cria um item no Pluggy Bank (dados fictícios)
    python validar_extrato.py --item <ITEM_ID> ...   # items já conectados (ex.: MeuPluggy, suas contas)
    python validar_extrato.py --arquivo dados_reais/x.json ...   # downloads já salvos (sem chamar a API)

Chaves no arquivo .env (fora do git): PLUGGY_CLIENT_ID e PLUGGY_CLIENT_SECRET.
Os downloads ficam em dados_reais/ (também fora do git), já pseudonimizados: sem nomes,
descrições ou números de conta, e com CPF/CNPJ trocados por códigos (tempi/fontes/pseudonimizar.py).

O que mostra, para cada pessoa:
1. Os fluxos que o calendário reconheceu (renda, contas, fatura...), com padrão, valor e dia típicos.
2. O teste no passado: para cada mês completo, a previsão da sobra feita nos dias 1, 6, 11, 16,
   21 e 26 comparada com a sobra real, contra uma previsão simples (média dos 3 meses anteriores).
3. A agenda do mês atual, como a Tempi a veria hoje.
"""

import argparse
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from tempi.calendario import RECORRENTE, Calendario
from tempi.dados import DIAS
from tempi.fontes import extrato, pluggy
from tempi.fontes.pseudonimizar import Pseudonimizador, carregar_chave

PASTA = Path(__file__).parent / "dados_reais"
DIAS_TESTE = (0, 5, 10, 15, 20, 25)
reais = lambda v: f"R$ {v:,.0f}".replace(",", ".")


def baixar(args) -> list[dict]:
    if args.arquivo:
        return [pluggy.ler(a) for a in args.arquivo]
    pluggy.carregar_env(Path(__file__).parent / ".env")
    api = pluggy.Pluggy()
    ids = list(args.item or [])
    if args.sandbox:
        cands = [c for c in api.conectores(sandbox=True) if "pluggy bank" in c.get("name", "").lower()]
        if not cands:
            raise SystemExit("Conector 'Pluggy Bank' não encontrado no sandbox.")
        con = cands[0]
        print(f"Criando item no sandbox: {con['name']} (id {con['id']})...")
        item = api.criar_item(con["id"], {"user": "user-ok", "password": "password-ok"})
        api.esperar_item(item["id"], mfa="123456")
        ids.append(item["id"])
    downloads = []
    pseudo = Pseudonimizador(carregar_chave())
    for item_id in ids:
        print(f"Baixando item {item_id}...")
        bruto = api.baixar(item_id, meses=args.meses)
        # o extrato original fica só na memória: em disco vai apenas a versão pseudonimizada
        d = pseudo.download(bruto)
        nome = "sandbox" if args.sandbox and item_id == ids[-1] else f"participante_{pseudo.participante(bruto)}"
        destino = PASTA / f"{nome}_{datetime.now():%Y%m%d}.json"
        pluggy.salvar(d, destino)
        print(f"Salvo (pseudonimizado): {destino.name}")
        downloads.append(d)
    return downloads


def fluxos(cal: Calendario, ex, i: int) -> pd.DataFrame:
    m = ex.meses - 1
    s = cal.estatisticas(m)
    linhas = []
    for f in range(cal.F):
        if not ex.descricao[i, f] or s["presenca"][i, f] == 0:
            continue
        rec = s["presenca"][i, f] >= RECORRENTE
        n = int(s["n_tipico"][i, f])
        linhas.append({
            "fluxo": ex.descricao[i, f][:45],
            "tipo": "entrada" if s["valor_mes"][i, f] > 0 else "saída",
            "padrão": ("mensal" if n == 1 else f"{n}x/mês") if rec else "eventual",
            "presença": f"{s['presenca'][i, f]:.0%}",
            "valor típico/mês": reais(s["valor_mes"][i, f]),
            "dia típico": int(s["dia_tipico"][i, f]) + 1 if s["dia_tipico"][i, f] >= 0 else "",
        })
    df = pd.DataFrame(linhas)
    return df.sort_values(["tipo", "presença"], ascending=[True, False]) if len(df) else df


def teste_no_passado(cal: Calendario, ex, i: int) -> pd.DataFrame:
    """Previsão da sobra do mês em vários dias, para cada mês completo com 3+ meses de histórico."""
    real = ex.sobra_mensal()[i]
    ent = ex.entradas[i].reshape(ex.meses, DIAS)
    sai = ex.saidas_fixas[i].reshape(ex.meses, DIAS)
    cum = np.concatenate([np.zeros((ex.meses, 1)), (ent - sai).cumsum(axis=1)], axis=1)
    linhas = []
    for m in range(3, ex.meses - 1):  # o último mês está incompleto
        for d in DIAS_TESTE:
            central, pess = cal.prever(m, d, np.array([i]))
            resto_ant = (cum[m - 3:m, -1] - cum[m - 3:m, d]).mean()  # simples: o resto médio dos 3 meses anteriores
            linhas.append({"mes": m, "dia": d + 1, "real": real[m], "calendario": central[0],
                           "pessimista": pess[0], "simples": cum[m, d] + resto_ant})
    return pd.DataFrame(linhas)


def relatorio(ex, cal: Calendario, i: int) -> None:
    print(f"\n{'=' * 78}\nPESSOA {i + 1}: {ex.meses} meses de extrato desde {ex.inicio:%m/%Y}")
    sobra = ex.sobra_mensal()[i]
    print(f"Sobra mensal (meses completos): mediana {reais(np.median(sobra[:-1]))}, "
          f"de {reais(sobra[:-1].min())} a {reais(sobra[:-1].max())}")
    if ex.bancos_nao_conectados[i]:
        print("⚠ Transferências de/para contas suas em bancos não conectados: "
              + ", ".join(ex.bancos_nao_conectados[i])
              + ". Conecte-os em meu.pluggy.ai para a Tempi ver a renda de verdade.")
    print("\n1) Fluxos reconhecidos")
    print(fluxos(cal, ex, i).to_string(index=False))
    t = teste_no_passado(cal, ex, i)
    print("\n2) Teste no passado: erro da previsão da sobra do mês")
    if len(t) == 0:
        print("   Precisa de pelo menos 5 meses de extrato.")
    else:
        t["err_cal"] = (t["calendario"] - t["real"]).abs()
        t["err_simples"] = (t["simples"] - t["real"]).abs()
        por_dia = t.groupby("dia")[["err_cal", "err_simples"]].median().round(0)
        por_dia.columns = ["calendário", "média 3 meses"]
        print(por_dia.map(reais).to_string())
        abaixo = (t["real"] < t["pessimista"]).mean()
        print(f"   Erro mediano geral: calendário {reais(t['err_cal'].median())}, "
              f"simples {reais(t['err_simples'].median())}. "
              f"Mês pior que o pessimista: {abaixo:.0%} das previsões (alvo ~20%).")
    m, d = ex.meses - 1, ex.dias_no_ultimo_mes
    print(f"\n3) Agenda do mês atual, vista no dia {d}")
    ag = cal.agenda(i, m, d)
    for col in ("já no mês", "ainda previsto"):
        ag[col] = ag[col].map(reais)
    ag["certeza"] = ag["certeza"].map(lambda v: f"{v:.0%}")
    ag["fluxo"] = ag["fluxo"].str.slice(0, 40)
    print(ag.drop(columns=["padrão"]).to_string(index=False))
    central, pess = cal.prever(m, d, np.array([i]))
    print(f"   Sobra estimada do mês: {reais(central[0])} (pessimista {reais(pess[0])})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sandbox", action="store_true")
    ap.add_argument("--item", nargs="*")
    ap.add_argument("--arquivo", nargs="*")
    ap.add_argument("--meses", type=int, default=12)
    args = ap.parse_args()
    if not (args.sandbox or args.item or args.arquivo):
        ap.error("use --sandbox, --item ou --arquivo")
    ex = extrato.montar(baixar(args))
    cal = Calendario(ex)
    for i in range(ex.n):
        relatorio(ex, cal, i)


if __name__ == "__main__":
    main()
