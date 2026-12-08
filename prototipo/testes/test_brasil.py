"""Calendário do Brasil (tempi/brasil.py) e o 13º e os dias úteis na previsão (tempi/calendario.py)."""

import sys
import unittest
import unittest.mock
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tempi import brasil  # noqa: E402
from tempi.calendario import Calendario  # noqa: E402
from tempi.dados import gerar_carteira  # noqa: E402


class TestFeriados(unittest.TestCase):
    def test_pascoa(self):
        self.assertEqual(brasil.pascoa(2024), date(2024, 3, 31))
        self.assertEqual(brasil.pascoa(2025), date(2025, 4, 20))
        self.assertEqual(brasil.pascoa(2026), date(2026, 4, 5))

    def test_moveis_de_2026(self):
        f = brasil.feriados(2026)
        for d in (date(2026, 2, 16), date(2026, 2, 17), date(2026, 4, 3), date(2026, 6, 4)):
            self.assertIn(d, f)  # Carnaval, Sexta-feira da Paixão, Corpus Christi

    def test_consciencia_negra_desde_2024(self):
        self.assertNotIn(date(2023, 11, 20), brasil.feriados(2023))
        self.assertIn(date(2024, 11, 20), brasil.feriados(2024))


class TestDiasUteis(unittest.TestCase):
    def test_quinto_dia_util(self):
        # jan/2026: dia 1 é feriado (quinta); úteis: 2, 5, 6, 7, 8
        self.assertEqual(brasil.dia_util_do_mes(2026, 1, 5), date(2026, 1, 8))
        # fev/2026: Carnaval em 16 e 17
        self.assertEqual(brasil.dia_util_do_mes(2026, 2, 11), date(2026, 2, 18))

    def test_pagamento_no_fim_de_semana_vai_para_o_proximo_util(self):
        self.assertEqual(brasil.proximo_dia_util(date(2026, 3, 7)), date(2026, 3, 9))  # sábado -> segunda
        self.assertEqual(brasil.proximo_dia_util(date(2026, 3, 9)), date(2026, 3, 9))

    def test_somar_e_contar(self):
        self.assertEqual(brasil.somar_dias_uteis(date(2026, 4, 2), 1), date(2026, 4, 6))  # pula a Sexta-feira Santa
        self.assertEqual(brasil.dias_uteis_ate(date(2026, 1, 8)), 5)


class TestCalendarioNaPrevisao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = gerar_carteira(n=600, seed=7)
        cls.real = cls.c.mensal(cls.c.entradas) - cls.c.mensal(cls.c.saidas_fixas)

    def _erro_nov_dez(self, cal, sel):
        erros = []
        for m in range(3, 12):  # como no piloto: sem o mesmo mês do ano anterior
            mes = (self.c.mes_calendario_0 + m) % 12
            alvo = np.isin(mes, [brasil.NOVEMBRO, brasil.DEZEMBRO]) & sel
            central, _ = cal.prever(m, 0, np.arange(self.c.n))
            erros += list((np.abs(central - self.real[:, m]) / self.c.renda_base)[alvo])
        return np.median(erros)

    def test_13o_reduz_o_erro_de_quem_e_clt(self):
        clt = self.c.perfil == "clt"
        sem = Calendario(self.c)
        sem.p13 = np.zeros(self.c.n)
        com = Calendario(self.c)
        self.assertLess(self._erro_nov_dez(com, clt), 0.5 * self._erro_nov_dez(sem, clt))

    def test_sem_perfil_nao_preve_13o(self):
        c = gerar_carteira(n=50, seed=3)
        c.perfil = None
        self.assertTrue((Calendario(c).p13 == 0).all())

    def test_outros_perfis_nao_mudam(self):
        outros = self.c.perfil != "clt"
        sem = Calendario(self.c)
        sem.p13 = np.zeros(self.c.n)
        self.assertAlmostEqual(self._erro_nov_dez(Calendario(self.c), outros), self._erro_nov_dez(sem, outros))

    @unittest.mock.patch("tempi.calendario.FOLGA_EM_DIAS_UTEIS", True)
    def test_renda_so_some_depois_de_3_dias_uteis(self):
        cal = Calendario(gerar_carteira(n=5, seed=1))
        cal.inicio = date(2026, 1, 1)  # mês 1 = fevereiro de 2026, com Carnaval em 16 e 17
        lim = cal._limite_sumiu(1)
        self.assertEqual(lim[12], 19)  # costume dia 13 (sexta): pula o Carnaval; 18, 19, 20 -> dia 20, índice 19
        self.assertEqual(lim[4], 9)    # costume dia 5 (quinta): 6, 9, 10 -> dia 10, índice 9
        cal.inicio = None              # carteira sintética: 3 dias corridos, como antes
        cal._limites.clear()
        self.assertEqual(cal._limite_sumiu(1)[12], 15)


if __name__ == "__main__":
    unittest.main()
