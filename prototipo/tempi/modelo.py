"""Modelo de aprendizado de máquina para a sobra do mês.

No dia da decisão, a Tempi já viu parte do mês via Open Finance (o que
entrou e saiu até ontem) e precisa estimar quanto ainda vai sobrar até o
fim do mês. Este módulo treina dois modelos de gradient boosting:
- mediana: a estimativa central do que falta sobrar no mês;
- percentil 20: a estimativa pessimista, usada como margem de segurança.

Treino: só os meses do histórico (antes da contratação), juntando todos os
clientes da carteira. Cada linha é (cliente, mês, dia observado). Os
valores são divididos pela entrada típica do cliente, para que clientes
de rendas diferentes possam ser misturados.

Nada depois do dia da decisão é usado: os atributos olham só os dias já
passados do mês e os meses anteriores completos.
"""

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from .dados import DIAS, MESES_HISTORICO, Carteira

LAGS = 6                       # meses anteriores usados como atributos
DIAS_TREINO = range(0, DIAS, 5)  # dias observados simulados no treino
QUANTIL_PESSIMISTA = 0.2

ATRIBUTOS = [
    "dia_observado", "entrou_ate_hoje", "saiu_ate_hoje", "entrou_vs_tipico", "saiu_vs_tipico",
    "resto_tipico", "sobra_mes_1", "sobra_mes_2", "sobra_mes_3", "media_sobra_6m",
    "desvio_sobra_6m", "tendencia", "mes_do_ano",
]
ATRIBUTOS_CALENDARIO = [
    "cal_resto", "cal_entra_certo", "cal_entra_incerto", "cal_sai_contas", "cal_essencial",
    "cal_desvio", "cal_renda_sumiu", "cal_cartao_conhecido",
]


class ModeloSobra:
    def __init__(self, c: Carteira, seed: int = 0, calendario=None):
        self.c = c
        self.calendario = calendario  # se dado, usa o calendário financeiro como atributos
        self.atributos = ATRIBUTOS + (ATRIBUTOS_CALENDARIO if calendario is not None else [])
        self.ent_d = c.entradas.reshape(c.n, c.meses, DIAS)
        self.sai_d = c.saidas_fixas.reshape(c.n, c.meses, DIAS)
        self.ent_cum = np.concatenate([np.zeros((c.n, c.meses, 1)), self.ent_d.cumsum(axis=2)], axis=2)
        self.sai_cum = np.concatenate([np.zeros((c.n, c.meses, 1)), self.sai_d.cumsum(axis=2)], axis=2)
        self.sobra_m = self.ent_cum[:, :, -1] - self.sai_cum[:, :, -1]
        h = MESES_HISTORICO
        self.escala = np.maximum(np.median(self.ent_cum[:, :h, -1], axis=1), 100.0)

        X, y = [], []
        idx = np.arange(c.n)
        for m in range(3, h):
            for d in DIAS_TREINO:
                X.append(self._atributos(m, d, idx))
                y.append(self._alvo(m, d, idx))
        X, y = np.concatenate(X), np.concatenate(y)
        kw = dict(max_iter=200, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=80,
                  categorical_features=[ATRIBUTOS.index("mes_do_ano")], random_state=seed)
        self.mediana = HistGradientBoostingRegressor(loss="quantile", quantile=0.5, **kw).fit(X, y)
        self.pessimista = HistGradientBoostingRegressor(
            loss="quantile", quantile=QUANTIL_PESSIMISTA, **kw).fit(X, y)
        self.n_treino = len(y)

    def _alvo(self, m, d, idx):
        """Quanto ainda sobra no mês do dia d em diante, em escala do cliente."""
        resto = (self.ent_cum[idx, m, -1] - self.ent_cum[idx, m, d]) - (self.sai_cum[idx, m, -1] - self.sai_cum[idx, m, d])
        return resto / self.escala[idx]

    def _atributos(self, m, d, idx):
        e = self.escala[idx]
        lags = np.arange(max(m - LAGS, 0), m)  # meses completos anteriores
        ent_ate = self.ent_cum[idx, m, d]
        sai_ate = self.sai_cum[idx, m, d]
        ent_tip_ate = self.ent_cum[idx][:, lags, d].mean(axis=1)
        sai_tip_ate = self.sai_cum[idx][:, lags, d].mean(axis=1)
        ent_tip_resto = (self.ent_cum[idx][:, lags, -1] - self.ent_cum[idx][:, lags, d]).mean(axis=1)
        sai_tip_resto = (self.sai_cum[idx][:, lags, -1] - self.sai_cum[idx][:, lags, d]).mean(axis=1)
        sob = self.sobra_m[idx][:, lags]
        mes_ano = (self.c.mes_calendario_0[idx] + m) % 12
        cal = []
        if self.calendario is not None:
            k = self.calendario.componentes(m, d, idx)
            cal = [k["resto"] / e, k["entra_certo"] / e, k["entra_incerto"] / e, k["sai_contas"] / e,
                   k["essencial"] / e, k["desvio"] / e, k["renda_sumiu"], k["cartao_conhecido"]]
        return np.column_stack([
            np.full(len(idx), d / DIAS),
            ent_ate / e,
            sai_ate / e,
            (ent_ate - ent_tip_ate) / e,
            (sai_ate - sai_tip_ate) / e,
            (ent_tip_resto - sai_tip_resto) / e,
            self.sobra_m[idx, m - 1] / e,
            self.sobra_m[idx, m - 2] / e,
            self.sobra_m[idx, m - 3] / e,
            sob.mean(axis=1) / e,
            sob.std(axis=1) / e,
            (sob[:, -3:].mean(axis=1) - sob.mean(axis=1)) / e,
            mes_ano,
            *cal,
        ])

    @property
    def prever_futuro(self):
        """Meses seguintes: vem do calendário, quando há (o modelo prevê só o mês corrente)."""
        if self.calendario is None:
            raise AttributeError("prever_futuro")
        return self.calendario.prever_futuro

    def prever(self, m: int, d: int, idx: np.ndarray):
        """Sobra estimada do mês m inteiro (já visto + previsto), central e pessimista (R$)."""
        idx = np.asarray(idx)
        if len(idx) == 0:
            return np.zeros(0), np.zeros(0)
        X = self._atributos(m, d, idx)
        visto = self.ent_cum[idx, m, d] - self.sai_cum[idx, m, d]
        e = self.escala[idx]
        central = visto + self.mediana.predict(X) * e
        pess = visto + np.minimum(self.pessimista.predict(X), self.mediana.predict(X)) * e
        return central, pess
