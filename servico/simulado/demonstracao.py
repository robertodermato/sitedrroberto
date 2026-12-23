"""Roda o serviço inteiro com Google e Telegram falsos, aprova alguns exemplos e grava o arquivo do site.

Serve para ver o resultado no servidor de teste sem .env e sem internet:
    python -m simulado.demonstracao --pasta .local/demonstracao
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from avaliacoes import config, mensagens
from avaliacoes.banco import Banco
from avaliacoes.google import Google
from avaliacoes.registro import ligar
from avaliacoes.servico import Servico
from avaliacoes.telegram import Telegram

from .google_falso import GoogleFalso
from .telegram_falso import TelegramFalso

TOKEN = "123456:TOKEN-DE-TESTE"
CHAT = 4242
PUBLICAR = ("Exemplo 1", "Exemplo 2", "Exemplo 3", "Exemplo 4", "Usuário do Google", "Exemplo 6", "Exemplo 12")


class RelogioDeTeste:
    """Dormir só adianta o relógio."""

    def __init__(self, agora: datetime):
        self.instante = agora

    def agora(self) -> datetime:
        return self.instante

    def dormir(self, segundos: float) -> None:
        self.instante += timedelta(seconds=segundos)


def principal() -> None:
    leitor = argparse.ArgumentParser(description=__doc__)
    leitor.add_argument("--pasta", type=Path, default=Path(".local/demonstracao"))
    pasta = leitor.parse_args().pasta
    dados, saida = pasta / "dados", pasta / "saida"
    for lugar in (dados, saida):
        lugar.mkdir(parents=True, exist_ok=True)
    (dados / "decisoes.sqlite").unlink(missing_ok=True)
    relogio, fuso = RelogioDeTeste(datetime.now(timezone.utc)), ZoneInfo("America/Sao_Paulo")
    with open(pasta / "servico.log", "w", encoding="utf-8") as log:
        ligar(relogio, fuso, [TOKEN], log)
        falso = TelegramFalso(relogio, TOKEN, CHAT)
        google = Google("ID-DE-TESTE", "SEGREDO-DE-TESTE", "RENOVACAO-DE-TESTE", relogio, GoogleFalso.da_rodada(1).pedir)
        servico = Servico(config.ler_perfis(config.PERFIS, True), google, Telegram(TOKEN, CHAT, relogio, True, falso.pedir),
                          Banco(dados / "decisoes.sqlite"), dados, saida, relogio, fuso, True)
        servico.passo()
        for numero, mensagem in list(falso.mensagens.items()):
            if mensagem["botoes"]:
                # Na segunda parte de um texto longo não há nome: é a do Exemplo 2.
                publica = any(nome in mensagem["texto"].split("\n") for nome in PUBLICAR) or "(continuação)" in mensagem["texto"]
                falso.tocar(numero, mensagens.PUBLICAR if publica else mensagens.NAO_PUBLICAR)
        servico.passo()
        servico.banco.fechar()
    print(f"Arquivo do site: {saida / 'avaliacoes.json'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    principal()
