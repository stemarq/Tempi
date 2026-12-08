"""Página para participantes do piloto conectarem as contas via Open Finance, no computador ou no celular.

Os dados ficam só no computador da responsável. Dois jeitos de usar:

1. Presencial, no computador da responsável:
       python conectar.py --sandbox      # teste com o Pluggy Bank (user-ok / password-ok / 123456)
       python conectar.py                # contas reais (exige "dados reais" liberado na Pluggy)
   Abre em http://localhost:8600. Cada pessoa ganha uma sessão nova ao abrir a página.

2. Pelo celular de cada participante, de onde ela estiver:
   a) Abra um túnel HTTPS para a porta 8600 (o servidor continua no seu computador):
          cloudflared tunnel --url http://localhost:8600     # endereço novo a cada vez
          ngrok http --url=<seu-dominio>.ngrok-free.app 8600  # endereço fixo
   b) Rode o servidor com o endereço público:
          python conectar.py --publico https://<endereco-do-tunel>
   c) Gere um link de convite por pessoa e mande para ela:
          python conectar.py --publico https://<endereco-do-tunel> --convite 3
   Com --publico, só entra quem tem um convite válido (14 dias). No celular, a autorização abre o
   app do banco e a Pluggy devolve a pessoa para a página pelo endereço HTTPS. A página mostra o
   andamento mesmo se for aberta de novo, porque o estado fica no servidor.

Depois de cada banco conectado, o servidor baixa o extrato, pseudonimiza na memória e grava só a
versão com códigos em dados_reais/ (tempi/fontes/coleta.py). A conexão é registrada por três
caminhos, para não se perder na volta do app do banco: o widget avisa a página, a página de retorno
consulta o servidor e, com --publico, a Pluggy avisa o servidor (webhook).

Com --publico, sobe também o painel da responsável (porta 8601, só em 127.0.0.1). Ele gera e cancela
convites e mostra em que pé está cada um. Fica fora do endereço público: no servidor, o Tailscale o
publica só para a rede privada (tailscale serve --https=8443), e o painel exige o cabeçalho que o
Tailscale põe nos acessos da rede. Pelo túnel da Cloudflare (painel.tempi.works), o painel exige o
token do Cloudflare Access: assinatura RS256 com as chaves da equipe, aud, iss, validade e um e-mail
da lista. A configuração fica no .env (TEMPI_ACCESS_AUD, TEMPI_ACCESS_EQUIPE, TEMPI_ACCESS_EMAILS).

Só biblioteca padrão, além do que o protótipo já usa (e PyJWT[crypto] para o token do Access).
"""

import argparse
import csv
import hashlib
import json
import os
import re
import secrets
import threading
import time
import traceback
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import dashboard
from tempi.fontes import pluggy
from tempi.fontes import arquivo
from tempi.fontes.coleta import PERFIS, processar, processar_arquivo

RAIZ = Path(__file__).parent
PAGINA = RAIZ / "conexao"
PAINEL = RAIZ / "painel"
PASTA = RAIZ / "dados_reais"
CONVITES = PASTA / "convites.json"
VALIDADE_CONVITE = timedelta(days=14)
TERMO_VERSAO = "v3-2026-12-02"  # conexao/termo.html; mudou o termo, muda a versão
ESPERA_BANCO_S = 1200          # no celular a pessoa pode demorar no app do banco
RE_ITEM = re.compile(r"^[0-9a-fA-F-]{36}$")
RE_CONVITE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
RE_CODIGO = re.compile(r"^[A-Za-z0-9]{4,32}$")
BANCOS_ARQUIVO = ["Nubank", "Itaú", "Bradesco", "Banco do Brasil", "Caixa", "Santander", "Inter", "C6 Bank",
                  "PicPay", "Mercado Pago", "PagBank", "Neon", "BTG Pactual", "Sicoob", "Sicredi"]
TRAVA_CONVITES = threading.Lock()  # convites.json é lido e regravado por várias threads
TRAVA_EVENTOS = threading.Lock()
RE_EVENTO = re.compile(r"^[a-z_/]{1,40}$")
RE_ERRO = re.compile(r"^[A-Z0-9_]{1,60}$")


# O que dizer à pessoa quando um banco não conecta (executionStatus ou status da Pluggy).
MOTIVOS = {
    "USER_AUTHORIZATION_NOT_GRANTED": "O banco informou que a autorização não foi concluída. Tente de novo e aprove todas as permissões no app do banco, sem desmarcar nenhuma.",
    "USER_INPUT_TIMEOUT": "O tempo para autorizar no app do banco acabou. Tente de novo e conclua a autorização no app.",
    "USER_AUTHORIZATION_PENDING": "Falta concluir a autorização no app do banco. Tente de novo e confirme no app.",
    "INVALID_CREDENTIALS": "O banco recusou o acesso. Confira no app do banco e tente de novo.",
    "ACCOUNT_LOCKED": "O banco informou que o acesso está bloqueado. Resolva no app do banco e tente de novo.",
    "SITE_NOT_AVAILABLE": "O banco está fora do ar ou instável agora. Tente de novo mais tarde.",
    "CONNECTION_ERROR": "O banco está fora do ar ou instável agora. Tente de novo mais tarde.",
    "ERROR": "O banco devolveu um erro. Tente de novo daqui a pouco.",
}
MOTIVO_TEMPO = "A conexão demorou demais para terminar. Tente de novo."
MOTIVO_PADRAO = "Não conseguimos baixar os dados desse banco. Tente de novo."


def motivo(erro: Exception) -> str:
    if isinstance(erro, pluggy.ErroColeta):
        return MOTIVOS.get(erro.execucao or "") or MOTIVOS.get(erro.status or "") or MOTIVO_PADRAO
    if isinstance(erro, TimeoutError):
        return MOTIVO_TEMPO
    return MOTIVO_PADRAO


def id_cliente(convite: str) -> str:
    """O que vai para a Pluggy como clientUserId: um resumo do convite, não o convite."""
    return hashlib.sha256(convite.encode()).hexdigest()[:24]


class Sessao:
    def __init__(self, convite: str):
        self.convite = convite
        self.opcoes: dict | None = None          # consentimento e perfil
        self.itens: dict[str, dict] = {}         # item_id -> {"nome", "estado", "ordem"}
        self.codigo: str | None = None
        self.faltam: list = []
        self.parte_faltam: float | None = None   # parte das entradas que veio dos bancos que faltam
        self.segundo_banco: str | None = None    # "conectou", "so_tem_um" ou None (não respondeu)

    def bancos_ok(self) -> set:
        return dashboard.bancos_ok({"itens_ok": [i for i, b in self.itens.items() if b["estado"] == "ok"],
                                    "nomes": {i: b["nome"] for i, b in self.itens.items()}})

    def estado(self) -> dict:
        bancos = sorted(self.itens.values(), key=lambda i: i["ordem"])
        return {"valido": True, "consentiu": self.opcoes is not None,
                "bancos": [dict({"nome": b["nome"] or "Banco", "estado": b["estado"]},
                                **({"motivo": b["motivo"]} if b["estado"] == "erro" and b.get("motivo") else {}),
                                **({"arquivo": True} if b.get("arquivo") else {}))
                           for b in bancos],
                "codigo": self.codigo, "faltam": self.faltam,
                "parte_faltam": self.parte_faltam, "segundo_banco": self.segundo_banco}


class Servidor:
    def __init__(self, sandbox: bool, publico: str | None):
        self.sandbox, self.publico = sandbox, publico
        self._api = None
        self.trava = threading.RLock()
        self.trava_coleta = threading.Lock()  # uma coleta por vez: o arquivo da pessoa é juntado em disco
        self.sessoes: dict[str, Sessao] = {}
        self._conectores: tuple[float, list[int]] | None = None

    def conectores(self) -> list[int] | None:
        """Bancos que a página oferece: só Open Finance (None no sandbox, que usa o Pluggy Bank).
        Guarda a lista por 6 h. Se a Pluggy não responder, a exceção sobe: sem lista, não abre o widget."""
        if self.sandbox:
            return None
        with self.trava:
            if self._conectores and time.monotonic() - self._conectores[0] < 6 * 3600:
                return self._conectores[1]
        ids = self.api().conectores_open_finance()
        if not ids:
            raise RuntimeError("A Pluggy não devolveu nenhum banco de Open Finance")
        with self.trava:
            self._conectores = (time.monotonic(), ids)
        return ids

    def api(self) -> pluggy.Pluggy:
        with self.trava:
            if self._api is None:
                pluggy.carregar_env(RAIZ / ".env")
                self._api = pluggy.Pluggy()
            return self._api

    # ---------- convites e sessões ----------

    def sessao(self, convite: str | None, criar_local: bool = False) -> Sessao | None:
        with self.trava:
            if not convite and criar_local and not self.publico:
                convite = secrets.token_urlsafe(16)
                self.sessoes[convite] = Sessao(convite)
                return self.sessoes[convite]
            if not convite or not RE_CONVITE.match(convite):
                return None
            if convite in self.sessoes:
                return self.sessoes[convite]
            if self.publico and convite_valido(convite):
                s = self.sessoes[convite] = Sessao(convite)
                dados = ler_convites()[convite]
                s.opcoes = dados.get("opcoes")  # o servidor pode ter reiniciado
                s.codigo = dados.get("codigo")
                s.segundo_banco = dados.get("segundo_banco")
                s.faltam, s.parte_faltam = dados.get("faltam") or [], dados.get("parte_faltam")
                if not dados.get("aberto"):
                    alterar_convite(convite, aberto=agora())
                feitos, nomes = set(dados.get("itens_ok") or []), dados.get("nomes") or {}
                for i, item_id in enumerate(dados.get("itens") or []):
                    if item_id in feitos:
                        s.itens[item_id] = {"nome": nomes.get(item_id), "estado": "ok", "ordem": i}
                    else:  # o servidor reiniciou antes de terminar este banco: retoma
                        self.registrar(s, item_id)
                for item_id in dados.get("arquivos") or []:
                    s.itens[item_id] = {"nome": nomes.get(item_id), "estado": "ok", "ordem": len(s.itens), "arquivo": True}
                return s
            return None

    def por_cliente(self, cliente: str) -> Sessao | None:
        with self.trava:
            for s in self.sessoes.values():
                if id_cliente(s.convite) == cliente:
                    return s
            # o servidor reiniciou: procura nos convites
            for c in ler_convites():
                if id_cliente(c) == cliente and convite_valido(c):
                    return self.sessao(c)
        return None

    def andamento(self, convite: str) -> str | None:
        """Estado ao vivo, que só existe na memória: há banco sendo baixado agora?"""
        with self.trava:
            s = self.sessoes.get(convite)
            if s and any(i["estado"] == "processando" for i in s.itens.values()):
                return "conectando"
            if s and s.itens and all(i["estado"] == "erro" for i in s.itens.values()):
                return "erro"
        return None

    def cancelar(self, convite: str) -> bool:
        with self.trava:
            self.sessoes.pop(convite, None)
        return alterar_convite(convite, cancelado=agora())

    def excluir(self, convite: str, origem: str = "painel") -> dict | None:
        """Pedido de exclusão: apaga as conexões na Pluggy e tudo o que temos da pessoa.

        Vem do painel da responsável ou da própria pessoa, pelo link dela (origem="participante").
        Fica só a prova: a linha do consentimento (consentimentos.csv) e a da exclusão (exclusoes.csv),
        as duas só com o código.
        """
        com_convite = convite in ler_convites()
        with self.trava:  # o link para de funcionar na hora
            if not com_convite and convite not in self.sessoes:
                return None
            s = self.sessoes.pop(convite, None)
            itens_memoria = [i for i, b in s.itens.items() if not b.get("arquivo")] if s else []
        if com_convite:
            alterar_convite(convite, cancelado=agora())
        with self.trava_coleta:  # espera a coleta em andamento terminar, para não sobrar arquivo
            dados = ler_convites().get(convite) or {}  # no modo presencial não há convite gravado
            codigo = dados.get("codigo") or (s.codigo if s else None)
            itens = sorted(set(dados.get("itens") or []) | set(itens_memoria))
            falhas, conexoes = [], 0
            for item in itens:
                try:
                    conexoes += 1 if self.api().apagar_item(item) else 0
                except Exception:
                    traceback.print_exc()
                    falhas.append(item)
            arquivos = apagar_dados(codigo) if codigo else 0
            registrar_exclusao(codigo, conexoes, len(falhas), origem)
            if not com_convite:
                return {"codigo": codigo, "arquivos": arquivos, "conexoes": conexoes, "falhas": len(falhas)}
            with TRAVA_CONVITES:  # do convite fica só o que mostra que ele existiu e foi excluído
                convites = ler_convites()
                antigo = convites[convite]
                convites[convite] = {"criado": antigo["criado"], "expira": antigo["expira"],
                                     "cancelado": antigo.get("cancelado") or agora(), "excluido": agora()}
                if falhas:
                    convites[convite]["itens"] = falhas  # para tentar de novo
                _gravar(convites)
        return {"codigo": codigo, "arquivos": arquivos, "conexoes": conexoes, "falhas": len(falhas)}

    # ---------- coleta ----------

    def registrar(self, s: Sessao, item_id: str, nome: str | None = None) -> None:
        """Começa a baixar o banco em segundo plano. Chamado pela página e pelo webhook; repete sem efeito."""
        with self.trava:
            if item_id in s.itens:
                if nome and not s.itens[item_id]["nome"]:
                    s.itens[item_id]["nome"] = nome
                if s.itens[item_id]["estado"] != "erro" or s.itens[item_id].get("conferindo"):
                    return
                # deu erro antes e chegou um aviso novo: tenta de novo se a Pluggy mudou o item desde a falha
                # (a pessoa terminou no banco). A página repete avisos a cada evento do widget; esses não contam.
                s.itens[item_id]["conferindo"] = True
                threading.Thread(target=self._tentar_de_novo, args=(s, item_id), daemon=True).start()
                return
            if s.opcoes is None:
                return
            s.itens[item_id] = {"nome": nome, "estado": "processando", "ordem": len(s.itens)}
            if self.publico:  # para poder apagar a conexão na Pluggy se a pessoa pedir exclusão
                # junta com o que já estava guardado: nunca perde um banco de uma sessão anterior
                antes = (ler_convites().get(s.convite) or {}).get("itens") or []
                alterar_convite(s.convite, itens=antes + [i for i in s.itens if i not in antes])
        threading.Thread(target=self._coletar, args=(s, item_id), daemon=True).start()

    def _versao_item(self, item_id: str) -> str | None:
        try:
            it = self.api().item(item_id)
            return f'{it.get("updatedAt")}|{it.get("status")}|{it.get("executionStatus")}'
        except Exception:
            return None  # sem resposta da Pluggy: na dúvida, tenta de novo

    def _tentar_de_novo(self, s: Sessao, item_id: str) -> None:
        versao = self._versao_item(item_id)
        with self.trava:
            s.itens[item_id]["conferindo"] = False
            if s.itens[item_id]["estado"] != "erro":
                return
            if versao is not None and versao == s.itens[item_id].get("versao_falha"):
                return  # nada mudou na Pluggy: o mesmo erro de antes
            s.itens[item_id]["estado"] = "processando"
        self._coletar(s, item_id)

    def _coletar(self, s: Sessao, item_id: str) -> None:
        inicio = None
        try:
            if not s.itens[item_id]["nome"]:
                s.itens[item_id]["nome"] = ((self.api().item(item_id).get("connector") or {}).get("name"))
            with self.trava_coleta:
                if self.sessoes.get(s.convite) is not s:  # excluída ou cancelada enquanto esperava
                    return
                inicio = time.monotonic()
                r = processar(self.api(), item_id, s.opcoes, PASTA, self.sandbox, limite_s=ESPERA_BANCO_S,
                              codigo=s.codigo)
                registrar_evento("coleta", banco=s.itens[item_id]["nome"] or "Banco", ok=True,
                                 duracao_s=round(time.monotonic() - inicio, 1))
                self._banco_ok(s, item_id, r)
        except Exception as e:
            traceback.print_exc()  # só no console da responsável
            if inicio is not None:
                registrar_evento("coleta", banco=s.itens[item_id]["nome"] or "Banco", ok=False, erro=codigo_erro(e),
                                 duracao_s=round(time.monotonic() - inicio, 1))
            versao = self._versao_item(item_id)
            with self.trava:
                s.itens[item_id]["estado"] = "erro"
                s.itens[item_id]["motivo"] = motivo(e)
                s.itens[item_id]["versao_falha"] = versao

    def _banco_ok(self, s: Sessao, item_id: str, r: dict) -> None:
        """Um banco da pessoa foi gravado (pela Pluggy ou por arquivo). Chamado com trava_coleta."""
        antes = (ler_convites().get(s.convite) or {}) if self.publico else {}
        with self.trava:
            s.itens[item_id]["estado"] = "ok"
            bancos = [i["nome"] or "Banco" for i in s.itens.values() if i["estado"] == "ok"]
            # "vimos transferências vindas de X": só os bancos que a pessoa ainda não conectou nem enviou
            faltam = sem_os_conectados(r.get("faltam") or [], bancos + list((antes.get("nomes") or {}).values()))
            s.codigo, s.faltam = r["codigo"], faltam
            s.parte_faltam = parte_das_entradas(r.get("parte_faltam") or {}, faltam)
            if len(s.bancos_ok()) >= 2:
                s.segundo_banco = "conectou"
        if self.publico:  # para o painel: o código da pessoa, quais bancos entraram e quais já foram baixados
            feitos = sorted(set(antes.get("itens_ok") or []) | {item_id})
            nomes = dict(antes.get("nomes") or {}, **{item_id: s.itens[item_id]["nome"] or "Banco"})
            extra = {}
            if s.itens[item_id].get("arquivo"):
                extra["arquivos"] = sorted(set(antes.get("arquivos") or []) | {item_id})
            if not antes.get("primeiro_ok"):
                extra["primeiro_ok"] = agora()  # para o ritmo da meta quando 1 banco já conta
            if dashboard.qualificado({"itens_ok": feitos, "nomes": nomes}):
                extra["segundo_banco"] = s.segundo_banco = "conectou"  # vale mais que um "só tenho um" de antes
                if not antes.get("qualificado"):
                    extra["qualificado"] = agora()  # para o ritmo da meta no Dashboard
            alterar_convite(s.convite, codigo=r["codigo"], bancos=bancos, itens_ok=feitos, nomes=nomes,
                            faltam=faltam, parte_faltam=s.parte_faltam, concluido=agora(), **extra)

    def enviar_arquivo(self, s: Sessao, conteudo: bytes, banco: str) -> dict:
        """Extrato em arquivo, para quem não conseguiu conectar o banco. Lê, protege e grava na hora.
        Devolve o estado da sessão ou {"erro": mensagem para a pessoa}."""
        if s.opcoes is None:
            return {"erro": "Falta o consentimento."}
        with self.trava_coleta:
            if self.sessoes.get(s.convite) is not s:
                return {"erro": "Este link não vale mais."}
            try:
                r = processar_arquivo(conteudo, banco, id_cliente(s.convite), s.opcoes, PASTA, self.sandbox,
                                      codigo=s.codigo)
            except arquivo.ErroArquivo as e:
                registrar_evento("arquivo", banco=banco, formato=arquivo.formato(conteudo), ok=False, erro=e.codigo)
                return {"erro": str(e)}
            except Exception:
                traceback.print_exc()
                registrar_evento("arquivo", banco=banco, formato=arquivo.formato(conteudo), ok=False,
                                 erro="FALHA_NO_SERVIDOR")
                return {"erro": "Não conseguimos ler este arquivo. Tente de novo ou envie em outro formato."}
            item_id = r["conta"]  # o mesmo banco enviado de novo substitui o anterior
            with self.trava:
                ordem = s.itens[item_id]["ordem"] if item_id in s.itens else len(s.itens)
                s.itens[item_id] = {"nome": banco, "estado": "processando", "ordem": ordem, "arquivo": True}
            self._banco_ok(s, item_id, r)
            registrar_evento("arquivo", banco=banco, formato=r["formato"], ok=True, meses=r["meses"])
        return s.estado()

    def so_tem_um(self, s: Sessao) -> bool:
        """A pessoa respondeu que só usa o banco que já conectou. Vale só com 1 banco ok e nenhum baixando."""
        with self.trava:
            if len(s.bancos_ok()) != 1 or any(i["estado"] == "processando" for i in s.itens.values()):
                return False
            s.segundo_banco = "so_tem_um"
        if self.publico:
            alterar_convite(s.convite, segundo_banco="so_tem_um", respondeu_segundo=agora())
        return True

    def webhook(self, item_id: str, evento: str = "", erro: str = "") -> None:
        falhou = False
        try:
            item = self.api().item(item_id)
            cliente = item.get("clientUserId") or ""
            s = self.por_cliente(cliente)
            if s:
                self.registrar(s, item_id, (item.get("connector") or {}).get("name"))
                return
            # rede de segurança: conexão de quem já saiu do piloto (ou teve o convite cancelado) não fica na Pluggy
            dono = next((c for c, d in ler_convites().items()
                         if id_cliente(c) == cliente and (d.get("excluido") or d.get("cancelado"))), None)
            if dono:
                self.api().apagar_item(item_id)
                registrar_exclusao((ler_convites().get(dono) or {}).get("codigo"), 1, 0, "aviso-pluggy")
                print(f"  conexão {item_id} de convite encerrado: apagada na Pluggy")
            else:
                print(f"  aviso da Pluggy sem convite válido: conexão {item_id}")  # para não perder o rastro
        except Exception:
            traceback.print_exc()
            falhou = True
        finally:
            registrar_webhook(evento, erro, falhou)


def parte_das_entradas(parte: dict, faltam: list) -> float | None:
    """Quanto das entradas das contas conectadas veio, por transferência da própria pessoa, dos bancos
    que ainda faltam. None se não dá para dizer (sem banco faltando ou sem transferência de entrada)."""
    soma = sum(v for b, v in parte.items() if b in faltam)
    return round(min(soma, 1.0), 2) if soma > 0 else None


def sem_os_conectados(faltam: list, conectados: list) -> list:
    """Tira da lista de bancos que faltam os que a pessoa já tem, pela Pluggy ou por arquivo,
    com qualquer grafia ("Nubank" e "Nu Pagamentos", "Itaú" e "Itaú Unibanco")."""
    tem = {dashboard.banco_canonico(n) for n in conectados if n and n != dashboard.NOME_GENERICO}
    return [f for f in faltam if dashboard.banco_canonico(f) not in tem]


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def arquivo_eventos() -> Path:
    return PASTA / "eventos.jsonl"


def registrar_evento(tipo: str, **campos) -> None:
    """Uma linha por aviso da Pluggy ou coleta, para o Dashboard. Sem convite, código, nome ou valor."""
    linha = json.dumps(dict({"t": agora(), "tipo": tipo}, **campos), ensure_ascii=False)
    try:
        with TRAVA_EVENTOS:
            PASTA.mkdir(exist_ok=True)
            with arquivo_eventos().open("a", encoding="utf-8") as f:
                f.write(linha + "\n")
    except OSError:
        traceback.print_exc()  # o registro nunca derruba a coleta


def registrar_webhook(evento: str, erro: str, falhou: bool) -> None:
    """Com erro: a Pluggy avisou item/error, ou o servidor não conseguiu tratar o aviso."""
    campos = {"evento": evento if RE_EVENTO.match(evento or "") else "",
              "ok": not falhou and evento != "item/error"}
    if erro and RE_ERRO.match(erro):
        campos["erro"] = erro
    elif falhou:
        campos["erro"] = "FALHA_NO_SERVIDOR"
    registrar_evento("webhook", **campos)


def codigo_erro(e: Exception) -> str:
    """O código da Pluggy (executionStatus ou status), ou um nosso quando o erro não veio dela."""
    if isinstance(e, pluggy.ErroColeta):
        return e.execucao or e.status or "ERRO_PLUGGY"
    if isinstance(e, TimeoutError):
        return "TEMPO_ESGOTADO"
    return "FALHA_NO_SERVIDOR"


def ler_convites() -> dict:
    return json.loads(CONVITES.read_text(encoding="utf-8")) if CONVITES.exists() else {}


def _gravar(convites: dict) -> None:
    PASTA.mkdir(exist_ok=True)
    tmp = CONVITES.with_suffix(".tmp")
    tmp.write_text(json.dumps(convites, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CONVITES)  # troca de uma vez: nunca fica um arquivo pela metade


def alterar_convite(convite: str, **campos) -> bool:
    with TRAVA_CONVITES:
        convites = ler_convites()
        if convite not in convites:
            return False
        convites[convite].update(campos)
        _gravar(convites)
        return True


def convite_valido(convite: str) -> bool:
    c = ler_convites().get(convite)
    return bool(c) and not c.get("cancelado") and datetime.fromisoformat(c["expira"]) > datetime.now()


def guardar_opcoes(convite: str, opcoes: dict) -> None:
    """Consentimento e perfil do convite (sem dado pessoal), para sobreviver a um reinício do servidor."""
    alterar_convite(convite, opcoes=opcoes, consentiu=agora())


def criar_convites(n: int, rotulo: str | None = None) -> list[str]:
    novos = [secrets.token_urlsafe(16) for _ in range(n)]
    criado = datetime.now()
    with TRAVA_CONVITES:
        convites = ler_convites()
        for i, c in enumerate(novos, 1):
            convites[c] = {"criado": criado.isoformat(timespec="seconds"),
                           "expira": (criado + VALIDADE_CONVITE).isoformat(timespec="seconds")}
            if rotulo:
                convites[c]["rotulo"] = rotulo if n == 1 else f"{rotulo} {i}"
        _gravar(convites)
    return novos


def apagar_dados(codigo: str) -> int:
    """Apaga os extratos da pessoa e as linhas dela nas tabelas. Devolve quantos arquivos saíram."""
    if not RE_CODIGO.match(codigo):
        return 0
    n = 0
    for padrao in (f"participante_{codigo}*.json", f"sandbox_{codigo}*.json"):
        for arq in PASTA.glob(padrao):
            arq.unlink()
            n += 1
    for tabela in [PASTA / "perfis.csv", *sorted((PASTA / "avaliacao").glob("*.csv"))]:
        if not tabela.exists():
            continue
        with tabela.open(newline="", encoding="utf-8") as f:
            linhas = list(csv.reader(f))
        if not linhas:
            continue
        resto = [linhas[0]] + [l for l in linhas[1:] if codigo not in l]
        if len(resto) < len(linhas):
            with tabela.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows(resto)
    return n


def registrar_exclusao(codigo: str | None, conexoes: int, falhas: int, origem: str = "painel") -> None:
    """Prova da exclusão. `origem`: quem pediu (painel da responsável ou a própria pessoa, pelo link)."""
    arq = PASTA / "exclusoes.csv"
    cab = ["participante", "momento", "conexoes_pluggy_apagadas", "conexoes_com_falha", "pedido_por"]
    PASTA.mkdir(exist_ok=True)
    if arq.exists():  # arquivos antigos não tinham a coluna de quem pediu
        with arq.open(newline="", encoding="utf-8") as f:
            linhas = list(csv.reader(f))
        if linhas and "pedido_por" not in linhas[0]:
            with arq.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows([cab] + [l + [""] for l in linhas[1:]])
    novo = not arq.exists()
    with arq.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(cab)
        w.writerow([codigo or "", agora(), conexoes, falhas, origem])


def situacao(convite: str, dados: dict, srv: "Servidor") -> str:
    if dados.get("excluido"):
        return "excluido"
    if dados.get("cancelado"):
        return "cancelado"
    if dados.get("codigo"):
        return "concluido"
    ao_vivo = srv.andamento(convite)
    if ao_vivo:
        return ao_vivo
    if datetime.fromisoformat(dados["expira"]) <= datetime.now():
        return "vencido"
    if dados.get("opcoes"):
        return "consentiu"
    if dados.get("aberto"):
        return "abriu"
    return "novo"


class Tunel:
    """O endereço público responde? Pergunta ao próprio /api/webhook pelo túnel, no máximo 1 vez por minuto."""

    def __init__(self, intervalo_s: int = 60):
        self.intervalo_s, self._trava = intervalo_s, threading.Lock()
        self._ultimo, self._quando = None, 0.0

    def estado(self, publico: str | None) -> dict | None:
        if not publico:
            return None
        with self._trava:
            if self._ultimo is None or time.monotonic() - self._quando >= self.intervalo_s:
                self._ultimo, self._quando = self._conferir(publico), time.monotonic()
            return self._ultimo

    @staticmethod
    def _conferir(publico: str) -> dict:
        req = urllib.request.Request(f"{publico}/api/webhook", method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                ok = r.status == 200
        except Exception:
            ok = False
        return {"ativo": ok, "conferido": agora()}


TUNEL = Tunel()


def dados_dashboard(srv: "Servidor") -> dict:
    convites = ler_convites()
    conectando = {c for c in convites if srv.andamento(c) == "conectando"}
    return dashboard.montar(convites, dashboard.ler_eventos(arquivo_eventos()), datetime.now(),
                            dashboard.config(), PERFIS, conectando, TUNEL.estado(srv.publico))


def consentimento_ok(corpo: dict) -> bool:
    return corpo.get("termo") is True and corpo.get("uso") is True and corpo.get("perfil") in PERFIS


class Handler(SimpleHTTPRequestHandler):
    servidor: Servidor = None  # definido em main()

    def log_message(self, fmt, *args):  # sem convites, ids nem detalhes no console
        if self.path.startswith("/api/"):
            print(f"  {self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}")

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")  # o convite está na URL
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _json(self, codigo: int, dados: dict) -> None:
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _corpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        try:
            dados = json.loads(self.rfile.read(min(n, 20_000)) or b"{}")
            return dados if isinstance(dados, dict) else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    def do_GET(self):
        url = urlparse(self.path)
        srv = self.servidor
        if url.path == "/api/config":
            return self._json(200, {"sandbox": srv.sandbox, "perfis": PERFIS, "publico": bool(srv.publico),
                                    "bancos_arquivo": BANCOS_ARQUIVO})
        if url.path == "/api/estado":
            s = srv.sessao((parse_qs(url.query).get("c") or [""])[0])
            return self._json(200, s.estado() if s else {"valido": False})
        if url.path == "/api/webhook":  # a Pluggy (ou um navegador) confere se o endereço existe
            return self._json(200, {"ok": True})
        if url.path.startswith("/c/"):  # link do convite e volta do app do banco: a mesma página
            self.path = "/index.html"
        return super().do_GET()

    def do_HEAD(self):
        if urlparse(self.path).path == "/api/webhook":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            return
        return super().do_HEAD()

    def do_POST(self):
        if self.path == "/api/extrato":
            return self._extrato()
        corpo, srv = self._corpo(), self.servidor
        if self.path == "/api/webhook":  # a Pluggy avisa: responde logo e confere em segundo plano
            item = str(corpo.get("itemId") or "")
            evento = str(corpo.get("event") or "")
            erro = corpo.get("error")
            erro = str((erro.get("code") if isinstance(erro, dict) else erro) or "")
            if RE_ITEM.match(item):
                threading.Thread(target=srv.webhook, args=(item, evento, erro), daemon=True).start()
            else:  # aviso sem conexão (ex.: status de um conector): conta como recebido
                registrar_webhook(evento, erro, False)
            return self._json(200, {"ok": True})

        if self.path == "/api/sessao":
            s = srv.sessao(corpo.get("c"), criar_local=True)
            if not s:
                return self._json(403, {"valido": False, "erro": "Este link não vale mais."})
            return self._json(200, dict(s.estado(), c=s.convite))

        s = srv.sessao(corpo.get("c"))
        if not s:
            return self._json(403, {"erro": "Este link não vale mais. Peça um novo a quem te convidou."})

        if self.path in ("/api/token", "/api/consentimento"):
            # quem volta do app do banco já consentiu nesta sessão: vale o que foi marcado antes
            if consentimento_ok(corpo):
                with srv.trava:
                    s.opcoes = {"ia": corpo.get("ia") is True, "termo": TERMO_VERSAO,
                                "perfil": corpo["perfil"]}
                    if srv.publico:
                        guardar_opcoes(s.convite, s.opcoes)
            elif s.opcoes is None:
                return self._json(400, {"erro": "Falta o consentimento ou o perfil de renda."})
            if self.path == "/api/consentimento":  # antes de enviar um extrato em arquivo
                return self._json(200, s.estado())
            extra = {}
            if srv.publico:
                # o convite vai no caminho, não depois do "?": a volta do banco pode mexer nos parâmetros
                extra = {"oauth_redirect": f"{srv.publico}/c/{s.convite}", "webhook": f"{srv.publico}/api/webhook"}
            try:
                return self._json(200, {"token": srv.api().connect_token(id_cliente(s.convite), **extra),
                                        "conectores": srv.conectores()})
            except Exception:
                traceback.print_exc()
                return self._json(502, {"erro": "Não conseguimos falar com a Pluggy. Tente de novo em instantes."})

        if self.path == "/api/sair":  # a pessoa sai do piloto e apaga os próprios dados, pelo link dela
            r = srv.excluir(s.convite, origem="participante")
            if r is None:
                return self._json(403, {"erro": "Este link não vale mais."})
            if r["falhas"]:
                print(f"  exclusão pela pessoa: {r['falhas']} conexão(ões) na Pluggy falharam; tente pelo painel")
            return self._json(200, {"ok": True, "conexoes": r["conexoes"]})

        if self.path == "/api/segundo_banco":  # "Não, só uso este"
            if corpo.get("resposta") != "so_tem_um" or not srv.so_tem_um(s):
                return self._json(400, {"erro": "Conecte um banco antes de terminar."})
            return self._json(200, s.estado())

        if self.path == "/api/item":
            item = str(corpo.get("item_id") or "")
            if not RE_ITEM.match(item):
                return self._json(400, {"erro": "Pedido inválido."})
            nome = corpo.get("nome") if isinstance(corpo.get("nome"), str) else None
            srv.registrar(s, item, (nome or "")[:60] or None)
            return self._json(200, s.estado())

        return self._json(404, {"erro": "não encontrado"})


def _extrato_handler(self) -> None:
    """POST /api/extrato: o corpo é o arquivo; convite e banco vêm nos cabeçalhos."""
    from urllib.parse import unquote
    n = int(self.headers.get("Content-Length") or 0)
    if n > arquivo.TAMANHO_MAXIMO:
        self.close_connection = True  # não lê 10 MB à toa
        return self._json(413, {"erro": "O arquivo passa de 10 MB. Envie só o extrato da conta."})
    conteudo = self.rfile.read(n) if n else b""
    srv = self.servidor
    s = srv.sessao(self.headers.get("X-Convite"))
    if not s:
        return self._json(403, {"erro": "Este link não vale mais. Peça um novo a quem te convidou."})
    banco = " ".join(unquote(self.headers.get("X-Banco") or "").split())[:40]
    if not banco:
        return self._json(400, {"erro": "Escolha de qual banco é o extrato."})
    r = srv.enviar_arquivo(s, conteudo, banco)
    del conteudo
    return self._json(400 if "erro" in r else 200, r)


Handler._extrato = _extrato_handler


class AcessoCloudflare:
    """Confere o token que o Cloudflare Access põe em cada acesso ao painel pelo túnel."""

    def __init__(self, aud: str, equipe: str, emails, chaves=None):
        import jwt  # só o painel pelo túnel precisa; o modo presencial roda sem PyJWT

        self._jwt = jwt
        self.aud, self.equipe = aud, equipe.rstrip("/")
        self.emails = {e.strip().lower() for e in emails if e.strip()}
        # as chaves giram na Cloudflare; o cliente guarda por 1 h e busca de novo se o kid for novo
        self.chaves = chaves or jwt.PyJWKClient(f"{self.equipe}/cdn-cgi/access/certs", lifespan=3600, timeout=10)

    @classmethod
    def do_ambiente(cls):
        aud = os.environ.get("TEMPI_ACCESS_AUD", "").strip()
        equipe = os.environ.get("TEMPI_ACCESS_EQUIPE", "").strip()
        emails = os.environ.get("TEMPI_ACCESS_EMAILS", "").split(",")
        if not (aud and equipe.startswith("https://") and any(e.strip() for e in emails)):
            return None
        return cls(aud, equipe, emails)

    def email(self, token: str | None) -> str | None:
        """E-mail de quem entrou, ou None se o token faltar ou não valer."""
        if not token:
            return None
        try:
            chave = self.chaves.get_signing_key_from_jwt(token).key
            dados = self._jwt.decode(token, chave, algorithms=["RS256"], audience=self.aud,
                                     issuer=self.equipe, options={"require": ["exp", "iss", "aud"]})
        except Exception:  # assinatura, aud, iss, validade, chave desconhecida ou rede: recusa
            return None
        email = dados.get("email")
        if not isinstance(email, str) or email.strip().lower() not in self.emails:
            return None
        return email.strip().lower()


class PainelHandler(SimpleHTTPRequestHandler):
    """Painel da responsável. Só escuta em 127.0.0.1 e só atende quem chega pela rede do Tailscale
    ou pelo túnel da Cloudflare com o token do Access."""
    servidor: Servidor = None
    acesso: AcessoCloudflare | None = None
    quem: str | None = None

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    _json = Handler._json
    _corpo = Handler._corpo

    def _permitido(self) -> bool:
        # A Cloudflare sempre põe estes cabeçalhos no que passa pelo túnel, e repassa qualquer
        # cabeçalho que a pessoa mandar. Então, vindo dela, só vale o token do Access, nunca o do Tailscale.
        if any(self.headers.get(h) for h in ("Cf-Ray", "Cf-Connecting-IP", "Cf-Access-Jwt-Assertion")):
            email = self.acesso.email(self.headers.get("Cf-Access-Jwt-Assertion")) if self.acesso else None
            if not email:
                self._json(403, {"erro": "Acesso não autorizado."})
                return False
            self.quem = email
            return True
        # o tailscale serve põe este cabeçalho em todo acesso da rede privada (e apaga o que vier de
        # fora); o Funnel não chega a esta porta
        login = self.headers.get("Tailscale-User-Login")
        if not login:
            self._json(403, {"erro": "Painel só pela rede do Tailscale ou pelo Cloudflare Access."})
            return False
        self.quem = login
        return True

    def _mesma_origem(self) -> bool:
        origem = self.headers.get("Origin")
        if origem and urlparse(origem).netloc != self.headers.get("Host"):
            self._json(403, {"erro": "Origem não permitida."})
            return False
        return True

    def do_GET(self):
        if not self._permitido():
            return
        if urlparse(self.path).path == "/api/convites":
            srv, lista = self.servidor, []
            for c, d in ler_convites().items():
                lista.append({"c": c, "link": f"{srv.publico}/c/{c}", "rotulo": d.get("rotulo"),
                              "criado": d.get("criado"), "expira": d.get("expira"),
                              "situacao": situacao(c, d, srv), "codigo": d.get("codigo"),
                              "bancos": d.get("bancos") or [],
                              "tem_dados": bool(d.get("codigo") or d.get("itens") or d.get("opcoes")),
                              "perfil": PERFIS.get((d.get("opcoes") or {}).get("perfil"))})
            lista.sort(key=lambda x: x["criado"] or "", reverse=True)
            return self._json(200, {"publico": srv.publico, "sandbox": srv.sandbox, "convites": lista})
        if urlparse(self.path).path == "/api/dashboard":
            return self._json(200, dados_dashboard(self.servidor))
        return super().do_GET()

    def do_POST(self):
        if not (self._permitido() and self._mesma_origem()):
            return
        corpo = self._corpo()
        if self.path == "/api/convites":
            try:
                n = max(1, min(int(corpo.get("n") or 1), 50))
            except (TypeError, ValueError):
                return self._json(400, {"erro": "Quantidade inválida."})
            rotulo = str(corpo.get("rotulo") or "").strip()[:40] or None
            return self._json(200, {"criados": criar_convites(n, rotulo)})
        if self.path == "/api/excluir":
            c = str(corpo.get("c") or "")
            r = self.servidor.excluir(c) if RE_CONVITE.match(c) else None
            if r is None:
                return self._json(404, {"erro": "Convite não encontrado."})
            return self._json(200, r)
        if self.path == "/api/cancelar":
            c = str(corpo.get("c") or "")
            if not RE_CONVITE.match(c) or not self.servidor.cancelar(c):
                return self._json(404, {"erro": "Convite não encontrado."})
            return self._json(200, {"ok": True})
        return self._json(404, {"erro": "não encontrado"})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sandbox", action="store_true", help="usa o Pluggy Bank (dados fictícios)")
    ap.add_argument("--porta", type=int, default=8600)
    ap.add_argument("--publico", help="endereço HTTPS do túnel, para participantes pelo celular")
    ap.add_argument("--convite", type=int, metavar="N", help="cria N links de convite e sai")
    ap.add_argument("--sem-navegador", action="store_true")
    ap.add_argument("--painel", type=int, default=8601, metavar="PORTA",
                    help="porta do painel da responsável (só com --publico; 0 desliga)")
    args = ap.parse_args()
    publico = (args.publico or "").rstrip("/") or None
    if publico and not publico.startswith("https://"):
        ap.error("--publico precisa começar com https:// (a Pluggy não aceita outro retorno do banco)")

    if args.convite:
        if not publico:
            ap.error("--convite precisa de --publico, para montar o link")
        print(f"Links de convite (valem {VALIDADE_CONVITE.days} dias, um por pessoa):")
        for c in criar_convites(args.convite):
            print(f"  {publico}/c/{c}")
        print("Se o endereço do túnel mudar, o convite continua valendo: troque só o começo do link.")
        return

    Handler.servidor = Servidor(args.sandbox, publico)
    httpd = ThreadingHTTPServer(("127.0.0.1", args.porta), partial(Handler, directory=str(PAGINA)))
    local = f"http://localhost:{args.porta}"
    print(f"Página de conexão em {local}{'  (SANDBOX)' if args.sandbox else ''}. Ctrl+C para parar.")
    if publico:
        print(f"Endereço público: {publico} (só abre com link de convite)")
        if args.painel:
            PainelHandler.servidor = Handler.servidor
            pluggy.carregar_env(RAIZ / ".env")
            PainelHandler.acesso = AcessoCloudflare.do_ambiente()
            painel = ThreadingHTTPServer(("127.0.0.1", args.painel), partial(PainelHandler, directory=str(PAINEL)))
            threading.Thread(target=painel.serve_forever, daemon=True).start()
            print(f"Painel em http://127.0.0.1:{args.painel} (pela rede: tailscale serve --https=8443 {args.painel})")
            if PainelHandler.acesso:
                print(f"  e pelo túnel com Cloudflare Access ({len(PainelHandler.acesso.emails)} e-mails liberados)")
    elif not args.sem_navegador:
        webbrowser.open(local)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
