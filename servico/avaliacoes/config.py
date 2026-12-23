"""Lê o .env, as variáveis de ambiente e a lista de perfis. Nunca mostra um valor."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

from .comum import Falha, Perfil

PASTA = Path(__file__).resolve().parent.parent  # servico/
ENV_DO_PC = PASTA.parent / ".env"
PERFIS = PASTA / "perfis.json"

DO_GOOGLE = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")
DO_TELEGRAM = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
SEM_SEGREDO = ("MODO", "TZ")
NOMES = DO_GOOGLE + DO_TELEGRAM + SEM_SEGREDO


@dataclass(frozen=True)
class Config:
    simulado: bool
    fuso: ZoneInfo
    valores: dict[str, str] = field(repr=False)

    @property
    def chat(self) -> int:
        return int(self.valores["TELEGRAM_CHAT_ID"])

    @property
    def segredos(self) -> list[str]:
        return [self.valores[nome] for nome in DO_GOOGLE + DO_TELEGRAM if self.valores[nome]]


def ler_env(caminho: Path) -> dict[str, str]:
    """Só os nomes conhecidos. Na VPS o arquivo não existe, e os valores vêm do ambiente do contêiner."""
    valores = {}
    if caminho.is_file():
        for linha in caminho.read_text(encoding="utf-8-sig").splitlines():
            nome, igual, valor = linha.partition("=")
            if igual and nome.strip() in NOMES:
                valores[nome.strip()] = valor.strip().strip("\"'")
    return valores


def valores_de(caminho: Path) -> dict[str, str]:
    arquivo = ler_env(caminho)
    return {nome: arquivo.get(nome) or os.environ.get(nome, "") for nome in NOMES}


def exigir(valores: dict[str, str], nomes: tuple[str, ...]) -> None:
    faltam = [nome for nome in nomes if not valores[nome]]
    if faltam:
        raise Falha(f"falta preencher no .env: {', '.join(faltam)}")


def carregar(caminho: Path) -> Config:
    valores = valores_de(caminho)
    exigir(valores, ("MODO", *DO_TELEGRAM))
    if valores["MODO"] not in ("simulado", "real"):
        raise Falha("MODO tem de ser simulado ou real")
    if valores["MODO"] == "real":
        exigir(valores, DO_GOOGLE)
    if not valores["TELEGRAM_CHAT_ID"].lstrip("-").isdecimal():
        raise Falha("TELEGRAM_CHAT_ID tem de ser um número: use o comando quem-sou")
    try:
        fuso = ZoneInfo(valores["TZ"] or "America/Sao_Paulo")
    except (KeyError, ValueError, OSError):
        raise Falha("TZ tem um fuso desconhecido: use America/Sao_Paulo") from None
    return Config(valores["MODO"] == "simulado", fuso, valores)


def ler_perfis(caminho: Path, simulado: bool) -> list[Perfil]:
    perfis = [Perfil(**p) for p in json.loads(caminho.read_text(encoding="utf-8"))]
    if not simulado and any("CONFIRMAR" in p.conta + p.local for p in perfis):
        raise Falha("falta o número da conta e do local do Google em perfis.json")
    return perfis
