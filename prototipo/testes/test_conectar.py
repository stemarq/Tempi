"""Testa o servidor da página de conexão com a Pluggy simulada (sem rede e sem dados reais)."""

import json
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
import urllib.error
import urllib.request
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import conectar  # noqa: E402

try:
    import cryptography  # noqa: F401
    import jwt  # noqa: F401
    TEM_JWT = True
except ImportError:
    TEM_JWT = False

ITEM = "12345678-1234-1234-1234-123456789abc"
CONSENT = {"termo": True, "uso": True, "ia": False, "perfil": "aplicativo"}


class PluggyFalsa:
    def __init__(self):
        self.tokens, self.clientes, self.apagados = [], {}, []
        self.versoes, self.of_falha = {}, False

    def connect_token(self, cliente, oauth_redirect=None, webhook=None):
        self.tokens.append({"cliente": cliente, "oauth_redirect": oauth_redirect, "webhook": webhook})
        return "token-falso"

    def apagar_item(self, item_id):
        self.apagados.append(item_id)
        return True

    def conectores_open_finance(self):
        if self.of_falha:
            raise RuntimeError("Pluggy fora do ar")
        return [601, 612, 823]

    def item(self, item_id):
        return {"id": item_id, "clientUserId": self.clientes.get(item_id), "connector": {"name": "Banco Teste"},
                "updatedAt": self.versoes.get(item_id, "2026-12-03T14:58:24Z"), "status": "OUTDATED"}


def processar_falso(cli, item_id, opcoes, pasta, sandbox, limite_s=600, codigo=None):
    time.sleep(0.05)
    return {"codigo": "BCDFGHJK", "contas": 1, "meses": 12, "transacoes": 100, "faltam": ["Itaú"], "parte_faltam": {"Itaú": 0.46}}


class Base(unittest.TestCase):
    publico = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._antigos = (conectar.CONVITES, conectar.PASTA, conectar.processar)
        conectar.PASTA = Path(self.tmp.name)
        conectar.CONVITES = conectar.PASTA / "convites.json"
        conectar.processar = processar_falso
        self.srv = conectar.Servidor(sandbox=True, publico=self.publico)
        self.srv._api = self.api = PluggyFalsa()
        conectar.Handler.servidor = self.srv
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(conectar.Handler, directory=str(conectar.PAGINA)))
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        conectar.CONVITES, conectar.PASTA, conectar.processar = self._antigos
        self.tmp.cleanup()

    def post(self, caminho, corpo):
        req = urllib.request.Request(self.url + caminho, json.dumps(corpo).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def estado(self, c):
        with urllib.request.urlopen(f"{self.url}/api/estado?c={c}") as r:
            return json.loads(r.read())

    def esperar_ok(self, c):
        for _ in range(100):
            s = self.estado(c)
            if s["bancos"] and all(b["estado"] != "processando" for b in s["bancos"]):
                return s
            time.sleep(0.02)
        self.fail("a coleta não terminou")


class TestLocal(Base):
    def test_sessao_local_e_coleta(self):
        _, s = self.post("/api/sessao", {})
        c = s["c"]
        st, r = self.post("/api/token", {"c": c, "termo": True})
        self.assertEqual(st, 400)  # sem consentimento completo
        st, r = self.post("/api/token", dict(CONSENT, c=c))
        self.assertEqual(st, 200)
        self.assertIsNone(self.api.tokens[-1]["oauth_redirect"])  # sem endereço público, sem retorno do banco
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})  # repetido: sem efeito
        s = self.esperar_ok(c)
        self.assertEqual(s["bancos"], [{"nome": "Nubank", "estado": "ok"}])
        self.assertEqual(s["codigo"], "BCDFGHJK")
        self.assertEqual(s["faltam"], ["Itaú"])
        self.assertEqual(s["parte_faltam"], 0.46)

    def test_sair_no_modo_presencial(self):
        _, s = self.post("/api/sessao", {})
        c = s["c"]
        self.post("/api/token", dict(CONSENT, c=c))
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.esperar_ok(c)
        st, r = self.post("/api/sair", {"c": c})
        self.assertEqual((st, r["conexoes"]), (200, 1))
        self.assertEqual(self.post("/api/token", dict(CONSENT, c=c))[0], 403)

    def test_item_invalido_e_sessao_desconhecida(self):
        _, s = self.post("/api/sessao", {})
        self.assertEqual(self.post("/api/item", {"c": s["c"], "item_id": "../x"})[0], 400)
        self.assertEqual(self.post("/api/token", dict(CONSENT, c="naoexiste-naoexiste"))[0], 403)


class TestEsperarItem(unittest.TestCase):
    """A Pluggy de verdade: enquanto a pessoa autoriza no app do banco, o item fica em WAITING_USER_INPUT."""

    def _pluggy(self, sequencia):
        p = conectar.pluggy.Pluggy("id", "segredo")
        estados = iter(sequencia)
        p.item = lambda item_id: next(estados)
        p._req = lambda *a, **k: self.fail("não deveria mandar MFA no Open Finance de verdade")
        return p

    def test_espera_a_autorizacao_no_banco(self):
        p = self._pluggy([{"status": "WAITING_USER_INPUT"}, {"status": "UPDATING"},
                          {"status": "UPDATED", "executionStatus": "SUCCESS"}])
        with unittest.mock.patch.object(conectar.pluggy.time, "sleep", lambda s: None):
            self.assertEqual(p.esperar_item(ITEM)["status"], "UPDATED")

    def test_tempo_esgotado_no_banco_e_erro(self):
        p = self._pluggy([{"status": "OUTDATED", "executionStatus": "USER_INPUT_TIMEOUT"}])
        with self.assertRaises(RuntimeError):
            p.esperar_item(ITEM)


class TestPublico(Base):
    publico = "https://piloto.exemplo.dev"

    def test_webhook_responde_a_conferencia(self):
        with urllib.request.urlopen(self.url + "/api/webhook") as r:
            self.assertEqual(r.status, 200)
        req = urllib.request.Request(self.url + "/api/webhook", method="HEAD")
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.status, 200)

    def test_link_no_caminho_abre_a_pagina(self):
        c = conectar.criar_convites(1)[0]
        with urllib.request.urlopen(f"{self.url}/c/{c}") as r:
            html = r.read().decode()
        self.assertEqual(r.status, 200)
        self.assertIn('src="/app.js"', html)  # caminhos absolutos: funcionam dentro de /c/
        self.assertIn('href="/termo.html"', html)

    def test_sem_convite_nao_entra(self):
        self.assertEqual(self.post("/api/sessao", {})[0], 403)
        self.assertEqual(self.post("/api/sessao", {"c": "inventado-inventado"})[0], 403)

    def test_convite_retorno_do_banco_e_webhook(self):
        c = conectar.criar_convites(1)[0]
        st, s = self.post("/api/sessao", {"c": c})
        self.assertEqual(st, 200)
        self.post("/api/token", dict(CONSENT, c=c))
        tok = self.api.tokens[-1]
        self.assertEqual(tok["oauth_redirect"], f"{self.publico}/c/{c}")
        self.assertEqual(tok["webhook"], f"{self.publico}/api/webhook")
        self.assertNotIn(c, tok["cliente"])  # a Pluggy recebe um resumo, não o convite
        # o servidor reiniciou enquanto a pessoa estava no app do banco
        self.srv.sessoes.clear()
        # a Pluggy avisa pelo webhook: o servidor acha a sessão pelo clientUserId e lembra o consentimento
        self.api.clientes[ITEM] = tok["cliente"]
        self.post("/api/webhook", {"event": "item/created", "itemId": ITEM})
        s = self.esperar_ok(c)
        self.assertEqual(s["bancos"], [{"nome": "Banco Teste", "estado": "ok"}])
        # voltando com o link, a mesma sessão aparece, já com consentimento
        self.assertTrue(self.post("/api/sessao", {"c": c})[1]["consentiu"])
        self.assertEqual(self.post("/api/token", {"c": c})[0], 200)

    def test_mostra_o_motivo_do_erro(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        def negado(*a, **k):
            raise conectar.pluggy.ErroColeta("LOGIN_ERROR", "USER_AUTHORIZATION_NOT_GRANTED")
        conectar.processar = negado
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Itaú"})
        b = self.esperar_ok(c)["bancos"][0]
        self.assertEqual(b["estado"], "erro")
        self.assertIn("aprove todas as permissões", b["motivo"])

    def test_tenta_de_novo_depois_de_erro(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        falhas = [True]
        def processar_instavel(*a, **k):
            if falhas.pop() if falhas else False:
                raise RuntimeError("item ainda não estava pronto")
            return processar_falso(*a, **k)
        conectar.processar = processar_instavel
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Itaú"})
        self.assertEqual(self.esperar_ok(c)["bancos"][0]["estado"], "erro")
        self.post("/api/webhook", {"event": "item/updated", "itemId": ITEM})  # a Pluggy avisa de novo
        self.api.clientes[ITEM] = conectar.id_cliente(c)
        self.api.versoes[ITEM] = "2026-12-03T15:10:00Z"  # a pessoa terminou no banco: o item mudou
        self.post("/api/webhook", {"event": "item/updated", "itemId": ITEM})
        for _ in range(100):
            if self.estado(c)["bancos"][0]["estado"] == "ok":
                break
            time.sleep(0.02)
        self.assertEqual(self.estado(c)["bancos"], [{"nome": "Itaú", "estado": "ok"}])

    def test_retoma_depois_de_reiniciar(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Itaú"})
        self.esperar_ok(c)
        outro = "87654321-4321-4321-4321-cba987654321"
        dados = json.loads(conectar.CONVITES.read_text())
        dados[c]["itens"].append(outro)  # um banco que ficou pela metade quando o servidor caiu
        conectar.CONVITES.write_text(json.dumps(dados))
        self.srv.sessoes.clear()
        s = self.esperar_ok(c)  # ao reabrir o link, o servidor retoma sozinho
        self.assertEqual(s["bancos"], [{"nome": "Itaú", "estado": "ok"}, {"nome": "Banco Teste", "estado": "ok"}])

    def test_nao_perde_banco_de_sessao_anterior(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        antigo = "11111111-1111-1111-1111-111111111111"
        dados = json.loads(conectar.CONVITES.read_text())
        dados[c]["itens"] = [antigo]  # de uma sessão de antes do reinício
        conectar.CONVITES.write_text(json.dumps(dados))
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Itaú"})
        self.esperar_ok(c)
        self.assertEqual(json.loads(conectar.CONVITES.read_text())[c]["itens"], [antigo, ITEM])

    def test_pessoa_sai_e_apaga_pelo_link(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Itaú"})
        self.esperar_ok(c)
        (conectar.PASTA / "participante_BCDFGHJK.json").write_text("{}")
        st, r = self.post("/api/sair", {"c": c})
        self.assertEqual((st, r["ok"], r["conexoes"]), (200, True, 1))
        self.assertEqual(self.api.apagados, [ITEM])
        self.assertFalse((conectar.PASTA / "participante_BCDFGHJK.json").exists())
        self.assertIn("participante", (conectar.PASTA / "exclusoes.csv").read_text().splitlines()[-1])
        self.assertIn("excluido", json.loads(conectar.CONVITES.read_text())[c])
        self.assertEqual(self.post("/api/sessao", {"c": c})[0], 403)   # o link morre
        self.assertEqual(self.post("/api/sair", {"c": c})[0], 403)     # e não apaga duas vezes

    def test_conexao_esquecida_de_quem_saiu_e_apagada(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        self.post("/api/sair", {"c": c})
        esquecida = "22222222-2222-2222-2222-222222222222"  # o servidor nunca soube dela
        self.api.clientes[esquecida] = conectar.id_cliente(c)
        self.post("/api/webhook", {"event": "item/updated", "itemId": esquecida})
        registro = conectar.PASTA / "exclusoes.csv"
        for _ in range(100):
            if esquecida in self.api.apagados and "aviso-pluggy" in registro.read_text():
                break
            time.sleep(0.02)
        self.assertIn(esquecida, self.api.apagados)
        self.assertIn("aviso-pluggy", (conectar.PASTA / "exclusoes.csv").read_text())

    def test_aviso_repetido_nao_tenta_de_novo_sem_mudanca(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        chamadas = []
        def processar_falha(*a, **k):
            chamadas.append(1)
            if len(chamadas) == 1:
                raise conectar.pluggy.ErroColeta("OUTDATED", "USER_INPUT_TIMEOUT")
            return processar_falso(*a, **k)
        conectar.processar = processar_falha
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Inter"})
        self.assertEqual(self.esperar_ok(c)["bancos"][0]["estado"], "erro")
        for _ in range(5):  # o widget repete eventos do mesmo banco
            self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Inter"})
        time.sleep(0.2)
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(self.estado(c)["bancos"][0]["estado"], "erro")
        self.api.versoes[ITEM] = "2026-12-03T15:20:00Z"  # agora a Pluggy mudou o item
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Inter"})
        for _ in range(100):
            if self.estado(c)["bancos"][0]["estado"] == "ok":
                break
            time.sleep(0.02)
        self.assertEqual(self.estado(c)["bancos"][0]["estado"], "ok")
        self.assertEqual(len(chamadas), 2)

    def test_token_so_com_bancos_open_finance(self):
        self.srv.sandbox = False
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        st, r = self.post("/api/token", dict(CONSENT, c=c))
        self.assertEqual(st, 200)
        self.assertEqual(r["conectores"], [601, 612, 823])
        self.api.of_falha = True  # guardada por 6 h: a Pluggy fora do ar não muda a lista já lida
        self.assertEqual(self.post("/api/token", dict(CONSENT, c=c))[1]["conectores"], [601, 612, 823])
        self.srv._conectores = None  # sem lista, não abre o widget com todos os bancos
        st, r = self.post("/api/token", dict(CONSENT, c=c))
        self.assertEqual(st, 502)
        self.assertNotIn("token", r)

    def test_sandbox_sem_filtro_de_bancos(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.assertIsNone(self.post("/api/token", dict(CONSENT, c=c))[1]["conectores"])

    def test_convite_vencido(self):
        c = conectar.criar_convites(1)[0]
        dados = json.loads(conectar.CONVITES.read_text())
        dados[c]["expira"] = "2020-01-01T00:00:00"
        conectar.CONVITES.write_text(json.dumps(dados))
        self.assertEqual(self.post("/api/sessao", {"c": c})[0], 403)


class TestPainel(Base):
    publico = "https://piloto.exemplo.dev"

    def setUp(self):
        super().setUp()
        conectar.PainelHandler.servidor = self.srv
        self.painel = ThreadingHTTPServer(("127.0.0.1", 0), partial(conectar.PainelHandler, directory=str(conectar.PAINEL)))
        self.url_painel = f"http://127.0.0.1:{self.painel.server_address[1]}"
        threading.Thread(target=self.painel.serve_forever, daemon=True).start()

    def tearDown(self):
        self.painel.shutdown()
        self.painel.server_close()
        super().tearDown()

    def admin(self, caminho, corpo=None, rede=True, origem=None):
        h = {"Content-Type": "application/json"}
        if rede:
            h["Tailscale-User-Login"] = "responsavel@exemplo.dev"
        if origem:
            h["Origin"] = origem
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(self.url_painel + caminho, dados, h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read()) if caminho.startswith("/api/") else r.read()
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def situacao(self, c):
        return {x["c"]: x for x in self.admin("/api/convites")[1]["convites"]}[c]

    def test_fora_da_rede_nao_abre(self):
        self.assertEqual(self.admin("/", rede=False)[0], 403)
        self.assertEqual(self.admin("/api/convites", rede=False)[0], 403)
        self.assertEqual(self.admin("/api/convites", {"n": 1}, rede=False)[0], 403)

    def test_outra_origem_nao_cria(self):
        self.assertEqual(self.admin("/api/convites", {"n": 1}, origem="https://malicioso.exemplo")[0], 403)

    def test_pagina_abre(self):
        st, html = self.admin("/")
        self.assertEqual(st, 200)
        self.assertIn(b"Painel do piloto", html)

    def test_ciclo_do_convite(self):
        st, r = self.admin("/api/convites", {"n": 1, "rotulo": "A.S."})
        self.assertEqual(st, 200)
        c = r["criados"][0]
        x = self.situacao(c)
        self.assertEqual((x["situacao"], x["rotulo"], x["link"]), ("novo", "A.S.", f"{self.publico}/c/{c}"))
        self.post("/api/sessao", {"c": c})
        self.assertEqual(self.situacao(c)["situacao"], "abriu")
        self.post("/api/token", dict(CONSENT, c=c))
        self.assertEqual(self.situacao(c)["situacao"], "consentiu")
        opcoes = json.loads(conectar.CONVITES.read_text())[c]["opcoes"]
        self.assertEqual(opcoes["termo"], conectar.TERMO_VERSAO)  # fica registrado qual termo a pessoa aceitou
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.esperar_ok(c)
        x = self.situacao(c)
        self.assertEqual((x["situacao"], x["codigo"], x["bancos"]), ("concluido", "BCDFGHJK", ["Nubank"]))
        # depois de reiniciar, o painel continua sabendo
        self.srv.sessoes.clear()
        self.assertEqual(self.situacao(c)["situacao"], "concluido")

    def test_varios_com_rotulo_e_cancelar(self):
        _, r = self.admin("/api/convites", {"n": 3, "rotulo": "Grupo"})
        self.assertEqual(len(r["criados"]), 3)
        self.assertEqual(sorted(self.situacao(c)["rotulo"] for c in r["criados"]), ["Grupo 1", "Grupo 2", "Grupo 3"])
        c = r["criados"][0]
        self.post("/api/sessao", {"c": c})
        self.assertEqual(self.admin("/api/cancelar", {"c": c})[0], 200)
        self.assertEqual(self.situacao(c)["situacao"], "cancelado")
        self.assertEqual(self.post("/api/sessao", {"c": c})[0], 403)  # o link para de funcionar na hora
        self.assertEqual(self.admin("/api/cancelar", {"c": "naoexiste-naoexiste"})[0], 404)
        self.assertEqual(self.admin("/api/convites", {"n": "x"})[0], 400)

    def test_exclusao_apaga_tudo_da_pessoa(self):
        _, r = self.admin("/api/convites", {"n": 1, "rotulo": "A.S."})
        c = r["criados"][0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.esperar_ok(c)
        pasta = conectar.PASTA
        # o que a coleta e a avaliação gravariam, da pessoa e de outra
        (pasta / "participante_BCDFGHJK.json").write_text("{}")
        (pasta / "participante_BCDFGHJK_20261123.json").write_text("{}")
        (pasta / "participante_OUTRAPES.json").write_text("{}")
        (pasta / "perfis.csv").write_text("participante,perfil,sandbox\nBCDFGHJK,aplicativo,True\nOUTRAPES,clt,True\n")
        (pasta / "avaliacao").mkdir()
        (pasta / "avaliacao" / "pessoas.csv").write_text("meses,codigo\n12,BCDFGHJK\n10,OUTRAPES\n")
        (pasta / "consentimentos.csv").write_text("participante,momento\nBCDFGHJK,2026-11-30\n")

        st, r = self.admin("/api/excluir", {"c": c})
        self.assertEqual(st, 200)
        self.assertEqual((r["codigo"], r["arquivos"], r["conexoes"], r["falhas"]), ("BCDFGHJK", 2, 1, 0))
        self.assertEqual(self.api.apagados, [ITEM])  # a conexão na Pluggy saiu
        self.assertEqual(sorted(a.name for a in pasta.glob("participante_*")), ["participante_OUTRAPES.json"])
        self.assertNotIn("BCDFGHJK", (pasta / "perfis.csv").read_text())
        self.assertIn("OUTRAPES", (pasta / "perfis.csv").read_text())
        self.assertNotIn("BCDFGHJK", (pasta / "avaliacao" / "pessoas.csv").read_text())
        # ficam só as provas
        self.assertIn("BCDFGHJK", (pasta / "consentimentos.csv").read_text())
        self.assertIn("BCDFGHJK", (pasta / "exclusoes.csv").read_text())
        resto = json.loads(conectar.CONVITES.read_text())[c]
        self.assertEqual(set(resto), {"criado", "expira", "cancelado", "excluido"})
        x = self.situacao(c)
        self.assertEqual((x["situacao"], x["rotulo"], x["codigo"], x["tem_dados"]), ("excluido", None, None, False))
        self.assertEqual(self.post("/api/sessao", {"c": c})[0], 403)  # o link morre
        # a Pluggy avisa de novo depois: nada volta a ser gravado
        self.api.clientes[ITEM] = conectar.id_cliente(c)
        self.post("/api/webhook", {"event": "item/updated", "itemId": ITEM})
        time.sleep(0.2)
        self.assertEqual(sorted(a.name for a in pasta.glob("participante_*")), ["participante_OUTRAPES.json"])

    def test_exclusao_sem_dados_e_desconhecido(self):
        _, r = self.admin("/api/convites", {"n": 1})
        st, r = self.admin("/api/excluir", {"c": r["criados"][0]})
        self.assertEqual((st, r["arquivos"], r["conexoes"]), (200, 0, 0))
        self.assertEqual(self.admin("/api/excluir", {"c": "naoexiste-naoexiste"})[0], 404)
        self.assertEqual(self.admin("/api/excluir", {"c": "x"}, rede=False)[0], 403)


class ChavesFalsas:
    """Faz o papel das chaves públicas da equipe no Cloudflare Access, sem rede."""

    def __init__(self, chaves):
        self.chaves = chaves  # kid -> chave pública

    def get_signing_key_from_jwt(self, token):
        import jwt
        kid = jwt.get_unverified_header(token).get("kid")
        if kid not in self.chaves:
            raise jwt.PyJWKClientError(f"kid desconhecido: {kid}")
        return types.SimpleNamespace(key=self.chaves[kid])


@unittest.skipUnless(TEM_JWT, "precisa de PyJWT[crypto]")
class TestPainelAccess(TestPainel):
    AUD = "aud-de-teste-0123456789abcdef"
    EQUIPE = "https://equipe-teste.cloudflareaccess.com"

    def setUp(self):
        super().setUp()
        from cryptography.hazmat.primitives.asymmetric import rsa
        self.privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.outra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        conectar.PainelHandler.acesso = conectar.AcessoCloudflare(
            self.AUD, self.EQUIPE + "/", ["Responsavel@Exemplo.dev", " segunda@exemplo.dev "],
            chaves=ChavesFalsas({"k1": self.privada.public_key()}))

    def tearDown(self):
        conectar.PainelHandler.acesso = None
        super().tearDown()

    def token(self, chave=None, kid="k1", alg="RS256", **mudar):
        import jwt
        agora = int(time.time())
        dados = {"aud": [self.AUD], "iss": self.EQUIPE, "email": "responsavel@exemplo.dev",
                 "iat": agora, "nbf": agora, "exp": agora + 600, "sub": "abc"}
        dados.update(mudar)
        dados = {k: v for k, v in dados.items() if v is not None}
        return jwt.encode(dados, chave or self.privada, algorithm=alg, headers={"kid": kid})

    def pelo_tunel(self, caminho, token=None, corpo=None, extra=None):
        h = {"Content-Type": "application/json", "Cf-Ray": "8f00000000000000-GRU",
             "Cf-Connecting-IP": "203.0.113.7", **(extra or {})}
        if token:
            h["Cf-Access-Jwt-Assertion"] = token
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(self.url_painel + caminho, dados, h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_token_valido_entra(self):
        st, r = self.pelo_tunel("/api/convites", self.token())
        self.assertEqual(st, 200)
        st, r = self.pelo_tunel("/api/convites", self.token(email="SEGUNDA@exemplo.dev"), {"n": 1})
        self.assertEqual(st, 200)
        self.assertEqual(len(r["criados"]), 1)

    def test_sem_cabecalho_recusa(self):
        self.assertEqual(self.pelo_tunel("/api/convites")[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", corpo={"n": 1})[0], 403)

    def test_aud_errado_recusa(self):
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(aud=["outro-aud"]))[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(aud=None))[0], 403)

    def test_expirado_recusa(self):
        passado = int(time.time()) - 3600
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(iat=passado - 60, nbf=passado - 60, exp=passado))[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(exp=None))[0], 403)

    def test_assinatura_falsa_recusa(self):
        # assinado com outra chave, mas dizendo ser a chave da equipe
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(chave=self.outra))[0], 403)
        # token da equipe com o conteúdo trocado depois de assinado
        cab, _, ass = self.token().split(".")
        _, corpo, _ = self.token(email="segunda@exemplo.dev", aud=["x"]).split(".")
        self.assertEqual(self.pelo_tunel("/api/convites", f"{cab}.{corpo}.{ass}")[0], 403)
        # sem assinatura (alg none) e com chave desconhecida
        import jwt
        sem = jwt.encode({"aud": self.AUD, "iss": self.EQUIPE, "email": "responsavel@exemplo.dev",
                          "exp": int(time.time()) + 600}, None, algorithm="none", headers={"kid": "k1"})
        self.assertEqual(self.pelo_tunel("/api/convites", sem)[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(chave=self.outra, kid="k9"))[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", "isto.nao.e-um-token")[0], 403)

    def test_iss_ou_email_errado_recusa(self):
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(iss="https://outra.cloudflareaccess.com"))[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(email="intruso@exemplo.dev"))[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(email=None))[0], 403)

    def test_cabecalho_do_tailscale_pelo_tunel_nao_vale(self):
        extra = {"Tailscale-User-Login": "responsavel@exemplo.dev"}
        self.assertEqual(self.pelo_tunel("/api/convites", extra=extra)[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", corpo={"n": 1}, extra=extra)[0], 403)
        self.assertEqual(self.pelo_tunel("/api/convites", self.token(aud=["x"]), extra=extra)[0], 403)

    def test_sem_access_configurado_recusa_o_tunel(self):
        t = self.token()
        conectar.PainelHandler.acesso = None
        self.assertEqual(self.pelo_tunel("/api/convites", t)[0], 403)

    def test_tailscale_continua_entrando(self):
        self.assertEqual(self.admin("/api/convites")[0], 200)

    def test_configuracao_pelo_ambiente(self):
        env = {"TEMPI_ACCESS_AUD": self.AUD, "TEMPI_ACCESS_EQUIPE": self.EQUIPE,
               "TEMPI_ACCESS_EMAILS": "a@exemplo.dev, b@exemplo.dev"}
        with unittest.mock.patch.dict("os.environ", env, clear=False):
            a = conectar.AcessoCloudflare.do_ambiente()
        self.assertEqual(a.emails, {"a@exemplo.dev", "b@exemplo.dev"})
        self.assertEqual(a.equipe, self.EQUIPE)
        for faltando in ("TEMPI_ACCESS_AUD", "TEMPI_ACCESS_EQUIPE", "TEMPI_ACCESS_EMAILS"):
            with unittest.mock.patch.dict("os.environ", {**env, faltando: ""}, clear=False):
                self.assertIsNone(conectar.AcessoCloudflare.do_ambiente())


if __name__ == "__main__":
    unittest.main()


class TestParteDasEntradas(unittest.TestCase):
    def test_so_conta_os_bancos_que_faltam(self):
        parte = {"Itaú": 0.3, "Nubank": 0.2}
        self.assertEqual(conectar.parte_das_entradas(parte, ["Itaú", "Nubank"]), 0.5)
        self.assertEqual(conectar.parte_das_entradas(parte, ["Itaú"]), 0.3)
        self.assertIsNone(conectar.parte_das_entradas(parte, []))
        self.assertIsNone(conectar.parte_das_entradas({}, ["Itaú"]))
