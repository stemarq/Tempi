"""Políticas de cobrança: quanto cobrar em cada parcela.

O simulador pergunta o valor da parcela do mês no "dia de decisão" de
cada cliente (o aviso de cobrança). A política só pode usar:
- os dados dos dias anteriores ao dia de decisão;
- o saldo atual da conta e o saldo no início do mês;
que é o que o credor enxerga via Open Finance.
"""

import numpy as np

from .dados import DIAS, PRAZO_EXTRA_MAX, Carteira
from .otimizador import Regras, planejar_valores
from .previsao import Z_PESSIMISTA, Previsao


def fator_anuidade(taxa: float, k) -> np.ndarray:
    k = np.asarray(k, dtype=float)
    return np.where(k > 0, (1 - (1 + taxa) ** -np.maximum(k, 0)) / taxa, 0.0)


class Politica:
    nome = "base"
    prazo_extra_max = 0  # meses que a política pode acrescentar ao prazo (prorrogação)
    n_parcelas = None    # (n,) prazo atual de cada contrato, se a política puder mudá-lo

    def dia_decisao(self, dia_venc: np.ndarray) -> np.ndarray:
        """Dia do mês (1..30) em que o valor é decidido e avisado ao cliente."""
        return np.ones_like(dia_venc)

    def valor(self, t: int, m: int, j: int, quem: np.ndarray,
              saldo: np.ndarray, saldo_inicio_mes: np.ndarray) -> np.ndarray:
        """Valor da parcela j, que vence no mês m. Só as posições `quem` são usadas."""
        raise NotImplementedError


class ParcelaFixa(Politica):
    nome = "fixa"

    def __init__(self, c: Carteira):
        self.c = c

    def valor(self, t, m, j, quem, saldo, saldo_inicio_mes):
        return self.c.parcela_base.copy()


class PlanoNaContratacao(Politica):
    """Cronograma de valores definido uma vez, na contratação, a partir da previsão."""
    nome = "plano"

    def __init__(self, c: Carteira, prev: Previsao, regras: Regras = Regras()):
        kmax = int(c.n_parcelas.max())
        self.valores = np.zeros((c.n, kmax))
        self.cabe_na_margem = np.zeros(c.n, dtype=bool)
        for i in range(c.n):
            k = int(c.n_parcelas[i])
            meses = c.mes_inicio_emprestimo + 1 + np.arange(k)
            self.valores[i, :k], self.cabe_na_margem[i] = planejar_valores(
                c.parcela_base[i], c.taxa, prev.sobra_pessimista[i, meses], regras)

    def valor(self, t, m, j, quem, saldo, saldo_inicio_mes):
        return self.valores[:, j]


class RevisaoMensal(Politica):
    """Revê o valor todo mês, `aviso` dias antes do vencimento.

    1. Estima a sobra do mês: o que já entrou e saiu no mês (visto via
       Open Finance) mais o que ainda deve entrar e sair, pela previsão
       sazonal corrigida pelo resultado do mês anterior.
    2. Desconta o cheque especial do início do mês, se houver.
    1. Previsão móvel: corrige o nível esperado pela diferença entre a sobra
       real e a prevista nos últimos `janela` meses.
    2. Estima a sobra do mês com o que já foi visto mais o que falta.
    3. Capacidade pessimista: desconta a incerteza do que ainda não foi visto.
    4. Parte da parcela neutra (anuidade do saldo devedor) e soma `repasse`
       da diferença entre a capacidade estimada e a esperada, sem passar de
       `margem` da capacidade pessimista, dentro do piso e do teto.
       Com `antecipar=True`, cobra o máximo que cabe na margem (antecipa).
    5. Só alivia se a sobra esperada para os meses restantes der folga para
       recuperar; senão mantém a parcela neutra e sinaliza para renegociação.
    6. Garante que o saldo devedor restante caiba em parcelas dentro da
       faixa até o fim do prazo (total preservado em valor presente).
    """
    nome = "revisao"

    def __init__(self, c: Carteira, prev: Previsao, regras: Regras = Regras(),
                 aviso: int = 3, margem: float = 0.85, persistencia: float = 0.7,
                 antecipar: bool = False, alivio_condicional: bool = True, folga_minima: float = 1.15,
                 janela: int = 3, repasse: float = 0.5, modelo=None, prorrogacao_max: int = 3,
                 meses_aperto: int = 2):
        self.c, self.prev, self.r = c, prev, regras
        # Prorrogação: alonga o prazo em até `prorrogacao_max` meses, uma única vez
        # por contrato e só quando o cliente não paga nem o piso e não há folga à frente.
        if not 0 <= prorrogacao_max <= PRAZO_EXTRA_MAX:
            raise ValueError(f"prorrogacao_max deve estar entre 0 e {PRAZO_EXTRA_MAX}")
        self.prazo_extra_max = self.prorrogacao_max = prorrogacao_max
        self.n_parcelas = c.n_parcelas.copy()
        self.prorrogado = np.zeros(c.n, dtype=int)  # meses acrescentados a cada contrato
        self.meses_aperto = meses_aperto  # meses seguidos de aperto antes de prorrogar
        self.aperto_seguido = np.zeros(c.n, dtype=int)
        self.modelo = modelo      # estimador da sobra do mês (Calendario, ModeloSobra) ou None: regra estatística
        self._cache_futuro = {}
        self.janela = janela      # meses recentes usados na previsão móvel
        self.repasse = repasse    # fração da diferença (capacidade - esperado) repassada à parcela
        self.sobra_real = c.mensal(c.entradas) - c.mensal(c.saidas_fixas)  # só meses < m são lidos
        self.antecipar = antecipar  # True: cobra o máximo que cabe (antecipa a dívida)
        self.alivio_condicional, self.folga_minima = alivio_condicional, folga_minima
        self.sinalizado = np.zeros(c.n, dtype=bool)  # aperto sem folga: oferecer renegociação
        kmax = int(c.n_parcelas.max()) + prorrogacao_max
        self.capacidade_na_decisao = np.full((c.n, kmax), np.nan)  # o que o sistema estimou
        self.aviso, self.margem, self.rho = aviso, margem, persistencia
        self.saldo_devedor = c.principal.astype(float).copy()

    def dia_decisao(self, dia_venc):
        return np.maximum(1, dia_venc - self.aviso)

    # Previsão dos meses inteiros: pelo calendário financeiro, se o estimador
    # tiver um; senão pela previsão estatística corrigida pela previsão móvel.
    def _futuro(self, m, alvos):
        futuro = getattr(self.modelo, "prever_futuro", None)
        if futuro is None:
            return None
        if m not in self._cache_futuro:
            self._cache_futuro = {m: futuro(m, np.arange(m, self.c.meses))}
        return self._cache_futuro[m][:, np.asarray(alvos) - m]

    def _esperado_mes(self, m, ajuste):
        f = self._futuro(m, [m])
        return self.prev.sobra_provavel[:, m] + ajuste if f is None else f[:, 0]

    def _sobra_futura(self, m, futuros, ajuste):
        f = self._futuro(m, futuros)
        return self.prev.sobra_provavel[:, futuros] + ajuste[:, None] if f is None else f

    def valor(self, t, m, j, quem, saldo, saldo_inicio_mes):
        c, r, p, taxa = self.c, self.r, self.prev, self.c.taxa
        B = c.parcela_base
        d = t - m * DIAS  # dias do mês já observados (0..29)

        # 1. Previsão móvel: quanto a sobra real dos últimos meses ficou acima
        #    ou abaixo do previsto. Uma queda que persiste muda o nível esperado
        #    deste mês e dos próximos (e não só metade do último mês).
        recentes = np.arange(max(m - self.janela, 0), m)
        desvio_nivel = (self.sobra_real[:, recentes] - p.sobra_provavel[:, recentes]).mean(axis=1)
        ajuste = self.rho * desvio_nivel

        # 2. Sobra estimada do mês: o que já entrou e saiu (visto via Open
        #    Finance) mais o que ainda deve entrar e sair, pela previsão ajustada.
        ja_entrou = c.entradas[:, m * DIAS:t].sum(axis=1)
        ja_saiu = c.saidas_fixas[:, m * DIAS:t].sum(axis=1)
        entrada_mes = np.clip(p.entrada_provavel[:, m] + ajuste, 0, None)
        falta_entrar = entrada_mes * p.fracao_entrada_depois[:, d]
        falta_sair = p.fixo_provavel * p.fracao_fixo_depois[:, d]
        sobra_mes = ja_entrou - ja_saiu + falta_entrar - falta_sair

        # 3. Capacidade do mês, descontando o cheque especial do início do mês.
        #    A versão pessimista desconta a incerteza do que ainda não foi visto:
        #    se quase nada do mês entrou, a margem de segurança fica mais rígida.
        desvio = (p.sobra_provavel[:, m] - p.sobra_pessimista[:, m]) / Z_PESSIMISTA
        sobra_pess = sobra_mes - Z_PESSIMISTA * desvio * p.fracao_entrada_depois[:, d]
        if self.modelo is not None:
            # Modelo de aprendizado de máquina: estimativa central e pessimista
            # (percentil 20) da sobra do mês, a partir do que já foi visto.
            idx = np.where(quem)[0]
            sobra_mes, sobra_pess = sobra_mes.copy(), sobra_pess.copy()
            sobra_mes[idx], sobra_pess[idx] = self.modelo.prever(m, d, idx)
        capacidade = sobra_mes + np.minimum(saldo_inicio_mes, 0)
        cap_pessimista = sobra_pess + np.minimum(saldo_inicio_mes, 0)

        # 4. Valor desejado: a parcela neutra (anuidade do saldo devedor) mais
        #    metade da diferença entre a capacidade estimada e a esperada.
        #    Mês melhor que o esperado: cobra mais; pior: cobra menos.
        k_rest = self.n_parcelas - j  # incluindo a deste mês
        devedor = self.saldo_devedor * (1 + taxa)
        neutra = devedor / np.maximum(fator_anuidade(taxa, np.maximum(k_rest, 1)), 1e-9)
        if self.antecipar:
            x = self.margem * cap_pessimista
        else:
            x = neutra + self.repasse * (capacidade - self._esperado_mes(m, ajuste))
        # Regra assimétrica, na dúvida fica a parcela neutra:
        # - cobrar MENOS só com evidência de aperto (capacidade central);
        x = np.minimum(x, np.maximum(r.piso * B, self.margem * capacidade))
        # - cobrar MAIS só com folga confirmada (capacidade pessimista).
        x = np.where(x > neutra, np.minimum(x, np.maximum(neutra, self.margem * cap_pessimista)), x)

        # 5. Alívio só para aperto temporário: se a sobra esperada para os meses
        #    restantes (já com o ajuste da previsão móvel) não dá folga para
        #    recuperar, aliviar só empurraria a dívida para o fim. Nesse caso a
        #    parcela fica neutra e o contrato é sinalizado para renegociação.
        if self.alivio_condicional:
            kmax = int(self.n_parcelas.max()) + self.prorrogacao_max
            futuros = np.minimum(m + 1 + np.arange(kmax), c.meses - 1)
            sobra_futura = self._sobra_futura(m, futuros, ajuste)
            cum = np.concatenate([np.zeros((c.n, 1)), sobra_futura.cumsum(axis=1)], axis=1)

            def folga_media(k):  # sobra média esperada nas k-1 parcelas seguintes
                return cum[np.arange(c.n), np.clip(k - 1, 0, kmax)] / np.maximum(k - 1, 1)

            sem_folga = (folga_media(k_rest) < self.folga_minima * neutra) & (k_rest > 1)
            aperto = quem & sem_folga & (capacidade < r.piso * B)  # não paga nem o piso
            self.aperto_seguido = np.where(quem, np.where(aperto, self.aperto_seguido + 1, 0), self.aperto_seguido)

            # 5a. Prorrogação (pouca flexibilidade): uma vez por contrato, no
            #     máximo `prorrogacao_max` meses, só depois de `meses_aperto` meses
            #     seguidos sem pagar nem o piso e sem folga à frente. Escolhe o
            #     menor acréscimo que faz a parcela neutra caber na folga futura.
            pode = (aperto & (self.aperto_seguido >= self.meses_aperto)
                    & (self.prorrogado == 0) & (self.prorrogacao_max > 0))
            if pode.any():
                ext = np.zeros(c.n, dtype=int)      # menor acréscimo que resolve
                maior_viavel = np.zeros(c.n, dtype=int)
                for e in range(1, self.prorrogacao_max + 1):
                    neutra_e = devedor / np.maximum(fator_anuidade(taxa, np.maximum(k_rest + e, 1)), 1e-9)
                    # Prazo longo demais faria a parcela cair abaixo do piso.
                    # (esta parcela e as k+e-1 seguintes, todas no piso, não podem passar do devido)
                    viavel = devedor >= r.piso * B * (1 + fator_anuidade(taxa, np.maximum(k_rest + e - 1, 0)))
                    maior_viavel = np.where(pode & viavel, e, maior_viavel)
                    cabe = folga_media(k_rest + e) >= self.folga_minima * neutra_e
                    ext = np.where(pode & (ext == 0) & cabe & viavel, e, ext)
                ext = np.where(pode & (ext == 0), maior_viavel, ext)
                self.prorrogado += ext
                self.n_parcelas = self.n_parcelas + ext
                k_rest = k_rest + ext
                neutra = devedor / np.maximum(fator_anuidade(taxa, np.maximum(k_rest, 1)), 1e-9)
                sem_folga = (folga_media(k_rest) < self.folga_minima * neutra) & (k_rest > 1)
                x = np.where(ext > 0, np.minimum(x, neutra), x)

            x = np.where(sem_folga & (x < neutra), neutra, x)
            # Sinaliza para renegociação quem segue sem folga mesmo depois de usar
            # a prorrogação (ou quando a prorrogação está desligada).
            ja_usou = (self.prorrogado > 0) | (self.prorrogacao_max == 0)
            self.sinalizado |= aperto & ja_usou & sem_folga
        x = np.clip(x, r.piso * B, r.teto * B)

        # 6. Viabilidade do saldo devedor restante.
        a = fator_anuidade(taxa, k_rest - 1)
        x = np.clip(x, devedor - r.teto * B * a, devedor - r.piso * B * a)
        x = np.where(k_rest <= 1, devedor, x)  # a última parcela quita o contrato

        self.saldo_devedor = np.where(quem, devedor - x, self.saldo_devedor)
        self.capacidade_na_decisao[quem, j] = capacidade[quem]
        return x
