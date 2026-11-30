"""Coleta de um participante do piloto: baixa da Pluggy, pseudonimiza na memória e grava."""

import csv
from datetime import datetime
from pathlib import Path

from . import extrato, pluggy
from .pseudonimizar import Pseudonimizador, carregar_chave


def juntar(a: dict, b: dict) -> dict:
    """Junta dois downloads pseudonimizados da mesma pessoa (bancos diferentes)."""
    ids = {c["id"] for c in a["contas"]}
    a["contas"] += [c for c in b["contas"] if c["id"] not in ids]
    a["transacoes"].update(b["transacoes"])
    a["faturas"].update(b.get("faturas", {}))
    a["emprestimos"] += b.get("emprestimos", [])
    a["baixado_em"] = max(a.get("baixado_em") or "", b.get("baixado_em") or "")
    return a


def processar(cli: pluggy.Pluggy, item_id: str, opcoes: dict, pasta: Path, sandbox: bool = False) -> dict:
    """Espera a coleta, baixa, pseudonimiza e grava. Devolve um resumo para mostrar."""
    SANDBOX, PASTA = sandbox, pasta
    cli.esperar_item(item_id, mfa="123456" if SANDBOX else None)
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
    novo = not log.exists()
    with log.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["participante", "momento", "conexao", "ia_pseudonimizada", "quer_analise", "sandbox"])
        w.writerow([codigo, datetime.now().isoformat(timespec="seconds"), p.letras("conta", item_id, 12),
                    opcoes["ia"], opcoes["analise"], SANDBOX])

    ex = extrato.montar([dados])
    return {"codigo": codigo, "contas": len(dados["contas"]), "meses": ex.meses,
            "transacoes": sum(len(v) for v in dados["transacoes"].values()),
            "faltam": ex.bancos_nao_conectados[0]}
