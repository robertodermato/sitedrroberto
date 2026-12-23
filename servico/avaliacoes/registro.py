"""Log na tela, com a hora de São Paulo e sem segredo."""

import logging
import re
import sys
from datetime import tzinfo

from .comum import Relogio

registro = logging.getLogger("avaliacoes")

# O endereço da API do Telegram traz o token: /bot<número>:<segredo>/
TOKEN_NO_ENDERECO = re.compile(r"bot\d+:[\w-]+")


class SemSegredo(logging.Filter):
    """Segunda proteção: as mensagens já são escritas sem segredo e sem conteúdo."""

    def __init__(self, segredos: list[str]):
        super().__init__()
        self.segredos = sorted((s for s in segredos if s), key=len, reverse=True)

    def filter(self, linha: logging.LogRecord) -> bool:
        texto = TOKEN_NO_ENDERECO.sub("bot[token]", linha.getMessage())
        for segredo in self.segredos:
            texto = texto.replace(segredo, "[segredo]")
        linha.msg, linha.args = texto, None
        # O rastro de um erro repete a mensagem dele, que pode ter o endereço ou o texto.
        linha.exc_info = linha.exc_text = linha.stack_info = None
        return True


class ComHora(logging.Formatter):
    def __init__(self, relogio: Relogio, fuso: tzinfo):
        super().__init__("%(asctime)s %(levelname)s %(message)s")
        self.relogio, self.fuso = relogio, fuso

    def formatTime(self, linha, datefmt=None):
        return self.relogio.agora().astimezone(self.fuso).strftime("%d/%m/%Y %H:%M:%S")


def ligar(relogio: Relogio, fuso: tzinfo, segredos: list[str], destino=None) -> logging.Handler:
    saida = logging.StreamHandler(destino or sys.stdout)
    saida.setFormatter(ComHora(relogio, fuso))
    saida.addFilter(SemSegredo(segredos))
    registro.handlers = [saida]
    registro.setLevel(logging.INFO)
    registro.propagate = False
    return saida
