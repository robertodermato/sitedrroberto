"""O SQLite: identificador, decisão, datas e número das mensagens. Nunca texto, nome nem nota.

Decisões:
  pendente      espera Roberto; sem data de envio, ainda falta mandar ao Telegram
  sem_resposta  passou do 25º dia sem decisão; a mensagem perdeu o texto e tem "Ver de novo"
  publicada     aprovada para o site, que mostra as seis mais recentes
  recusada      não está no site
  antiga        já existia na primeira rodada, além das 20 mais recentes; nunca é enviada
  apagada       saiu do Google ou ficou sem texto

enviada_em é a data do envio da mensagem que ainda tem conteúdo do Google. Sem conteúdo, fica vazia.
"""

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .comum import para_data, para_texto

TABELA = """
CREATE TABLE IF NOT EXISTS avaliacoes (
    numero      INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil      TEXT NOT NULL,
    id_google   TEXT NOT NULL,
    decisao     TEXT NOT NULL,
    editada_em  TEXT NOT NULL,
    decidida_em TEXT,
    enviada_em  TEXT,
    mensagens   TEXT NOT NULL DEFAULT '',
    UNIQUE (perfil, id_google)
)
"""


@dataclass(frozen=True)
class Linha:
    numero: int
    perfil: str
    id_google: str
    decisao: str
    editada_em: datetime
    decidida_em: datetime | None
    enviada_em: datetime | None
    mensagens: tuple[int, ...]


def _linha(crua) -> Linha:
    numero, perfil, id_google, decisao, editada, decidida, enviada, mensagens = crua
    return Linha(numero, perfil, id_google, decisao, para_data(editada), para_data(decidida), para_data(enviada),
                 tuple(int(m) for m in mensagens.split(",") if m))


class Banco:
    def __init__(self, caminho: Path):
        self.conexao = sqlite3.connect(caminho, isolation_level=None)
        self.conexao.execute(TABELA)

    def fechar(self) -> None:
        self.conexao.close()

    @contextmanager
    def tudo_ou_nada(self):
        self.conexao.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.conexao.execute("ROLLBACK")
            raise
        self.conexao.execute("COMMIT")

    def do_perfil(self, perfil: str) -> dict[str, Linha]:
        linhas = self.conexao.execute("SELECT * FROM avaliacoes WHERE perfil = ? ORDER BY numero", (perfil,))
        return {linha.id_google: linha for linha in map(_linha, linhas)}

    def por_numero(self, numero: int) -> Linha | None:
        crua = self.conexao.execute("SELECT * FROM avaliacoes WHERE numero = ?", (numero,)).fetchone()
        return _linha(crua) if crua else None

    def criar(self, perfil: str, id_google: str, decisao: str, editada_em: datetime) -> None:
        self.conexao.execute(
            "INSERT INTO avaliacoes (perfil, id_google, decisao, editada_em) VALUES (?, ?, ?, ?)",
            (perfil, id_google, decisao, para_texto(editada_em)),
        )

    def mudar(self, numero: int, **campos) -> None:
        for nome, valor in campos.items():
            if isinstance(valor, datetime):
                campos[nome] = para_texto(valor)
            elif isinstance(valor, (tuple, list)):
                campos[nome] = ",".join(str(m) for m in valor)
        colunas = ", ".join(f"{nome} = ?" for nome in campos)
        self.conexao.execute(f"UPDATE avaliacoes SET {colunas} WHERE numero = ?", (*campos.values(), numero))
