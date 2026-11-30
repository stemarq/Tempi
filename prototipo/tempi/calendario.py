"""Calendário financeiro: descobre no extrato o que é recorrente e prevê o mês.

Entrada: as transações do Open Finance agrupadas por contraparte (fluxo),
mais o gasto essencial do dia a dia. O calendário não sabe o que cada fluxo
é (salário, aluguel...): olha só os meses anteriores e mede, para cada um,
- presença: em quantos meses aparece;
- quantas vezes por mês acontece (1 = mensal, ~4 = semanal);
- valor típico (mistura da mediana com os últimos meses, para seguir tendências);
- dia típico e variação.
Exceções que o Open Finance já entrega identificadas:
- fatura do cartão: o valor fica conhecido no fechamento (8 dias antes do vencimento);
- parcela de outro empréstimo: valor de contrato.

Previsão do mês m no dia d (dias já vistos): o que já aconteceu + o que
falta de cada fluxo, com incerteza. Também monta a **agenda** do mês de um
cliente, que explica de onde vem a estimativa.

Nada depois do dia d do mês m é lido, exceto o valor da fatura do cartão já
fechada, que o banco do cliente já publicou.
"""

import warnings

import numpy as np
import pandas as pd

from .dados import (DIAS, ESSENCIAL, FECHAMENTO_CARTAO, FL, FLUXOS, MESMA_CONTRAPARTE, ROTULO_OPEN_FINANCE,
                    Carteira)

Z_PESSIMISTA = 0.84
JANELA = 12
RECORRENTE = 0.75  # presença mínima para tratar um fluxo como recorrente
F = len(FLUXOS)
CARTAO = FL["fatura_cartao"]


class Calendario:
    def __init__(self, c: Carteira, janela: int = JANELA):
        self.c, self.janela = c, janela
        # Fluxos do extrato. Na carteira sintética são fixos; num extrato real
        # (tempi/fontes/extrato.py) cada contraparte vira um fluxo.
        self.F = c.descricao.shape[1]
        self.cartao = getattr(c, "fluxo_cartao", CARTAO)              # índice da fatura do cartão (ou None)
        self.ligados = getattr(c, "mesma_contraparte", MESMA_CONTRAPARTE)  # pagamentos anuais ligados a uma renda
        self.rotulos = getattr(c, "rotulos", ROTULO_OPEN_FINANCE)        # fluxos identificados pelo Open Finance
        e = c.eventos
        mes = e.dia // DIAS
        # Agregados mensais por cliente e fluxo (o que já foi visto no extrato).
        self.tot = np.zeros((c.n, self.F, c.meses))
        self.cnt = np.zeros((c.n, self.F, c.meses))
        self.primeiro = np.full((c.n, self.F, c.meses), np.nan)
        np.add.at(self.tot, (e.cliente, e.fluxo, mes), e.valor)
        np.add.at(self.cnt, (e.cliente, e.fluxo, mes), 1)
        np.fmin.at(self.primeiro, (e.cliente, e.fluxo, mes), (e.dia % DIAS).astype(float))
        # Eventos separados por mês, para olhar só os dias já vistos.
        ordem = np.argsort(mes, kind="stable")
        limites = np.searchsorted(mes[ordem], np.arange(c.meses + 1))
        self._mes = [(e.cliente[ordem[a:b]], e.fluxo[ordem[a:b]], (e.dia[ordem[a:b]] % DIAS), e.valor[ordem[a:b]])
                     for a, b in zip(limites[:-1], limites[1:])]
        self.essencial_mes = c.gasto_essencial.reshape(c.n, c.meses, DIAS).sum(axis=2, dtype=float)
        self._stats = {}

    # ---------- o que se sabe de cada fluxo antes do mês m ----------

    def estatisticas(self, m: int) -> dict:
        if m in self._stats:
            return self._stats[m]
        w = np.arange(max(m - self.janela, 0), m)
        tot, cnt, prim = self.tot[:, :, w], self.cnt[:, :, w], self.primeiro[:, :, w]
        presente = cnt > 0
        n_pres = presente.sum(axis=2)
        presenca = n_pres / max(len(w), 1)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # fluxos sem nenhum evento na janela
            tot_p = np.where(presente, tot, np.nan)
            mediana = np.nanmedian(tot_p, axis=2)
            # média dos 3 meses presentes mais recentes (segue tendência de renda variável)
            idx_rec = np.where(presente, np.arange(len(w))[None, None, :], -1)
            rec = np.sort(idx_rec, axis=2)[:, :, -3:]
            vals = np.take_along_axis(tot_p, np.clip(rec, 0, None), axis=2)
            recente = np.nanmean(np.where(rec >= 0, vals, np.nan), axis=2)
            valor_mes = np.where(np.isfinite(recente), 0.5 * mediana + 0.5 * recente, mediana)
            n_tipico = np.maximum(np.nan_to_num(np.round(np.nanmedian(np.where(presente, cnt, np.nan), axis=2)), nan=1), 1)
            desvio = np.nanstd(tot_p, axis=2)
            dia_tipico = np.nanmedian(prim, axis=2)
            dia_max = np.nanmax(prim, axis=2)
        ess = self.essencial_mes[:, w]
        s = dict(
            presenca=presenca, n_tipico=n_tipico,
            valor_mes=np.nan_to_num(valor_mes), desvio=np.nan_to_num(desvio),
            dia_tipico=np.nan_to_num(dia_tipico, nan=-1), dia_max=np.nan_to_num(dia_max, nan=-1),
            essencial_dia=(ess[:, -3:].mean(axis=1) / DIAS) if len(w) else np.zeros(self.c.n),
            essencial_desvio=ess.std(axis=1) if len(w) > 1 else np.zeros(self.c.n),
            # mesmo mês do ano anterior (eventos anuais: 13º, IPVA)
            ano_passado=self.tot[:, :, m - 12] if m >= 12 else np.zeros((self.c.n, self.F)),
            ano_passado_ok=m >= 12,
        )
        self._stats[m] = s
        return s

    def _visto(self, m, d, idx):
        """Quantas transações e quanto valor de cada fluxo já apareceram no mês m até o dia d."""
        cl, fl, dm, v = self._mes[m]
        pos = np.full(self.c.n, -1)
        pos[idx] = np.arange(len(idx))
        sel = (dm < d) & (pos[cl] >= 0)
        k = pos[cl[sel]] * self.F + fl[sel]
        cnt = np.bincount(k, minlength=len(idx) * self.F).reshape(len(idx), self.F)
        val = np.bincount(k, weights=v[sel], minlength=len(idx) * self.F).reshape(len(idx), self.F)
        return cnt, val

    def _cartao_fechado(self, m, d, idx):
        """Valor da fatura deste mês, se ela já fechou e ainda não foi paga (senão nan)."""
        if self.cartao is None:
            return np.full(len(idx), np.nan)
        venc = self.c.dia_venc_cartao[idx] - 1
        fechou = d > venc - FECHAMENTO_CARTAO
        nao_paga = d <= venc
        valor = self.tot[idx, self.cartao, m]
        fatura_api = getattr(self.c, "fatura_mes", None)  # extrato real: valor vem da API de cartão
        if fatura_api is not None:
            valor = np.where(np.isfinite(fatura_api[idx, m]), fatura_api[idx, m], valor)
        return np.where(fechou & nao_paga, valor, np.nan)

    # ---------- previsão do mês ----------

    def componentes(self, m: int, d: int, idx: np.ndarray) -> dict:
        idx = np.asarray(idx)
        s = self.estatisticas(m)
        cnt, val = self._visto(m, d, idx)
        pres, n_tip = s["presenca"][idx], s["n_tipico"][idx]
        valor_mes, desvio = s["valor_mes"][idx], s["desvio"][idx]
        por_evento = valor_mes / n_tip
        faltam = np.clip(n_tip - cnt, 0, None)
        recorrente = pres >= RECORRENTE
        entrada = valor_mes > 0

        # Probabilidade de o que falta acontecer.
        p = np.where(recorrente, 1.0, pres * (DIAS - d) / DIAS)
        # Renda recorrente que não caiu até 3 dias depois do dia mais tardio de
        # costume: algo mudou (atraso, desemprego). Contas continuam devidas.
        sumiu = recorrente & entrada & (cnt == 0) & (d > s["dia_max"][idx] + 3)
        p = np.where(sumiu, 0.35, p)
        # Eventos anuais: pagamento extra de uma contraparte que já paga renda
        # recorrente (o 13º vem do mesmo CNPJ do salário), no mesmo mês do ano
        # passado. Eventos raros de outras contrapartes (emergência, Pix da
        # família) não se repetem por calendário: ficam com a chance histórica.
        if s["ano_passado_ok"]:
            ap = s["ano_passado"][idx]
            ligado = np.zeros((len(idx), self.F), dtype=bool)
            for f, dono in self.ligados.items():
                ligado[:, f] = recorrente[:, dono]
            anual = ligado & ~recorrente & (ap != 0) & (cnt == 0)
            p = np.where(anual, 0.9, p)
            por_evento = np.where(anual, ap, por_evento)
            faltam = np.where(anual, 1, faltam)

        esperado = p * faltam * por_evento
        var = (desvio * faltam / n_tip) ** 2 * np.where(recorrente, 1, 0.5) + (faltam * por_evento) ** 2 * p * (1 - p)

        # Fatura do cartão já fechada: valor conhecido, sem incerteza.
        fatura = self._cartao_fechado(m, d, idx)
        conhecida = np.isfinite(fatura)
        if self.cartao is not None:
            # o que ainda falta pagar dela (quem paga antes do vencimento já quitou parte ou tudo)
            falta_fatura = np.minimum(0, fatura - val[:, self.cartao])
            esperado[:, self.cartao] = np.where(conhecida, falta_fatura, esperado[:, self.cartao])
            var[:, self.cartao] = np.where(conhecida, 0, var[:, self.cartao])

        resta_dias = DIAS - d
        ess_visto = self.c.gasto_essencial[idx, m * DIAS:m * DIAS + d].sum(axis=1, dtype=float)
        ess_resto = s["essencial_dia"][idx] * resta_dias
        ess_var = (s["essencial_desvio"][idx] * np.sqrt(resta_dias / DIAS)) ** 2

        visto = val.sum(axis=1) - ess_visto
        resto = esperado.sum(axis=1) - ess_resto
        return dict(
            visto=visto, resto=resto, desvio=np.sqrt(var.sum(axis=1) + ess_var),
            entra_certo=np.where(recorrente & entrada & ~sumiu, esperado, 0).sum(axis=1),
            entra_incerto=np.where(~(recorrente & entrada & ~sumiu) & (esperado > 0), esperado, 0).sum(axis=1),
            sai_contas=-np.where(esperado < 0, esperado, 0).sum(axis=1),
            essencial=ess_resto, renda_sumiu=sumiu.any(axis=1).astype(float),
            cartao_conhecido=conhecida.astype(float),
            # por fluxo, para a agenda
            _cnt=cnt, _val=val, _esperado=esperado, _p=p, _var=var, _recorrente=recorrente, _sumiu=sumiu,
            _ess_visto=ess_visto, _conhecida=conhecida,
        )

    def prever(self, m: int, d: int, idx: np.ndarray):
        """Sobra do mês m (já visto + previsto), central e pessimista (R$)."""
        k = self.componentes(m, d, idx)
        central = k["visto"] + k["resto"]
        return central, central - Z_PESSIMISTA * k["desvio"]

    def prever_futuro(self, m: int, alvos: np.ndarray) -> np.ndarray:
        """Sobra esperada de meses inteiros `alvos` (>= m), com o que se sabe no início do mês m.

        Usa os padrões medidos até o mês m-1: fluxos recorrentes entram com o
        valor típico, eventuais com a chance histórica, o 13º pelo mesmo mês do
        ano anterior, e o gasto essencial no ritmo dos últimos meses.
        """
        s = self.estatisticas(m)
        rec = s["presenca"] >= RECORRENTE
        base = np.where(rec, s["valor_mes"], s["presenca"] * s["valor_mes"])  # (n, self.F)
        mensal = base.sum(axis=1) - s["essencial_dia"] * DIAS
        out = np.repeat(mensal[:, None], len(alvos), axis=1)
        # Pagamentos anuais ligados a uma renda recorrente (13º): pelo mesmo mês do ano anterior.
        for f, dono in self.ligados.items():
            for j, alvo in enumerate(alvos):
                ref = alvo - 12
                if 0 <= ref < m:
                    extra = np.where(rec[:, dono] & ~rec[:, f], self.tot[:, f, ref], 0)
                    out[:, j] += extra - np.where(rec[:, dono] & ~rec[:, f], s["presenca"][:, f] * s["valor_mes"][:, f], 0)
        return out

    # ---------- explicação ----------

    def agenda(self, i: int, m: int, d: int) -> pd.DataFrame:
        """O mês do cliente i como a Tempi o via no dia d: o que já aconteceu e o que espera."""
        c, s = self.c, self.estatisticas(m)
        k = self.componentes(m, d, np.array([i]))
        linhas = []
        for f in range(self.F):
            desc = c.descricao[i, f]
            visto, esperado = k["_val"][0, f], k["_esperado"][0, f]
            if not desc or (visto == 0 and abs(esperado) < 1):
                continue
            rotulo = self.rotulos.get(f)
            dia_tip = int(s["dia_tipico"][i, f]) + 1 if s["dia_tipico"][i, f] >= 0 else None
            if f == self.cartao and k["_conhecida"][0]:
                status, certeza = "fatura fechada: valor conhecido", 1.0
            elif k["_sumiu"][0, f]:
                status, certeza = f"⚠ não caiu no dia de costume (~{dia_tip})", float(k["_p"][0, f])
            elif esperado != 0:
                status = ("previsto" + (f", dia ~{dia_tip}" if dia_tip and k["_cnt"][0, f] == 0 else "")
                          + ("" if k["_recorrente"][0, f] else " (eventual)"))
                certeza = float(k["_p"][0, f])
            else:
                status, certeza = "já aconteceu", 1.0
            linhas.append({
                "fluxo": desc + (f" [{rotulo}]" if rotulo else ""),
                "tipo": "entrada" if (visto + esperado) > 0 else "saída",
                "já no mês": visto, "ainda previsto": esperado,
                "status": status, "certeza": certeza,
                "padrão": ("mensal" if s["n_tipico"][i, f] == 1 else f"{int(s['n_tipico'][i, f])}x por mês")
                          if s["presenca"][i, f] >= RECORRENTE else f"eventual ({s['presenca'][i, f]:.0%} dos meses)",
            })
        linhas.append({
            "fluxo": ESSENCIAL, "tipo": "saída", "já no mês": -k["_ess_visto"][0],
            "ainda previsto": -k["essencial"][0], "status": f"ritmo de ~R$ {s['essencial_dia'][i]:.0f}/dia",
            "certeza": 1.0, "padrão": "diário",
        })
        df = pd.DataFrame(linhas)
        df["ordem"] = (df["tipo"] == "saída").astype(int)
        return df.sort_values(["ordem", "ainda previsto"], ascending=[True, True]).drop(columns="ordem").reset_index(drop=True)
