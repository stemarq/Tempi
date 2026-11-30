"""Previsão a partir do histórico (os 12 primeiros meses).

Usa só o que a Tempi veria via Open Finance antes da contratação:
- entradas e saídas fixas de cada dia do histórico;
- a partir delas, a sobra mensal, o padrão sazonal e em que dias o
  dinheiro costuma entrar e sair.

Nada dos meses futuros é usado aqui.
"""

from dataclasses import dataclass

import numpy as np

from .dados import DIAS, MESES_HISTORICO, Carteira

Z_PESSIMISTA = 0.84      # ~percentil 20 de uma normal
PROPENSAO_ESTIMADA = 0.96  # fração da sobra livre que se supõe que o cliente gasta


@dataclass
class Previsao:
    sobra_provavel: np.ndarray    # (n, meses) sobra prevista (entradas - fixos) de cada mês
    sobra_pessimista: np.ndarray  # (n, meses) cenário pessimista (~P20)
    entrada_provavel: np.ndarray  # (n, meses) entradas previstas de cada mês
    fixo_provavel: np.ndarray     # (n,) saídas fixas típicas do mês
    fracao_entrada_depois: np.ndarray  # (n, DIAS+1) fração das entradas do mês que chega do dia d em diante
    fracao_fixo_depois: np.ndarray     # (n, DIAS+1) idem para as saídas fixas
    dia_ideal: np.ndarray         # (n,) dia de vencimento escolhido pelo teste no histórico


def _robusto(x: np.ndarray):
    med = np.median(x, axis=1, keepdims=True)
    return med, 1.4826 * np.median(np.abs(x - med), axis=1, keepdims=True)


def _sazonal(hist: np.ndarray, meses: int, peso: float):
    """Mediana do histórico misturada com o mesmo mês do ano anterior (limitado a ±2 desvios)."""
    med, desv = _robusto(hist)
    mesmo_mes = np.clip(hist[:, np.arange(meses) % MESES_HISTORICO], med - 2 * desv, med + 2 * desv)
    return (1 - peso) * med + peso * mesmo_mes, desv


def dia_por_historico(c: Carteira, candidatos=range(1, 29)) -> np.ndarray:
    """Para cada dia candidato, refaz o histórico como se o cliente já pagasse a
    parcela nesse dia e soma os dias de atraso. Escolhe o dia com menos atraso."""
    h = MESES_HISTORICO
    ent = c.entradas[:, : h * DIAS]
    sai = c.saidas_fixas[:, : h * DIAS]
    ent_m = ent.reshape(c.n, h, DIAS).sum(axis=2)
    sai_m = sai.reshape(c.n, h, DIAS).sum(axis=2)
    B = c.parcela_base
    atraso_total = np.zeros((len(candidatos), c.n))
    for k, dia in enumerate(candidatos):
        saldo = c.saldo_inicial.astype(float).copy()
        vencidas = np.zeros(c.n)
        gasto_dia = np.zeros(c.n)
        for t in range(DIAS, h * DIAS):  # o 1º mês só aquece o saldo
            m, d = divmod(t, DIAS)
            if d == 0:
                obrig = (vencidas + 1) * B
                gasto_dia = PROPENSAO_ESTIMADA * np.clip(ent_m[:, m] - sai_m[:, m] - obrig, 0, None) / DIAS
            saldo += ent[:, t] - sai[:, t]
            if d == dia - 1:
                vencidas += 1
            pagas = np.minimum(vencidas, np.floor(np.clip(saldo, 0, None) / B))
            saldo -= pagas * B
            vencidas -= pagas
            atraso_total[k] += vencidas
            saldo -= np.minimum(gasto_dia, np.clip(saldo, 0, None))
    return np.asarray(candidatos)[atraso_total.argmin(axis=0)]


def prever(c: Carteira, peso_sazonal: float = 0.4) -> Previsao:
    h = MESES_HISTORICO
    ent_hist = c.entradas[:, : h * DIAS].reshape(c.n, h, DIAS)
    sai_hist = c.saidas_fixas[:, : h * DIAS].reshape(c.n, h, DIAS)
    ent_m, sai_m = ent_hist.sum(axis=2), sai_hist.sum(axis=2)

    sobra_prov, desv = _sazonal(ent_m - sai_m, c.meses, peso_sazonal)
    entrada_prov, _ = _sazonal(ent_m, c.meses, peso_sazonal)
    fixo_prov = np.median(sai_m, axis=1)

    def fracao_depois(x):  # (n, h, DIAS) -> (n, DIAS+1)
        resto = x[:, :, ::-1].cumsum(axis=2)[:, :, ::-1]  # soma do dia d até o fim
        total = np.maximum(x.sum(axis=2, keepdims=True), 1e-9)
        f = (resto / total).mean(axis=1)
        return np.concatenate([f, np.zeros((c.n, 1))], axis=1)

    return Previsao(
        sobra_provavel=sobra_prov, sobra_pessimista=sobra_prov - Z_PESSIMISTA * desv,
        entrada_provavel=entrada_prov, fixo_provavel=fixo_prov,
        fracao_entrada_depois=fracao_depois(ent_hist), fracao_fixo_depois=fracao_depois(sai_hist),
        dia_ideal=dia_por_historico(c),
    )
