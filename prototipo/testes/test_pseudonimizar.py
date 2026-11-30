"""A pseudonimização tira nomes e documentos sem mudar o que o modelo vê."""

import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tempi.calendario import Calendario  # noqa: E402
from tempi.fontes import extrato  # noqa: E402
from tempi.fontes.pseudonimizar import Pseudonimizador  # noqa: E402
from test_extrato import TITULAR, extrato_falso  # noqa: E402

CHAVE = bytes(range(32))


class TestPseudonimizar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bruto, cls.hoje = extrato_falso()
        cls.pseudo = Pseudonimizador(CHAVE).download(cls.bruto)

    def test_nao_sobra_dado_pessoal(self):
        texto = json.dumps(self.pseudo, ensure_ascii=False)
        for proibido in ("ACME", "JOAO", "PROPRIETARIO", "ENEL", "AMIGO", "COLEGA", "TITULAR", "LOJA",
                         TITULAR, "12345678000190", "11122233344", "99888777000155"):
            self.assertNotIn(proibido, texto)

    def test_codigos_estaveis_e_com_mesmo_formato(self):
        p = Pseudonimizador(CHAVE)
        self.assertEqual(p.documento("123.456.789-00"), p.documento("12345678900"))
        self.assertEqual(len(p.documento("12345678900")), 11)
        self.assertEqual(len(p.documento("12345678000190")), 14)
        self.assertNotEqual(Pseudonimizador(bytes(32)).documento("12345678900"), p.documento("12345678900"))

    def test_modelo_ve_o_mesmo(self):
        a = extrato.montar([self.bruto], hoje=self.hoje)
        b = extrato.montar([self.pseudo], hoje=self.hoje)
        np.testing.assert_allclose(a.sobra_mensal(), b.sobra_mensal())
        self.assertEqual(a.descricao.shape, b.descricao.shape)
        self.assertEqual(a.bancos_nao_conectados, b.bancos_nao_conectados)
        self.assertEqual(a.fluxo_cartao, b.fluxo_cartao)
        ca, cb = Calendario(a), Calendario(b)
        for m, d in ((4, 0), (6, 12), (7, 25)):
            np.testing.assert_allclose(ca.prever(m, d, np.array([0])), cb.prever(m, d, np.array([0])))


if __name__ == "__main__":
    unittest.main()
