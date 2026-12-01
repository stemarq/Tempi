"""Coleta de um participante do piloto: baixa da Pluggy, pseudonimiza na memória e grava."""

import csv
from datetime import datetime
from pathlib import Path

from . import extrato, pluggy
from .pseudonimizar import Pseudonimizador, carregar_chave

# Perfil de renda declarado pelo participante (só a categoria, nunca valores). Serve para as cotas do piloto.
PERFIS = {
    "clt": "Salário fixo (CLT, servidor, estágio)",
    "aplicativo": "Aplicativo ou entregas (Uber, iFood, 99...)",
    "comissao": "Comissão ou vendas",
    "autonomo": "Autônomo, MEI ou bicos",
    "sazonal": "Renda de temporada (turismo, safra, eventos...)",
    "estudante": "Bolsa, mesada ou ajuda da família",
    "aposentado": "Aposentadoria ou benefício",
    "outro": "Outro",
}
RENDA_VARIAVEL = {"aplicativo", "comissao", "autonomo", "sazonal"}


def juntar(a: dict, b: dict) -> dict:
    """Junta dois downloads pseudonimizados da mesma pessoa (bancos diferentes)."""
    ids = {c["id"] for c in a["contas"]}
    a["contas"] += [c for c in b["contas"] if c["id"] not in ids]
    a["transacoes"].update(b["transacoes"])
    a["faturas"].update(b.get("faturas", {}))
    a["emprestimos"] += b.get("emprestimos", [])
    a["baixado_em"] = max(a.get("baixado_em") or "", b.get("baixado_em") or "")
    return a


CABECALHO_CONSENTIMENTO = ["participante", "momento", "conexao", "ia_pseudonimizada", "quer_analise", "sandbox",
                           "termo_versao"]


def _migrar_consentimentos(log: Path) -> None:
    """Arquivos antigos não tinham a versão do termo: acrescenta a coluna, vazia nas linhas antigas."""
    if not log.exists():
        return
    with log.open(newline="", encoding="utf-8") as f:
        linhas = list(csv.reader(f))
    if not linhas or "termo_versao" in linhas[0]:
        return
    linhas = [linhas[0] + ["termo_versao"]] + [l + [""] for l in linhas[1:]]
    with log.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(linhas)


def processar(cli: pluggy.Pluggy, item_id: str, opcoes: dict, pasta: Path, sandbox: bool = False,
              limite_s: int = 600) -> dict:
    """Espera a coleta, baixa, pseudonimiza e grava. Devolve um resumo para mostrar."""
    SANDBOX, PASTA = sandbox, pasta
    cli.esperar_item(item_id, mfa="123456" if SANDBOX else None, limite_s=limite_s)
    bruto = cli.baixar(item_id, meses=12)
    p = Pseudonimizador(carregar_chave())
    codigo = p.participante(bruto)
    dados = p.download(bruto)
    del bruto  # o original não vai para o disco
    destino = PASTA / f"{'sandbox' if SANDBOX else 'participante'}_{codigo}.json"
    if destino.exists():
        dados = juntar(pluggy.ler(destino), dados)
    pluggy.salvar(dados, destino)

    log = PASTA / "consentimentos.csv"
    _migrar_consentimentos(log)
    novo = not log.exists()
    with log.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(CABECALHO_CONSENTIMENTO)
        w.writerow([codigo, datetime.now().isoformat(timespec="seconds"), p.letras("conta", item_id, 12),
                    opcoes["ia"], False, SANDBOX,  # quer_analise: opção retirada, coluna mantida pelo formato
                    opcoes.get("termo", "")])
    if opcoes.get("perfil"):
        arq = PASTA / "perfis.csv"
        novo = not arq.exists()
        with arq.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if novo:
                w.writerow(["participante", "perfil", "sandbox"])
            w.writerow([codigo, opcoes["perfil"], SANDBOX])

    ex = extrato.montar([dados])
    return {"codigo": codigo, "contas": len(dados["contas"]), "meses": ex.meses,
            "transacoes": sum(len(v) for v in dados["transacoes"].values()),
            "faltam": ex.bancos_nao_conectados[0]}
