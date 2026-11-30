"""Otimizador de valores: quanto cobrar em cada mês.

Regras (seção 1.1 da análise de negócio):
1. Total preservado em valor presente, à taxa do contrato (neutro em juros).
2. Piso e teto: cada parcela entre `piso` e `teto` vezes a parcela original.
3. Margem de segurança: a parcela não passa de `margem` vezes a sobra
   prevista no cenário pessimista (quando isso é compatível com o piso).
4. Distribuição proporcional à capacidade de pagamento prevista.
5. Se não há folga suficiente na margem de segurança, a margem é relaxada
   e o contrato é sinalizado para acompanhamento e renegociação: a Tempi
   não resolve insolvência.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Regras:
    piso: float = 0.60
    teto: float = 1.50
    margem: float = 0.75


def valor_presente(pagamentos: np.ndarray, taxa: float) -> float:
    t = np.arange(1, len(pagamentos) + 1)
    return float((pagamentos * (1 + taxa) ** -t).sum())


def _distribuir(parcela, desconto, alvo, peso, piso, teto):
    """Acha valores = clip(lam * peso, piso, teto) com VP igual ao alvo (bisseção em lam)."""
    def vp(lam):
        return float((np.clip(lam * peso, piso, teto) * desconto).sum())

    lo, hi = 0.0, float((teto / peso).max()) * 1.01 + 1e-9
    for _ in range(80):
        mid = (lo + hi) / 2
        if vp(mid) < alvo:
            lo = mid
        else:
            hi = mid
    valores = np.clip(hi * peso, piso, teto)
    return valores * alvo / (valores * desconto).sum()  # ajuste fino (fator ~1)


def planejar_valores(parcela: float, taxa: float, sobra_pessimista: np.ndarray,
                     regras: Regras = Regras()) -> tuple[np.ndarray, bool]:
    """Devolve (valores por parcela, cabe_na_margem).

    `sobra_pessimista` tem um valor por parcela, na ordem dos vencimentos.
    Se o plano não cabe na margem de segurança, a margem é relaxada aos
    poucos (até o teto). O plano ainda concentra a cobrança nos meses
    melhores, mas o contrato é sinalizado (cabe_na_margem=False) para
    acompanhamento e oferta de renegociação.
    """
    k = len(sobra_pessimista)
    desconto = (1 + taxa) ** -np.arange(1, k + 1)
    alvo = parcela * desconto.sum()
    piso = regras.piso * parcela
    teto_max = regras.teto * parcela
    peso = np.clip(sobra_pessimista, 0.05 * parcela, None)

    for margem in (regras.margem, 0.9, 1.0, None):
        if margem is None:
            teto = np.full(k, teto_max)
        else:
            teto = np.minimum(teto_max, np.maximum(piso, margem * sobra_pessimista))
        if (teto * desconto).sum() >= alvo - 1e-9:
            valores = _distribuir(parcela, desconto, alvo, peso, piso, teto)
            return np.clip(valores, piso, teto_max), margem == regras.margem
    raise AssertionError("inalcançável: o teto de 150% sempre cobre o valor presente")
