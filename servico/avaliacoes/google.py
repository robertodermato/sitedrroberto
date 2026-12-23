"""Tudo o que fala com o Google mora aqui. Para trocar a API v4 pela nova, só este arquivo muda."""

import base64
import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from http.client import HTTPException
from urllib.parse import urlencode

from . import rede
from .comum import Avaliacao, Coleta, Falha, Perfil, Relogio, para_data

URL_PERMISSAO = "https://accounts.google.com/o/oauth2/v2/auth"
URL_CHAVE = "https://oauth2.googleapis.com/token"
URL_CONTAS = "https://mybusinessaccountmanagement.googleapis.com/v1/accounts"
URL_LOCAIS = "https://mybusinessbusinessinformation.googleapis.com/v1/{conta}/locations"
URL_AVALIACOES = "https://mybusiness.googleapis.com/v4/{conta}/{local}/reviews"
ESCOPO = "https://www.googleapis.com/auth/business.manage"

# O máximo que cada lista aceita por página.
CONTAS_POR_PAGINA = 20
LOCAIS_POR_PAGINA = 100
POR_PAGINA = 50
MAXIMO_DE_PAGINAS = 400

FORMATO_ERRADO = (KeyError, TypeError, ValueError, AttributeError)

NOTAS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}
ANONIMO = "Usuário do Google"

TRADUZIDO = "(Translated by Google)"
ORIGINAL = "(Original)"


class FalhaGoogle(Falha):
    """O Google respondeu e recusou."""

    def __init__(self, motivo: str, codigo: int, nome: str):
        super().__init__(motivo)
        self.codigo, self.nome = codigo, nome


@dataclass(frozen=True)
class Contagem:
    """Só números: é o que o comando conferir mostra."""

    media: float
    total: int
    lidas: int
    com_texto: int
    anonimas: int
    com_traducao: int
    com_original: int
    respondidas: int
    editada_na_criacao: int
    editada_na_resposta: int

    @property
    def so_estrelas(self) -> int:
        return self.lidas - self.com_texto

    @property
    def editada_em_outra_data(self) -> int:
        return self.respondidas - self.editada_na_criacao - self.editada_na_resposta


def so_o_original(texto: str) -> str:
    """Tira a tradução do Google, de que a documentação não fala.

    Medido em 23/12/2026: de 551 textos, 550 trazem "(Translated by Google)" e 2 trazem "(Original)".
    """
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


def editada_na_resposta(avaliacao: Avaliacao, crua: dict) -> bool:
    resposta = para_data(crua["reviewReply"].get("updateTime"))
    return bool(resposta) and abs(avaliacao.editada_em - resposta) <= timedelta(minutes=1)


class Google:
    def __init__(self, id_cliente: str, segredo: str, chave_de_renovacao: str, relogio: Relogio, pedir=rede.pedir):
        self._cliente = {"client_id": id_cliente, "client_secret": segredo}
        self._renovacao = chave_de_renovacao
        self.relogio, self._pedir = relogio, pedir
        # Conta e local de cada place_id. Só na memória: não vão para o banco, o log nem a tela.
        self._lugares: dict[str, tuple[str, str]] = {}

    # ---------- Avaliações ----------

    def coletar(self, perfil: Perfil) -> Coleta:
        """Todas as avaliações do perfil. Se uma página falhar, a coleta inteira falha."""
        inicio = self.relogio.agora()
        media, total, lidas = self._ler(perfil)
        return Coleta(inicio, media, total, {avaliacao.id: avaliacao for avaliacao, _ in lidas})

    def contar(self, perfil: Perfil) -> Contagem:
        """Os números do comando conferir, contados no que o Google mandou, antes de tirar a tradução."""
        media, total, lidas = self._ler(perfil)
        textos = [crua.get("comment") or "" for _, crua in lidas]
        respondidas = [(avaliacao, crua) for avaliacao, crua in lidas if crua.get("reviewReply")]
        editadas = [(avaliacao, crua) for avaliacao, crua in respondidas if avaliacao.foi_editada]
        return Contagem(
            media=media,
            total=total,
            lidas=len(lidas),
            com_texto=sum(bool(avaliacao.texto) for avaliacao, _ in lidas),
            anonimas=sum(avaliacao.autor == ANONIMO for avaliacao, _ in lidas),
            com_traducao=sum(TRADUZIDO in texto for texto in textos),
            com_original=sum(ORIGINAL in texto for texto in textos),
            respondidas=len(respondidas),
            editada_na_criacao=len(respondidas) - len(editadas),
            editada_na_resposta=sum(editada_na_resposta(avaliacao, crua) for avaliacao, crua in editadas),
        )

    def _ler(self, perfil: Perfil) -> tuple[float, int, list[tuple[Avaliacao, dict]]]:
        """Média, total e cada avaliação, pronta e como o Google mandou."""
        cabecalhos = {"Authorization": f"Bearer {self._chave()}"}
        conta, local = self._achar(perfil, cabecalhos)
        lidas: dict[str, tuple[Avaliacao, dict]] = {}
        media = total = None
        try:
            for dados in self._paginas("a lista de avaliações", URL_AVALIACOES.format(conta=conta, local=local),
                                       {"pageSize": POR_PAGINA, "orderBy": "updateTime desc"}, cabecalhos):
                media = dados.get("averageRating", media)
                total = dados.get("totalReviewCount", total)
                for crua in dados.get("reviews") or []:
                    avaliacao = ler_avaliacao(crua)
                    lidas[avaliacao.id] = avaliacao, crua
        except FalhaGoogle as falha:
            if falha.codigo in (403, 404):
                del self._lugares[perfil.place_id]  # os números podem ter mudado: a tentativa seguinte procura de novo
            raise
        except FORMATO_ERRADO:
            raise Falha("o Google mandou uma avaliação em formato desconhecido") from None
        if not lidas or media is None or total is None:
            raise Falha("o Google respondeu sem nenhuma avaliação")
        return media, total, list(lidas.values())

    # ---------- Perfil ----------

    def _achar(self, perfil: Perfil, cabecalhos: dict) -> tuple[str, str]:
        if perfil.place_id not in self._lugares:
            self._lugares.update(self._procurar(cabecalhos))
        if perfil.place_id not in self._lugares:
            raise Falha(f"o perfil {perfil.chave} não está na conta do Google que deu a autorização")
        return self._lugares[perfil.place_id]

    def _procurar(self, cabecalhos: dict) -> dict[str, tuple[str, str]]:
        """Conta e local de cada place_id que a conta autorizada administra."""
        achados: dict[str, tuple[str, str]] = {}
        try:
            contas = [_nome(conta, "accounts")
                      for dados in self._paginas("a lista de contas", URL_CONTAS, {"pageSize": CONTAS_POR_PAGINA}, cabecalhos)
                      for conta in dados.get("accounts") or []]
            for conta in contas:
                for dados in self._paginas("a lista de locais", URL_LOCAIS.format(conta=conta),
                                           {"readMask": "name,metadata", "pageSize": LOCAIS_POR_PAGINA}, cabecalhos):
                    for local in dados.get("locations") or []:
                        place_id = (local.get("metadata") or {}).get("placeId")
                        if place_id:  # local que não está no mapa vem sem ele
                            achados.setdefault(place_id, (conta, _nome(local, "locations")))
        except FORMATO_ERRADO:
            raise Falha("o Google mandou a lista de contas ou de locais em formato desconhecido") from None
        return achados

    # ---------- Autorização ----------

    def pedido_de_permissao(self, retorno: str, state: str, verificador: str) -> str:
        """O endereço em que Roberto permite o acesso. O verificador fica no PC, e só o resumo dele vai (PKCE)."""
        desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
        return f"{URL_PERMISSAO}?" + urlencode({
            "client_id": self._cliente["client_id"],
            "redirect_uri": retorno,
            "response_type": "code",
            "scope": ESCOPO,
            "state": state,
            "code_challenge": desafio,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
        })

    def trocar_codigo(self, codigo: str, retorno: str, verificador: str) -> str:
        """Troca o código do navegador pela chave de renovação."""
        dados = self._pedir_chave("a autorização", {"grant_type": "authorization_code", "code": codigo,
                                                    "redirect_uri": retorno, "code_verifier": verificador})
        if ESCOPO not in str(dados.get("scope")).split():
            raise Falha("a autorização veio sem o acesso ao perfil no Google")
        chave = dados.get("refresh_token")
        if not isinstance(chave, str) or not re.fullmatch(r"[!-~]+", chave):
            raise Falha("a autorização veio sem a chave de renovação")
        return chave

    # ---------- Pedidos ----------

    def _chave(self) -> str:
        try:
            dados = self._pedir_chave("o pedido da chave de acesso",
                                      {"grant_type": "refresh_token", "refresh_token": self._renovacao})
        except FalhaGoogle as falha:
            if falha.nome == "invalid_grant":
                raise Falha("o Google recusou a chave de renovação (invalid_grant): rode o comando autorizar de novo") from None
            raise
        if not dados.get("access_token"):
            raise Falha("o Google não entregou a chave de acesso")
        return dados["access_token"]

    def _pedir_chave(self, o_que: str, campos: dict) -> dict:
        corpo = urlencode(self._cliente | campos).encode()
        return self._chamar(o_que, "POST", URL_CHAVE, corpo, {"Content-Type": "application/x-www-form-urlencoded"})

    def _paginas(self, o_que: str, endereco: str, filtros: dict, cabecalhos: dict) -> Iterator[dict]:
        """Cada página de uma lista, até a última."""
        vistas = set()
        while True:
            dados = self._chamar(o_que, "GET", f"{endereco}?{urlencode(filtros)}", None, cabecalhos)
            yield dados
            pagina = dados.get("nextPageToken")
            if not pagina:
                return
            if pagina in vistas or len(vistas) >= MAXIMO_DE_PAGINAS:
                raise Falha(f"{o_que} do Google não termina")
            vistas.add(pagina)
            filtros = filtros | {"pageToken": pagina}

    def _chamar(self, o_que: str, metodo: str, url: str, corpo: bytes | None, cabecalhos: dict) -> dict:
        try:
            codigo, dados = self._pedir(metodo, url, corpo, cabecalhos)
        except (OSError, HTTPException):
            raise Falha("o Google não respondeu") from None
        if codigo == 200:
            return dados
        erro = dados.get("error")
        nome = erro.get("status") if isinstance(erro, dict) else erro
        nome = nome if isinstance(nome, str) and re.fullmatch(r"[A-Za-z_]{1,40}", nome) else "sem detalhe"
        raise FalhaGoogle(f"o Google recusou {o_que} (código {codigo}, {nome})", codigo, nome)


def _nome(recurso: dict, tipo: str) -> str:
    """O nome que entra no endereço seguinte, como accounts/1 ou locations/2."""
    if not re.fullmatch(rf"{tipo}/\w+", recurso["name"]):
        raise ValueError
    return recurso["name"]
