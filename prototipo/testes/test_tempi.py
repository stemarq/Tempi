"""Testes das regras do motor. Rodar com:  python -m unittest discover -s testes"""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tempi.dados import DIAS, gerar_carteira  # noqa: E402
from tempi.otimizador import Regras, planejar_valores, valor_presente  # noqa: E402
from tempi.politicas import ParcelaFixa, RevisaoMensal  # noqa: E402
from tempi.previsao import prever  # noqa: E402
from tempi.simulador import simular  # noqa: E402

R = Regras()


class TestOtimizador(unittest.TestCase):
    def test_preserva_valor_presente_e_limites(self):
        rng = np.random.default_rng(0)
        for _ in range(200):
            k = int(rng.choice([6, 10, 12]))
            parcela = rng.uniform(100, 2000)
            sobra = rng.normal(parcela * 1.2, parcela * 0.6, k)
            valores, _ = planejar_valores(parcela, 0.035, sobra, R)
            alvo = valor_presente(np.full(k, parcela), 0.035)
            self.assertAlmostEqual(valor_presente(valores, 0.035), alvo, delta=alvo * 1e-6)
            self.assertTrue((valores >= R.piso * parcela - 1e-6).all())
            self.assertTrue((valores <= R.teto * parcela + 1e-6).all())

    def test_cobra_mais_nos_meses_com_mais_sobra(self):
        sobra = np.array([300, 300, 1500, 1500, 300, 1500], dtype=float)
        valores, _ = planejar_valores(500, 0.035, sobra, R)
        self.assertGreater(valores[2], valores[0])


class TestRevisaoMensal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = gerar_carteira(n=300, seed=1)
        cls.prev = prever(cls.c)

    def test_total_preservado_e_faixa(self):
        c = self.c
        r = simular(c, "tempi", self.prev.dia_ideal, RevisaoMensal(c, self.prev))
        for i in range(c.n):
            k = int(r.n_parcelas[i])
            v = r.valores[i, :k]
            self.assertAlmostEqual(valor_presente(v, c.taxa), c.principal[i], delta=c.principal[i] * 1e-6)
            self.assertTrue((v >= R.piso * c.parcela_base[i] - 1e-6).all(), i)
            self.assertTrue((v <= R.teto * c.parcela_base[i] + 1e-6).all(), i)

    def test_prorrogacao_limitada(self):
        """Prorroga no máximo uma vez, até o limite, e nunca sem a opção ligada."""
        c = self.c
        pol = RevisaoMensal(c, self.prev, prorrogacao_max=3)
        r = simular(c, "tempi", self.prev.dia_ideal, pol)
        extra = r.n_parcelas - c.n_parcelas
        self.assertTrue(((extra >= 0) & (extra <= 3)).all())
        np.testing.assert_array_equal(extra, pol.prorrogado)
        sem = simular(c, "sem", self.prev.dia_ideal, RevisaoMensal(c, self.prev, prorrogacao_max=0))
        np.testing.assert_array_equal(sem.n_parcelas, c.n_parcelas)

    def test_nao_olha_o_futuro(self):
        """Mudar dados depois do dia de decisão não pode mudar o valor decidido."""
        c = self.c
        m = c.mes_inicio_emprestimo + 1
        t = m * DIAS + 10
        quem = np.ones(c.n, dtype=bool)
        saldo = np.full(c.n, 500.0)
        a = RevisaoMensal(c, self.prev).valor(t, m, 0, quem, saldo, saldo)
        original = c.entradas[:, t:].copy()
        try:
            c.entradas[:, t:] *= 3
            pol = RevisaoMensal(c, self.prev)
            pol.sobra_real[:, m:] = -1e6  # também o agregado mensal do mês corrente e do futuro
            b = pol.valor(t, m, 0, quem, saldo, saldo)
        finally:
            c.entradas[:, t:] = original
        np.testing.assert_allclose(a, b)


class TestModeloSobra(unittest.TestCase):
    def test_nao_olha_o_futuro(self):
        """Mudar o que acontece depois do dia observado não muda a previsão do modelo."""
        from tempi.modelo import ModeloSobra
        c = gerar_carteira(n=200, seed=5)
        m, d = c.mes_inicio_emprestimo + 2, 12
        idx = np.arange(c.n)
        a = ModeloSobra(c).prever(m, d, idx)
        c.entradas[:, m * DIAS + d:] *= 3
        c.saidas_fixas[:, m * DIAS + d:] += 500
        b = ModeloSobra(c).prever(m, d, idx)
        np.testing.assert_allclose(a, b)

    def test_pessimista_abaixo_da_central(self):
        from tempi.modelo import ModeloSobra
        c = gerar_carteira(n=200, seed=6)
        central, pess = ModeloSobra(c).prever(c.mes_inicio_emprestimo + 1, 5, np.arange(c.n))
        self.assertTrue((pess <= central + 1e-9).all())


class TestCalendario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempi.calendario import Calendario
        cls.Calendario = Calendario
        cls.c = gerar_carteira(n=150, seed=8)

    def test_nao_olha_o_futuro(self):
        """Mudar transações depois do dia observado (exceto a fatura já fechada) não muda a previsão."""
        from tempi.dados import FL
        c = self.c
        m, d = c.mes_inicio_emprestimo + 2, 12
        idx = np.arange(c.n)
        a = self.Calendario(c).prever(m, d, idx)
        fut_a = self.Calendario(c).prever_futuro(m, np.arange(m, m + 4))
        e = c.eventos
        depois = (e.dia >= m * DIAS + d) & (e.fluxo != FL["fatura_cartao"])
        original = e.valor.copy(), c.gasto_essencial.copy()
        try:
            e.valor[depois] *= 3
            c.gasto_essencial[:, m * DIAS + d:] *= 2
            b = self.Calendario(c).prever(m, d, idx)
            fut_b = self.Calendario(c).prever_futuro(m, np.arange(m, m + 4))
        finally:
            e.valor[:], c.gasto_essencial[:] = original
        np.testing.assert_allclose(a, b)
        np.testing.assert_allclose(fut_a, fut_b)

    def test_reconhece_salario_e_aluguel(self):
        """Num cliente CLT, o salário é mensal e recorrente; a agenda mostra salário e moradia."""
        c = self.c
        cal = self.Calendario(c)
        i = int(np.where((c.perfil == "clt") & ~c.superendividado)[0][0])
        s = cal.estatisticas(c.mes_inicio_emprestimo)
        from tempi.dados import FL
        self.assertGreaterEqual(s["presenca"][i, FL["renda_principal"]], 0.75)
        self.assertEqual(s["n_tipico"][i, FL["moradia"]], 1)
        ag = cal.agenda(i, c.mes_inicio_emprestimo + 1, 0)
        self.assertTrue(ag["fluxo"].str.contains("SALÁRIO").any())
        self.assertTrue(ag["fluxo"].str.contains("ALUGUEL").any())

    def test_fatura_fechada_conhecida(self):
        from tempi.dados import FL, FECHAMENTO_CARTAO
        c = self.c
        cal = self.Calendario(c)
        m = c.mes_inicio_emprestimo + 1
        venc = c.dia_venc_cartao - 1
        idx = np.where(venc - FECHAMENTO_CARTAO >= 0)[0]
        d = int(venc[idx[0]])  # no dia do vencimento, antes de pagar
        k = cal.componentes(m, d, idx[:1])
        self.assertTrue(k["_conhecida"][0])
        self.assertAlmostEqual(k["_esperado"][0, FL["fatura_cartao"]], cal.tot[idx[0], FL["fatura_cartao"], m])


class TestSimulador(unittest.TestCase):
    def test_cliente_com_folga_paga_tudo_em_dia(self):
        c = gerar_carteira(n=100, seed=3)
        c.entradas[:, ::DIAS] += 100_000  # muito dinheiro no 1º dia de cada mês
        r = simular(c, "fixa", c.dia_padrao, ParcelaFixa(c))
        atraso = r.dias_atraso[np.isfinite(r.dias_atraso)]
        self.assertEqual(atraso.max(), 0)
        self.assertAlmostEqual(r.em_aberto.sum(), 0)


if __name__ == "__main__":
    unittest.main()
