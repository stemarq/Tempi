"""Testa a avaliação do piloto com extratos falsos (sem arquivos reais)."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import avaliar_piloto as ap  # noqa: E402
from test_extrato import extrato_falso  # noqa: E402


class TestAvaliarPiloto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        downloads = {f"PESSOA{chr(65 + s)}": extrato_falso(meses=10, seed=s)[0] for s in range(4)}
        downloads["CURTO"] = extrato_falso(meses=4, seed=9)[0]
        cls.r = ap.avaliar(downloads, {"PESSOAA": "aplicativo", "PESSOAB": "clt"})

    def test_elegibilidade(self):
        p = self.r["pessoas"].set_index("codigo")
        self.assertFalse(p.loc["CURTO", "elegivel"])
        self.assertTrue(p.loc["PESSOAA", "elegivel"])
        self.assertNotIn("CURTO", set(self.r["previsoes"]["codigo"]))

    def test_perfil(self):
        p = self.r["pessoas"].set_index("codigo")
        self.assertTrue(p.loc["PESSOAA", "variavel_declarada"])
        self.assertFalse(p.loc["PESSOAB", "variavel_declarada"])
        self.assertEqual(p.loc["PESSOAC", "perfil"], "não informado")
        self.assertIn("Itaú", p.loc["PESSOAA", "faltam_bancos"])

    def test_recalibracao_deixa_uma_fora(self):
        t = self.r["previsoes"]
        self.assertTrue(t["abaixo_recal"].notna().all())
        # com o k medido em todos, a fração acima de k é ~20% por construção
        self.assertAlmostEqual((t["z"] > self.r["k"]).mean(), 0.2, delta=0.05)

    def test_criterios_sem_veredito_com_poucas_pessoas(self):
        for _, _, v in ap.criterios(self.r):
            self.assertIn("amostra pequena", v)

    def test_grupo_reservado_estavel(self):
        grupos = [ap.grupo(f"COD{i:04d}") for i in range(300)]
        self.assertEqual(grupos, [ap.grupo(f"COD{i:04d}") for i in range(300)])
        self.assertAlmostEqual(grupos.count("reserva") / 300, 1 / 3, delta=0.08)

    def test_erros_normalizados(self):
        t = self.r["previsoes"]
        self.assertTrue(np.isfinite(t[["err_cal", "err_simples"]]).all().all())


if __name__ == "__main__":
    unittest.main()
