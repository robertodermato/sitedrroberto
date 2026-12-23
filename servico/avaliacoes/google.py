"""Tudo o que fala com o Google mora aqui. Para trocar a API v4 pela nova, só este arquivo muda."""

import re
from http.client import HTTPException
from urllib.parse import urlencode

from . import rede
from .comum import Avaliacao, Coleta, Falha, Perfil, Relogio, para_data

URL_CHAVE = "https://oauth2.googleapis.com/token"
URL_AVALIACOES = "https://mybusiness.googleapis.com/v4/accounts/{conta}/locations/{local}/reviews"
POR_PAGINA = 50
MAXIMO_DE_PAGINAS = 400

NOTAS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}
ANONIMO = "Usuário do Google"

TRADUZIDO = "(Translated by Google)"
ORIGINAL = "(Original)"


def so_o_original(texto: str) -> str:
    """Tira a tradução do Google. [CONFIRMAR] na primeira resposta real: a documentação não fala dela."""
    if TRADUZIDO not in texto:
        return texto.strip()
    antes, _, depois = texto.partition(TRADUZIDO)
    original = depois.partition(ORIGINAL)[2] if ORIGINAL in depois else antes
    # Tradução sem o original ao lado: fica como veio, para Roberto ver e decidir.
    return original.strip() or texto.strip()


def ler_avaliacao(crua: dict) -> Avaliacao:
    autor = crua.get("reviewer") or {}
    nome = "" if autor.get("isAnonymous") else (autor.get("displayName") or "").strip()
    editada = para_data(crua["updateTime"])
    return Avaliacao(
        id=crua["reviewId"],
        autor=nome or ANONIMO,
        nota=NOTAS.get(crua.get("starRating"), 0),
        texto=so_o_original(crua.get("comment") or ""),
        criada_em=para_data(crua.get("createTime")) or editada,
        editada_em=editada,
    )


class Google:
    def __init__(self, id_cliente: str, segredo: str, chave_de_renovacao: str, relogio: Relogio, pedir=rede.pedir):
        self.credenciais = {
            "client_id": id_cliente,
            "client_secret": segredo,
            "refresh_token": chave_de_renovacao,
            "grant_type": "refresh_token",
        }
        self.relogio, self._pedir = relogio, pedir

    def coletar(self, perfil: Perfil) -> Coleta:
        """Todas as avaliações do perfil. Se uma página falhar, a coleta inteira falha."""
        inicio = self.relogio.agora()
        cabecalhos = {"Authorization": f"Bearer {self._chave()}"}
        endereco = URL_AVALIACOES.format(conta=perfil.conta, local=perfil.local)
        avaliacoes: dict[str, Avaliacao] = {}
        media = total = None
        pagina, vistas = None, set()
        while True:
            filtros = {"pageSize": POR_PAGINA, "orderBy": "updateTime desc"}
            if pagina:
                filtros["pageToken"] = pagina
            dados = self._chamar("GET", f"{endereco}?{urlencode(filtros)}", None, cabecalhos)
            media = dados.get("averageRating", media)
            total = dados.get("totalReviewCount", total)
            try:
                for crua in dados.get("reviews") or []:
                    avaliacao = ler_avaliacao(crua)
                    avaliacoes[avaliacao.id] = avaliacao
            except (KeyError, TypeError, ValueError, AttributeError):
                raise Falha("o Google mandou uma avaliação em formato desconhecido") from None
            pagina = dados.get("nextPageToken")
            if not pagina:
                break
            if pagina in vistas or len(vistas) >= MAXIMO_DE_PAGINAS:
                raise Falha("a lista de avaliações do Google não termina")
            vistas.add(pagina)
        if not avaliacoes or media is None or total is None:
            raise Falha("o Google respondeu sem nenhuma avaliação")
        return Coleta(inicio, media, total, avaliacoes)

    def _chave(self) -> str:
        corpo = urlencode(self.credenciais).encode()
        dados = self._chamar("POST", URL_CHAVE, corpo, {"Content-Type": "application/x-www-form-urlencoded"})
        if not dados.get("access_token"):
            raise Falha("o Google não entregou a chave de acesso")
        return dados["access_token"]

    def _chamar(self, metodo: str, url: str, corpo: bytes | None, cabecalhos: dict) -> dict:
        try:
            codigo, dados = self._pedir(metodo, url, corpo, cabecalhos)
        except (OSError, HTTPException):
            raise Falha("o Google não respondeu") from None
        if codigo == 200:
            return dados
        erro = dados.get("error")
        nome = erro.get("status") if isinstance(erro, dict) else erro
        nome = nome if isinstance(nome, str) and re.fullmatch(r"[A-Za-z_]{1,40}", nome) else "sem detalhe"
        if nome == "invalid_grant":
            raise Falha("o Google recusou a chave de renovação (invalid_grant), e é preciso gerar outra")
        raise Falha(f"o Google recusou o pedido (código {codigo}, {nome})")
