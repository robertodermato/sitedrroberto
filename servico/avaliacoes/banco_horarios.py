"""As tabelas dos horários, no mesmo SQLite das avaliações: pedidos, o que havia antes em cada perfil e lembretes.

Situação do pedido:
  pergunta   espera o toque de Roberto
  mudando    ele confirmou, e o programa está gravando no Google
  feito      a mensagem mostra o resultado, com "Desfazer" por 7 dias
  desfeito   voltou ao que era
  mudou      não dá mais para desfazer: a data mudou depois
  antigo     passaram os 7 dias
  cancelado, vencido, trocado (lembrete repetido em outra mensagem) e sem_efeito (não havia o que mudar)

Situação em cada perfil:
  falta      ainda não gravou
  feito      gravado e conferido na leitura seguinte
  aceito     o Google aceitou, mas ainda não mostra a mudança
  falhou     não deu certo; "Tentar de novo" volta para falta
  desistiu   falhou, e o prazo de tentar de novo acabou
  desfazendo, desfeito e desfeito_aceito: o mesmo caminho, na volta
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from .comum import para_data, para_texto
from .horarios import Marca
from .pedidos import Pedido

TABELAS = """
CREATE TABLE IF NOT EXISTS pedidos_de_horario (
    numero    INTEGER PRIMARY KEY AUTOINCREMENT,
    simulado  INTEGER NOT NULL,
    lembrete  INTEGER NOT NULL,
    acao      TEXT NOT NULL,
    datas     TEXT NOT NULL,
    periodo   INTEGER NOT NULL,
    abre      INTEGER,
    fecha     INTEGER,
    situacao  TEXT NOT NULL,
    mensagem  INTEGER,
    criado_em TEXT NOT NULL,
    mudado_em TEXT
);
CREATE TABLE IF NOT EXISTS mudancas_de_horario (
    pedido         INTEGER NOT NULL,
    perfil         TEXT NOT NULL,
    situacao       TEXT NOT NULL,
    motivo         TEXT NOT NULL DEFAULT '',
    antes          TEXT,
    depois         TEXT,
    em_analise     INTEGER NOT NULL DEFAULT 0,
    outras_mudaram INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (pedido, perfil)
);
CREATE TABLE IF NOT EXISTS lembretes_de_feriado (
    data       TEXT NOT NULL,
    simulado   INTEGER NOT NULL,
    vezes      INTEGER NOT NULL,
    enviado_em TEXT NOT NULL,
    encerrado  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (data, simulado)
);
"""


@dataclass(frozen=True)
class Linha:
    numero: int
    lembrete: bool
    pedido: Pedido
    situacao: str
    mensagem: int | None
    criado_em: datetime
    mudado_em: datetime | None


@dataclass(frozen=True)
class Mudanca:
    perfil: str
    situacao: str
    motivo: str
    antes: list[dict] | None  # as entradas das datas do pedido, como o Google as mandou
    depois: dict[date, Marca | None] | None  # o que as mesmas datas têm de mostrar depois da mudança
    em_analise: bool
    outras_mudaram: bool


@dataclass(frozen=True)
class Lembrete:
    vezes: int
    enviado_em: datetime
    encerrado: bool


def _datas(texto: str) -> tuple[date, ...]:
    return tuple(date.fromisoformat(d) for d in texto.split(","))


def _marcas(texto: str | None) -> dict[date, Marca | None] | None:
    if texto is None:
        return None
    return {date.fromisoformat(dia): None if marca is None else tuple(tuple(faixa) for faixa in marca)
            for dia, marca in json.loads(texto).items()}


def _texto(marcas: dict[date, Marca | None]) -> str:
    return json.dumps({dia.isoformat(): marca for dia, marca in marcas.items()})


class BancoHorarios:
    """Só vê os pedidos do próprio modo: o simulado e o real têm linhas separadas, como nas avaliações."""

    def __init__(self, conexao: sqlite3.Connection, simulado: bool):
        self.conexao, self.simulado = conexao, int(simulado)
        conexao.executescript(TABELAS)

    # ---------- Pedidos ----------

    def criar(self, pedido: Pedido, agora: datetime, lembrete: bool = False) -> int:
        return self.conexao.execute(
            "INSERT INTO pedidos_de_horario (simulado, lembrete, acao, datas, periodo, abre, fecha, situacao, criado_em)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'pergunta', ?)",
            (self.simulado, lembrete, pedido.acao, ",".join(d.isoformat() for d in pedido.datas), pedido.periodo,
             pedido.abre, pedido.fecha, para_texto(agora)),
        ).lastrowid

    def pedido(self, numero: int) -> Linha | None:
        return next(iter(self._pedidos("numero = ?", numero)), None)

    def abertos(self) -> list[Linha]:
        """Os que ainda têm botão e podem vencer."""
        return self._pedidos("situacao IN ('pergunta', 'feito')")

    def _pedidos(self, condicao: str, *valores) -> list[Linha]:
        cruas = self.conexao.execute(
            "SELECT numero, lembrete, acao, datas, periodo, abre, fecha, situacao, mensagem, criado_em, mudado_em"
            f" FROM pedidos_de_horario WHERE simulado = ? AND {condicao} ORDER BY numero", (self.simulado, *valores)).fetchall()
        return [Linha(numero, bool(lembrete), Pedido(acao, _datas(datas), bool(periodo), abre, fecha), situacao, mensagem,
                      para_data(criado), para_data(mudado))
                for numero, lembrete, acao, datas, periodo, abre, fecha, situacao, mensagem, criado, mudado in cruas]

    def mudar(self, numero: int, situacao: str | None = None, mensagem: int | None = None,
              mudado_em: datetime | None = None) -> None:
        self.conexao.execute(
            "UPDATE pedidos_de_horario SET situacao = coalesce(?, situacao), mensagem = coalesce(?, mensagem),"
            " mudado_em = coalesce(?, mudado_em) WHERE numero = ?", (situacao, mensagem, para_texto(mudado_em), numero))

    # ---------- O que muda em cada perfil ----------

    def mudancas(self, pedido: int) -> list[Mudanca]:
        cruas = self.conexao.execute(
            "SELECT perfil, situacao, motivo, antes, depois, em_analise, outras_mudaram FROM mudancas_de_horario"
            " WHERE pedido = ? ORDER BY rowid", (pedido,)).fetchall()
        return [Mudanca(perfil, situacao, motivo, json.loads(antes) if antes else None, _marcas(depois), bool(analise), bool(outras))
                for perfil, situacao, motivo, antes, depois, analise, outras in cruas]

    def escolher(self, pedido: int, perfis: list[str]) -> None:
        self.conexao.executemany("INSERT OR IGNORE INTO mudancas_de_horario (pedido, perfil, situacao) VALUES (?, ?, 'falta')",
                                 [(pedido, perfil) for perfil in perfis])

    def guardar_antes(self, pedido: int, perfil: str, antes: list[dict], depois: dict[date, Marca | None]) -> None:
        """Uma vez só: na repetição de um toque, o que o Google mostra já pode ser a própria mudança."""
        self.conexao.execute(
            "UPDATE mudancas_de_horario SET antes = ?, depois = ? WHERE pedido = ? AND perfil = ? AND antes IS NULL",
            (json.dumps(antes), _texto(depois), pedido, perfil))

    def mudar_perfil(self, pedido: int, perfil: str, situacao: str, motivo: str = "", em_analise: bool = False,
                     outras_mudaram: bool = False) -> None:
        self.conexao.execute(
            "UPDATE mudancas_de_horario SET situacao = ?, motivo = ?, em_analise = ?, outras_mudaram = ?"
            " WHERE pedido = ? AND perfil = ?", (situacao, motivo, em_analise, outras_mudaram, pedido, perfil))

    def esquecer_antes(self, pedido: int) -> None:
        self.conexao.execute("UPDATE mudancas_de_horario SET antes = NULL, depois = NULL WHERE pedido = ?", (pedido,))

    def esquecer_antigos(self, ate: datetime) -> None:
        """O que sobrou de pedido já encerrado."""
        self.conexao.execute("UPDATE mudancas_de_horario SET antes = NULL, depois = NULL WHERE depois IS NOT NULL AND pedido IN"
                             " (SELECT numero FROM pedidos_de_horario WHERE situacao = 'desfeito' AND mudado_em <= ?)", (para_texto(ate),))

    def esperar(self, pedido: int, perfil: str, esperado: dict[date, Marca | None]) -> None:
        self.conexao.execute("UPDATE mudancas_de_horario SET depois = ? WHERE pedido = ? AND perfil = ?",
                             (_texto(esperado), pedido, perfil))

    def ainda_sem_aparecer(self, perfil: str, desde: datetime, menos: int) -> list[tuple[int, Mudanca]]:
        """As mudanças recentes que o Google aceitou e não mostrou, fora as do próprio pedido."""
        numeros = [n for n, in self.conexao.execute(
            "SELECT numero FROM pedidos_de_horario WHERE mudado_em >= ? AND numero <> ? ORDER BY numero", (para_texto(desde), menos))]
        return [(n, m) for n in numeros for m in self.mudancas(n)
                if m.perfil == perfil and m.situacao in ("aceito", "desfeito_aceito") and m.depois]

    # ---------- Lembretes ----------

    def lembrete(self, dia: date) -> Lembrete | None:
        crua = self.conexao.execute("SELECT vezes, enviado_em, encerrado FROM lembretes_de_feriado WHERE data = ? AND simulado = ?",
                                    (dia.isoformat(), self.simulado)).fetchone()
        return Lembrete(crua[0], para_data(crua[1]), bool(crua[2])) if crua else None

    def anotar_lembrete(self, dia: date, agora: datetime) -> None:
        self.conexao.execute(
            "INSERT INTO lembretes_de_feriado (data, simulado, vezes, enviado_em) VALUES (?, ?, 1, ?)"
            " ON CONFLICT (data, simulado) DO UPDATE SET vezes = vezes + 1, enviado_em = excluded.enviado_em",
            (dia.isoformat(), self.simulado, para_texto(agora)))

    def encerrar_lembretes(self, datas: tuple[date, ...]) -> None:
        self.conexao.executemany("UPDATE lembretes_de_feriado SET encerrado = 1 WHERE data = ? AND simulado = ?",
                                 [(dia.isoformat(), self.simulado) for dia in datas])
