"""Monta o serviço com Google, Telegram e relógio falsos."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from avaliacoes import __main__ as comandos
from avaliacoes import arquivos
from avaliacoes.banco import Banco
from avaliacoes.comum import Perfil
from avaliacoes.google import Google
from avaliacoes.registro import ligar, registro
from avaliacoes.servico import Servico
from avaliacoes.telegram import Telegram
from simulado.demonstracao import RelogioDeTeste
from simulado.google_falso import GoogleFalso
from simulado.telegram_falso import TelegramFalso

SP = ZoneInfo("America/Sao_Paulo")
TOKEN = "123456:TOKEN-DE-TESTE"
SEGREDO, RENOVACAO = "SEGREDO-DE-TESTE", "RENOVACAO-DE-TESTE"
CHAT = 4242
PERFIL = Perfil("roberto", "ChIJc_K1E6kjGZURsByBGtpQWkg", "avaliacoes.json")
GRAVACOES = Path(__file__).resolve().parent.parent / ".local" / "testes"


def sp(dia: int, hora: int = 0, minuto: int = 0, mes: int = 1) -> datetime:
    """Um instante de 2027 no horário de São Paulo."""
    return datetime(2027, mes, dia, hora, minuto, tzinfo=SP).astimezone(timezone.utc)


def crua(n: int, texto: str | None = "Texto de exemplo.", nota: str = "FIVE", quando: datetime | None = None,
         editada: datetime | None = None, **autor) -> dict:
    """Uma avaliação no formato do Google. Sem data, a de número maior é a mais antiga."""
    quando = quando or datetime(2026, 12, 31, 12, tzinfo=timezone.utc) - timedelta(hours=n)
    avaliacao = {
        "reviewId": f"id-{n}",
        "reviewer": autor or {"displayName": f"Exemplo {n}"},
        "starRating": nota,
        "createTime": quando.isoformat().replace("+00:00", "Z"),
        "updateTime": (editada or quando).isoformat().replace("+00:00", "Z"),
    }
    if texto is not None:
        avaliacao["comment"] = texto
    return avaliacao


def paginas(avaliacoes: list[dict], media: float = 4.9, total: int | None = None, por_pagina: int = 50) -> list[dict]:
    lotes = [avaliacoes[i:i + por_pagina] for i in range(0, len(avaliacoes), por_pagina)] or [[]]
    folhas = [{"reviews": lote, "averageRating": media, "totalReviewCount": total or len(avaliacoes),
               "nextPageToken": f"pagina-{i + 2}"} for i, lote in enumerate(lotes)]
    del folhas[-1]["nextPageToken"]
    return folhas


class Caso(unittest.TestCase):
    simulado = False

    def setUp(self):
        GRAVACOES.mkdir(parents=True, exist_ok=True)
        pasta = tempfile.TemporaryDirectory(dir=GRAVACOES)
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.dados, self.saida = self.pasta / "dados", self.pasta / "saida"
        self.dados.mkdir()
        self.saida.mkdir()
        # Sem esperar o disco a cada gravação: aqui não se testa queda de energia.
        sem_espera = mock.patch.object(arquivos.os, "fsync")
        sem_espera.start()
        self.addCleanup(sem_espera.stop)
        self.relogio = RelogioDeTeste(sp(4, 12))
        self.log = io.StringIO()
        ligar(self.relogio, SP, [TOKEN, SEGREDO, RENOVACAO], self.log)
        self.addCleanup(registro.handlers.clear)
        self.google = GoogleFalso(paginas([crua(1), crua(2), crua(3)]))
        self.tg = TelegramFalso(self.relogio, TOKEN, CHAT)
        self.banco = None

    def ligar(self, perfis=(PERFIL,)) -> Servico:
        """Sobe o serviço. Chamar de novo é reiniciar: a memória some, e os arquivos ficam."""
        if self.banco:
            self.banco.fechar()
        self.banco = Banco(self.dados / "decisoes.sqlite")
        self.banco.conexao.execute("PRAGMA synchronous = OFF")
        self.addCleanup(self.banco.fechar)
        google = Google("ID-DE-TESTE", SEGREDO, RENOVACAO, self.relogio, self.google.pedir)
        telegram = Telegram(TOKEN, CHAT, self.relogio, self.simulado, self.tg.pedir)
        self.servico = Servico(list(perfis), google, telegram, self.banco, self.dados, self.saida, self.relogio, SP,
                               self.simulado)
        return self.servico

    def passar(self, vezes: int = 1) -> None:
        for _ in range(vezes):
            self.servico.passo()

    def coletar_agora(self) -> None:
        self.servico.proxima_coleta = self.relogio.agora()
        self.passar()

    def ir_para(self, instante: datetime) -> None:
        """Pula no tempo e deixa o serviço dar uma volta."""
        self.relogio.instante = instante
        self.passar()

    def site(self) -> dict | None:
        arquivo = self.saida / "avaliacoes.json"
        return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else None

    def no_site(self) -> list[str]:
        return [a["autor"] for a in (self.site() or {"avaliacoes": []})["avaliacoes"]]

    def linha(self, n: int):
        return self.banco.do_perfil(next(iter(self.servico.perfis)))[f"id-{n}"]

    def mensagem(self, n: int) -> dict:
        """A mensagem com os botões da avaliação n."""
        return self.tg.mensagens[self.linha(n).mensagens[-1]]

    def rotulos(self, n: int) -> list[str]:
        return [rotulo for rotulo, _ in self.mensagem(n)["botoes"]]

    def tocar(self, n: int, rotulo: str) -> None:
        self.tg.tocar(self.linha(n).mensagens[-1], rotulo)
        self.passar()

    def enviadas(self) -> list[str]:
        return [texto for acao, _, texto, _ in self.tg.historico if acao == "enviou"]


class ComEnv(Caso):
    """Escreve um .env de teste e roda os comandos com ele; o de verdade nunca é lido."""

    def env(self, **valores) -> Path:
        arquivo = self.pasta / "teste.env"
        arquivo.write_text("".join(f"{n}={v}\n" for n, v in valores.items()), encoding="utf-8")
        return arquivo

    def comando(self, *argumentos) -> tuple[int, str]:
        tela = io.StringIO()
        with mock.patch.dict(os.environ, clear=True), contextlib.redirect_stdout(tela), contextlib.redirect_stderr(tela), \
                mock.patch.object(comandos, "Telegram", partial(Telegram, pedir=self.tg.pedir)), \
                mock.patch.object(comandos, "Google", partial(Google, pedir=self.google.pedir)):
            codigo = comandos.principal([str(a) for a in argumentos], self.relogio)
        return codigo, tela.getvalue()
