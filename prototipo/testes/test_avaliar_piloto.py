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

    def test_c4_no_relatorio(self):
        a = self.r["apertos"]
        self.assertEqual(set(a["codigo"]), {"PESSOAA", "PESSOAB", "PESSOAC", "PESSOAD"})  # sem o CURTO
        nomes = [n for n, _, _ in ap.criterios(self.r)]
        self.assertTrue(any(n.startswith("C4") for n in nomes))
        # o primeiro aperto exige meses limpos antes
        self.assertFalse((a["primeiro"] & ~a["limpos_antes"]).any())


def _tx(data, valor, tipo, categoria=""):
    return {"date": f"{data}T12:00:00.000Z", "amount": valor, "type": tipo, "category": categoria, "status": "POSTED"}


class TestApertos(unittest.TestCase):
    def dados(self, pago):
        return {"contas": [{"id": "b", "type": "BANK"}, {"id": "c", "type": "CREDIT"}],
                "transacoes": {
                    "b": [_tx("2026-03-10", -12.5, "DEBIT", "Interests charged"),
                          _tx("2026-05-02", -3.0, "DEBIT", "Tax on financial operations")],  # IOF sozinho não conta
                    "c": [_tx("2026-06-09", pago, "CREDIT")]},
                "faturas": {"c": [{"dueDate": "2026-06-10", "totalAmount": 1000.0, "minimumPaymentAmount": 150.0}]}}

    def test_juros_e_fatura_perto_do_minimo(self):
        self.assertEqual(ap.meses_aperto(self.dados(pago=150.0)), {"2026-03", "2026-06"})
        self.assertEqual(ap.meses_aperto(self.dados(pago=1000.0)), {"2026-03"})

    def test_fatura_sem_pagamento_achado_nao_conta(self):
        d = self.dados(pago=150.0)
        d["transacoes"]["c"] = []
        self.assertEqual(ap.meses_aperto(d), {"2026-03"})

    def test_alarme_deixa_uma_fora(self):
        import pandas as pd
        a = pd.DataFrame({"codigo": ["A"] * 4 + ["B"] * 4, "aperto": [False, False, False, True] * 2,
                          "risco": [0.0, 0.1, 0.2, 0.9, 0.0, 0.1, 0.2, 0.5]})
        a = ap.alarmes(a)
        # o corte de A vem só dos meses sem aperto de B (75º percentil de 0; 0,1; 0,2 = 0,15)
        self.assertEqual(list(a.loc[a["codigo"] == "A", "alarme"]), [False, False, True, True])
        self.assertEqual(ap.auc([0.1, 0.9], [False, True]), 1.0)


if __name__ == "__main__":
    unittest.main()
