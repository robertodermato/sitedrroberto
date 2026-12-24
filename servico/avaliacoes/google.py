"""Tudo o que fala com o Google mora aqui. Para trocar a API v4 pela nova, só este arquivo muda."""

import base64
import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from http.client import HTTPException
from urllib.parse import urlencode

from . import rede
from .comum import Avaliacao, Coleta, Falha, Perfil, Relogio, para_data
from .horarios import Entrada, Horarios, Marca

URL_PERMISSAO = "https://accounts.google.com/o/oauth2/v2/auth"
URL_CHAVE = "https://oauth2.googleapis.com/token"
URL_CONTAS = "https://mybusinessaccountmanagement.googleapis.com/v1/accounts"
URL_LOCAIS = "https://mybusinessbusinessinformation.googleapis.com/v1/{conta}/locations"
URL_AVALIACOES = "https://mybusiness.googleapis.com/v4/{conta}/{local}/reviews"
URL_HORARIOS = "https://mybusinessbusinessinformation.googleapis.com/v1/{local}"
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

SEMANA = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
DIA_INTEIRO = 24 * 60
# As recusas de horário que a documentação lista, em português. As outras vão com o nome que o Google deu.
RECUSAS_DE_HORARIO = {
    "SPECIAL_HOURS_SET_WITHOUT_REGULAR_HOURS": "o perfil não tem horário da semana",
    "OVERLAPPED_SPECIAL_HOURS": "há datas repetidas na lista",
    "INVALID_TIME_SCHEDULE": "o horário não vale",
    "INVALID_HOURS_VALUE": "o horário não vale",
}


class FalhaGoogle(Falha):
    """O Google respondeu e recusou."""

    def __init__(self, motivo: str, codigo: int, nome: str, razao: str = ""):
        super().__init__(motivo)
        self.codigo, self.nome, self.razao = codigo, nome, razao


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


def ler_horarios(cru: dict) -> Horarios:
    semana: dict[int, list] = {}
    for periodo in (cru.get("regularHours") or {}).get("periods") or []:
        abre, fecha = SEMANA.index(periodo["openDay"]), SEMANA.index(periodo["closeDay"])
        faixa = _faixa(periodo, (fecha - abre) % 7)
        semana.setdefault(abre, []).append(faixa)
    return Horarios(
        semana={dia: tuple(sorted(faixas)) for dia, faixas in semana.items()},
        entradas=tuple(ler_entrada(e) for e in (cru.get("specialHours") or {}).get("specialHourPeriods") or []),
        em_analise=bool((cru.get("metadata") or {}).get("hasPendingEdits")),
        funcionando=(cru.get("openInfo") or {}).get("status", "OPEN") == "OPEN",
    )


def ler_entrada(crua: dict) -> Entrada:
    dia = _dia(crua["startDate"])
    if crua.get("closed"):
        return Entrada(dia, None, crua)
    return Entrada(dia, _faixa(crua, (_dia(crua["endDate"]) - dia).days if crua.get("endDate") else 0), crua)


def lista_inteira(lidos: Horarios, muda: dict[date, Marca | None]) -> list[dict]:
    """As entradas das outras datas, como vieram, e as que o pedido muda."""
    ficam = [entrada.crua for entrada in lidos.entradas if entrada.dia not in muda]
    return ficam + [nova for dia, marca in muda.items() for nova in novas_entradas(dia, marca)]


def novas_entradas(dia: date, marca: Marca | None) -> list[dict]:
    """A data como o Google a recebe. Sem marcação, a data não entra na lista."""
    if marca is None:
        return []
    comeco = {"startDate": {"year": dia.year, "month": dia.month, "day": dia.day}}
    return [comeco | {"openTime": _hora(abre), "closeTime": _hora(fecha)} for abre, fecha in marca] or [comeco | {"closed": True}]


def _dia(crua: dict) -> date:
    return date(crua["year"], crua["month"], crua["day"])


def _faixa(crua: dict, dias_depois: int) -> tuple[int, int]:
    """Abre e fecha, em minutos. A documentação manda 00:00 como {}."""
    abre, fecha = ((crua.get(campo) or {}).get("hours", 0) * 60 + (crua.get(campo) or {}).get("minutes", 0)
                   for campo in ("openTime", "closeTime"))
    fecha += DIA_INTEIRO * dias_depois
    return abre, fecha if fecha > abre else fecha + DIA_INTEIRO


def _hora(minutos: int) -> dict:
    return {nome: valor for nome, valor in (("hours", minutos // 60), ("minutes", minutos % 60)) if valor}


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

    # ---------- Horários ----------

    def horarios(self, perfil: Perfil) -> Horarios:
        dados = self._no_local(perfil, "a leitura dos horários", "GET",
                               {"readMask": "name,regularHours,specialHours,openInfo,metadata"})
        try:
            return ler_horarios(dados)
        except FORMATO_ERRADO:
            raise Falha("o Google mandou os horários em formato desconhecido") from None

    def mudar_datas(self, perfil: Perfil, entradas: list[dict], ensaio: bool) -> None:
        """Manda a lista inteira de datas marcadas, e nenhum outro campo do perfil. No ensaio, o Google só confere."""
        filtros = {"updateMask": "specialHours"} | ({"validateOnly": "true"} if ensaio else {})
        self._no_local(perfil, "a mudança do horário", "PATCH", filtros, {"specialHours": {"specialHourPeriods": entradas}})

    def _no_local(self, perfil: Perfil, o_que: str, metodo: str, filtros: dict, corpo: dict | None = None) -> dict:
        cabecalhos = {"Authorization": f"Bearer {self._chave()}"}
        _, local = self._achar(perfil, cabecalhos)
        if corpo is not None:
            cabecalhos["Content-Type"] = "application/json"
        try:
            return self._chamar(o_que, metodo, f"{URL_HORARIOS.format(local=local)}?{urlencode(filtros)}",
                                json.dumps(corpo).encode() if corpo is not None else None, cabecalhos)
        except FalhaGoogle as falha:
            if falha.codigo in (403, 404):
                self._lugares.pop(perfil.place_id, None)  # como nas avaliações: a tentativa seguinte procura de novo
            if falha.razao:
                detalhe = RECUSAS_DE_HORARIO.get(falha.razao, falha.razao)
                raise FalhaGoogle(f"o Google recusou {o_que}: {detalhe}", falha.codigo, falha.nome, falha.razao) from None
            raise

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
        raise FalhaGoogle(f"o Google recusou {o_que} (código {codigo}, {nome})", codigo, nome, _razao(erro))


def _razao(erro) -> str:
    """O nome da recusa, como OVERLAPPED_SPECIAL_HOURS, quando o Google o manda nos detalhes."""
    detalhes = erro.get("details") if isinstance(erro, dict) else None
    for detalhe in detalhes if isinstance(detalhes, list) else []:
        razao = detalhe.get("reason") if isinstance(detalhe, dict) else None
        if isinstance(razao, str) and re.fullmatch(r"[A-Z_]{1,60}", razao):
            return razao
    return ""


def _nome(recurso: dict, tipo: str) -> str:
    """O nome que entra no endereço seguinte, como accounts/1 ou locations/2."""
    if not re.fullmatch(rf"{tipo}/\w+", recurso["name"]):
        raise ValueError
    return recurso["name"]
