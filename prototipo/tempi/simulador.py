"""Simulador dia a dia do comportamento de pagamento.

Modelo do cliente, a cada mês:
- recebe as entradas e paga as contas fixas nos dias em que ocorrem;
- é avisado do valor da parcela no dia de decisão da política e refaz
  o orçamento do resto do mês (antes disso, conta com a parcela de sempre);
- gasta no dia a dia uma fração (`propensao`) do que sobra depois das
  contas e das obrigações com o empréstimo, espalhada pelo mês;
- paga uma parcela, da mais antiga para a mais nova, quando tem saldo
  para pagá-la inteira.

Parcelas em atraso recebem multa de 2% e juros de mora de 1% ao mês.
"""

from dataclasses import dataclass

import numpy as np

from .dados import DIAS, Carteira
from .politicas import Politica

MULTA = 0.02
MORA_DIA = 0.01 / DIAS


@dataclass
class Resultado:
    nome: str
    valores: np.ndarray       # (n, max_parcelas) valor cobrado em cada parcela
    dias_atraso: np.ndarray   # (n, max_parcelas) dias de atraso (nan se a parcela não existe)
    recebido_mes: np.ndarray  # (n, meses) quanto o credor recebeu em cada mês
    vp_recebido: np.ndarray   # (n,) valor presente do recebido, na data da contratação
    em_aberto: np.ndarray     # (n,) quanto ficou sem pagar no fim da observação
    n_parcelas: np.ndarray    # (n,) prazo final de cada contrato (pode ter sido prorrogado)


def simular(c: Carteira, nome: str, dia_venc: np.ndarray, politica: Politica) -> Resultado:
    n, kmax = c.n, int(c.n_parcelas.max()) + politica.prazo_extra_max
    inicio = c.mes_inicio_emprestimo
    k_idx = np.arange(kmax)
    # A parcela j vence no mês inicio + 1 + j, no dia dia_venc.
    venc_base = (inicio + 1 + k_idx[None, :]) * DIAS + (dia_venc[:, None] - 1)

    def prazo():  # a política pode prorrogar contratos durante a simulação
        return c.n_parcelas if politica.n_parcelas is None else politica.n_parcelas

    def cronograma(n_parc):
        existe = k_idx[None, :] < n_parc[:, None]
        return existe, np.where(existe, venc_base, np.iinfo(np.int64).max)

    existe, dia_vencimento = cronograma(prazo())

    valores = np.zeros((n, kmax))
    devido = np.zeros((n, kmax))
    pago_em = np.full((n, kmax), -1)
    multado = np.zeros((n, kmax), dtype=bool)

    saldo = c.saldo_inicial.astype(float).copy()
    saldo_inicio_mes = saldo.copy()
    entradas_mes = c.mensal(c.entradas)
    fixos_mes = c.mensal(c.saidas_fixas)
    recebido_mes = np.zeros((n, c.meses))
    vp_recebido = np.zeros(n)
    gasto_diario = np.zeros(n)
    gasto_feito = np.zeros(n)
    em_atraso = np.zeros(n)
    dia_decisao = politica.dia_decisao(dia_venc) - 1  # 0..29
    B = c.parcela_base

    for t in range(c.meses * DIAS):
        m, d = divmod(t, DIAS)
        j = m - (inicio + 1)
        ativos = (j >= 0) & (j < prazo())
        if d == 0:
            saldo_inicio_mes = saldo.copy()
            atrasado = (pago_em < 0) & (dia_vencimento < t) & existe
            em_atraso = (devido * atrasado).sum(axis=1)
            # Até o aviso, o cliente conta com a parcela de sempre.
            livre = entradas_mes[:, m] - fixos_mes[:, m] - em_atraso - np.where(ativos, B, 0)
            gasto_diario = c.propensao * np.clip(livre, 0, None) / DIAS
            gasto_feito[:] = 0

        quem = ativos & (dia_decisao == d)
        if quem.any():
            v = politica.valor(t, m, j, quem, saldo, saldo_inicio_mes)
            existe, dia_vencimento = cronograma(prazo())
            valores[quem, j] = v[quem]
            devido[quem, j] = v[quem]
            # O cliente refaz o orçamento do resto do mês com o valor avisado.
            livre = entradas_mes[:, m] - fixos_mes[:, m] - em_atraso - v
            restante = np.clip(c.propensao * np.clip(livre, 0, None) - gasto_feito, 0, None)
            gasto_diario = np.where(quem, restante / (DIAS - d), gasto_diario)

        saldo += c.entradas[:, t] - c.saidas_fixas[:, t]

        # Encargos sobre parcelas vencidas e não pagas.
        vencida = (pago_em < 0) & (dia_vencimento < t)
        nova = vencida & ~multado
        devido[nova] *= 1 + MULTA
        multado |= nova
        devido[vencida] *= 1 + MORA_DIA

        # Paga parcelas vencidas ou vencendo hoje, da mais antiga para a mais nova.
        for jj in range(kmax):
            pode = (pago_em[:, jj] < 0) & (dia_vencimento[:, jj] <= t) & (saldo >= devido[:, jj])
            if not pode.any():
                continue
            valor = devido[pode, jj]
            saldo[pode] -= valor
            pago_em[pode, jj] = t
            recebido_mes[pode, m] += valor
            vp_recebido[pode] += valor * (1 + c.taxa) ** -((t - inicio * DIAS) / DIAS)

        gasto = np.minimum(gasto_diario, np.clip(saldo, 0, None))
        saldo -= gasto
        gasto_feito += gasto

    fim = c.meses * DIAS
    atraso = np.where(pago_em >= 0, pago_em, fim) - dia_vencimento
    atraso = np.where(existe, np.clip(atraso, 0, None), np.nan).astype(float)
    em_aberto = np.where(existe & (pago_em < 0), devido, 0.0).sum(axis=1)
    return Resultado(nome=nome, valores=valores, dias_atraso=atraso, recebido_mes=recebido_mes,
                     vp_recebido=vp_recebido, em_aberto=em_aberto, n_parcelas=prazo().copy())


def metricas(r: Resultado, c: Carteira, filtro: np.ndarray | None = None) -> dict:
    """Métricas da carteira inteira ou de um subconjunto (`filtro`, bool por cliente)."""
    f = np.ones(c.n, dtype=bool) if filtro is None else filtro
    atraso = r.dias_atraso[f]
    atraso_max = np.nanmax(atraso, axis=1)
    total_parcelas = np.isfinite(atraso).sum()
    # Variação do caixa do credor nos meses em que todos os contratos estão ativos.
    inicio = c.mes_inicio_emprestimo + 1
    caixa = r.recebido_mes[f][:, inicio:inicio + int(c.n_parcelas.min())].sum(axis=0)
    return {
        "cenario": r.nome,
        "parcelas_em_dia_%": 100 * (atraso == 0).sum() / total_parcelas,
        "contratos_atraso_30_%": 100 * (atraso_max >= 30).mean(),
        "contratos_inad_90_%": 100 * (atraso_max >= 90).mean(),
        "nao_recebido_%_do_principal": 100 * r.em_aberto[f].sum() / c.principal[f].sum(),
        "variacao_caixa_mensal_%": 100 * caixa.std() / caixa.mean(),
    }
