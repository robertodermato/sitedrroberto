"""O que várias partes usam: relógio, falha com motivo, avaliação e datas em texto."""

import time
from dataclasses import dataclass
from datetime import datetime, timezone


class Falha(Exception):
    """Falha com motivo que pode ir para o log e para o Telegram: nunca leva segredo nem conteúdo."""


class Relogio:
    def agora(self) -> datetime:
        return datetime.now(timezone.utc)

    def dormir(self, segundos: float) -> None:
        time.sleep(segundos)


@dataclass(frozen=True)
class Perfil:
    chave: str
    place_id: str
    arquivo: str | None = None  # sem ele, fica fora das avaliações e do site: só entra nos horários
    nome: str = ""  # como aparece nas mensagens dos horários; sem ele, fica fora dos horários

    @property
    def link(self) -> str:
        return f"https://search.google.com/local/reviews?placeid={self.place_id}"


@dataclass(frozen=True)
class Avaliacao:
    id: str
    autor: str
    nota: int
    texto: str
    criada_em: datetime
    editada_em: datetime

    @property
    def foi_editada(self) -> bool:
        return (self.editada_em - self.criada_em).total_seconds() > 60


@dataclass(frozen=True)
class Coleta:
    """O que o Google respondeu. Vive só na memória."""

    quando: datetime
    media: float
    total: int
    avaliacoes: dict[str, Avaliacao]


def para_texto(quando: datetime | None) -> str | None:
    return quando.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if quando else None


def para_data(texto: str | None) -> datetime | None:
    return datetime.fromisoformat(texto).astimezone(timezone.utc) if texto else None


def resumo(erro: BaseException) -> str:
    """Motivo de um erro, sem a mensagem original: ela pode trazer token ou texto de avaliação."""
    if isinstance(erro, Falha):
        return str(erro)
    trilha = erro.__traceback__
    while trilha and trilha.tb_next:
        trilha = trilha.tb_next
    onde = ""
    if trilha:
        arquivo = trilha.tb_frame.f_code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
        onde = f" em {arquivo}:{trilha.tb_lineno}"
    return f"erro interno do programa ({type(erro).__name__}{onde})"
