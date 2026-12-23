"""Comandos: rodar, quem-sou e saude."""

import argparse
import os
import signal
import sys
from pathlib import Path

from . import config
from .banco import Banco
from .comum import Falha, Relogio, resumo
from .google import Google
from .registro import ligar, registro
from .servico import Servico, saudavel
from .telegram import Telegram


def rodar(opcoes, relogio: Relogio) -> int:
    c = config.carregar(opcoes.env)
    perfis = config.ler_perfis(config.PERFIS, c.simulado)
    ligar(relogio, c.fuso, c.segredos)
    if c.simulado:
        from simulado.google_falso import GoogleFalso

        google = Google("", "", "", relogio, GoogleFalso.da_rodada(opcoes.rodada).pedir)
        registro.info("Modo simulado: Google falso, rodada %d.", opcoes.rodada)
    else:
        google = Google(*(c.valores[nome] for nome in config.DO_GOOGLE), relogio)
    telegram = Telegram(c.valores["TELEGRAM_BOT_TOKEN"], c.chat, relogio, c.simulado)
    opcoes.dados.mkdir(parents=True, exist_ok=True)
    opcoes.saida.mkdir(parents=True, exist_ok=True)
    banco = Banco(opcoes.dados / "decisoes.sqlite")
    Servico(perfis, google, telegram, banco, opcoes.dados, opcoes.saida, relogio, c.fuso, c.simulado).rodar()
    return 0


def quem_sou(opcoes, relogio: Relogio) -> int:
    valores = config.valores_de(opcoes.env)
    config.exigir(valores, ("TELEGRAM_BOT_TOKEN",))
    telegram = Telegram(valores["TELEGRAM_BOT_TOKEN"], None, relogio)
    print("Mande /start para @rezende_avaliacoes_bot no Telegram. Esperando...", flush=True)
    achados = {}
    while not achados:
        # Sem confirmar nada: quem mandou /start antes também aparece.
        for novidade in telegram.novidades(5):
            mensagem = novidade.get("message") or {}
            chat = mensagem.get("chat") or {}
            if chat.get("type") == "private" and (mensagem.get("text") or "").startswith("/start"):
                achados[chat["id"]] = chat.get("first_name", "")
        relogio.dormir(1)
    for numero, nome in achados.items():
        print(f"TELEGRAM_CHAT_ID={numero}   ({nome})")
    if len(achados) > 1:
        print("Mais de uma pessoa mandou /start: use só o número que está ao lado do seu nome.")
    return 0


def saude(opcoes, relogio: Relogio) -> int:
    boa = saudavel(opcoes.dados, relogio.agora())
    print("saudável" if boa else "sem execução boa nas últimas 26 horas")
    return 0 if boa else 1


def principal(argumentos: list[str] | None = None, relogio: Relogio | None = None) -> int:
    leitor = argparse.ArgumentParser(prog="python -m avaliacoes", description=__doc__)
    comandos = leitor.add_subparsers(required=True, metavar="comando")
    for nome, funcao, ajuda in (
        ("rodar", rodar, "sobe o serviço e fica no ar"),
        ("quem-sou", quem_sou, "mostra o número do chat de quem mandou /start ao bot"),
        ("saude", saude, "confere se houve execução boa nas últimas 26 horas"),
    ):
        comando = comandos.add_parser(nome, help=ajuda)
        comando.set_defaults(funcao=funcao)
        if nome != "saude":
            comando.add_argument("--env", type=Path, default=config.ENV_DO_PC, help="arquivo .env")
        if nome != "quem-sou":
            comando.add_argument("--dados", type=Path, default=Path("/dados"), help="pasta do banco")
        if nome == "rodar":
            comando.add_argument("--saida", type=Path, default=Path("/saida"), help="pasta do arquivo do site")
            comando.add_argument("--rodada", type=int, choices=(1, 2), default=1,
                                 help="só no simulado: 2 traz uma avaliação nova, uma editada e uma apagada")
    opcoes = leitor.parse_args(argumentos)
    try:
        return opcoes.funcao(opcoes, relogio or Relogio())
    except Exception as erro:
        # Sem o rastro do erro na tela: ele pode trazer o endereço com o token.
        print(f"Erro: {resumo(erro)}.", file=sys.stderr)
        return 2 if isinstance(erro, Falha) else 1


if __name__ == "__main__":
    for tela in (sys.stdout, sys.stderr):
        tela.reconfigure(errors="replace")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker stop
    if os.name == "nt":
        signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C encerra na hora, sem esperar a consulta ao Telegram
    sys.exit(principal())
