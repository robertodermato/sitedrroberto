"""Google falso: responde aos mesmos endereços do verdadeiro. As avaliações vêm dos arquivos desta pasta."""

import base64
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

PASTA = Path(__file__).resolve().parent
PERFIS = PASTA.parent / "perfis.json"

CONTAS = "mybusinessaccountmanagement.googleapis.com/v1/accounts"
LOCAIS = re.compile(r"mybusinessbusinessinformation\.googleapis\.com/v1/(accounts/\d+)/locations")
AVALIACOES = re.compile(r"mybusiness\.googleapis\.com/v4/(accounts/\d+)/(locations/\d+)/reviews")
ESCOPO = "https://www.googleapis.com/auth/business.manage"


def local(numero: int, place_id: str | None = None) -> dict:
    """Um local como na lista do Google. O que não está no mapa vem sem place_id."""
    return {"name": f"locations/{numero}", "metadata": {"placeId": place_id} if place_id else {}}


def contas_inventadas() -> dict[str, list[dict]]:
    """Os perfis do perfis.json ficam na segunda conta, depois da primeira página."""
    perfis = json.loads(PERFIS.read_text(encoding="utf-8"))
    return {
        "accounts/900000000000000001": [local(800000000000000001, "lugar-de-exemplo-1")],
        "accounts/900000000000000002": [local(800000000000000002)]
        + [local(800000000000000003 + i, perfil["place_id"]) for i, perfil in enumerate(perfis)],
    }


class GoogleFalso:
    def __init__(self, paginas: list[dict]):
        self.paginas = paginas
        self.contas = contas_inventadas()
        self.pedidos: list[tuple[str, str]] = []
        self.formularios: list[dict[str, str]] = []  # o que chegou em /token
        self.erro = None  # um OSError, ou (código, resposta)
        self.recusa_das_avaliacoes = None  # (código, resposta), só para a lista de avaliações
        # Resposta a um código do navegador, e o desafio do PKCE que veio no pedido de permissão.
        self.autorizacao = {"access_token": "ACESSO-DE-TESTE", "expires_in": 3599, "token_type": "Bearer", "scope": ESCOPO,
                            "refresh_token": "1//0RENOVACAO-NOVA-DE-TESTE"}
        self.desafio = None

    @classmethod
    def da_rodada(cls, rodada: int) -> "GoogleFalso":
        arquivos = sorted(PASTA.glob(f"rodada_{rodada}_pagina_*.json"))
        return cls([json.loads(a.read_text(encoding="utf-8")) for a in arquivos])

    def pedir(self, metodo, url, corpo=None, cabecalhos=None, espera=30):
        self.pedidos.append((metodo, url))
        if isinstance(self.erro, OSError):
            raise self.erro
        if self.erro:
            return self.erro
        partes = urlsplit(url)
        endereco, filtros = partes.netloc + partes.path, dict(parse_qsl(partes.query))
        if (metodo, endereco) == ("POST", "oauth2.googleapis.com/token"):
            return self._token(dict(parse_qsl(corpo.decode())))
        if (cabecalhos or {}).get("Authorization") != "Bearer ACESSO-DE-TESTE":
            return 401, {"error": {"status": "UNAUTHENTICATED"}}
        if endereco == CONTAS:
            return self._uma_por_pagina("accounts", [{"name": nome} for nome in self.contas], filtros, 20)
        if achado := LOCAIS.fullmatch(endereco):
            if filtros.get("readMask") != "name,metadata":
                return 400, {"error": {"status": "INVALID_ARGUMENT"}}
            return self._uma_por_pagina("locations", self.contas[achado[1]], filtros, 100)
        if achado := AVALIACOES.fullmatch(endereco):
            if self.recusa_das_avaliacoes:
                return self.recusa_das_avaliacoes
            if achado[2] in [um["name"] for um in self.contas.get(achado[1], [])]:
                marca = filtros.get("pageToken")
                posicao = 0 if marca is None else [p.get("nextPageToken") for p in self.paginas].index(marca) + 1
                return 200, self.paginas[posicao]
        return 404, {"error": {"status": "NOT_FOUND"}}

    def _token(self, campos: dict[str, str]):
        self.formularios.append(campos)
        if campos["grant_type"] == "refresh_token":
            return 200, {"access_token": "ACESSO-DE-TESTE", "expires_in": 3599}
        resumo = hashlib.sha256(campos["code_verifier"].encode()).digest()
        if base64.urlsafe_b64encode(resumo).decode().rstrip("=") != self.desafio:
            return 400, {"error": "invalid_grant"}
        return 200, self.autorizacao

    @staticmethod
    def _uma_por_pagina(nome: str, itens: list[dict], filtros: dict, maximo: int):
        """Uma por página, para toda busca passar pela troca de página."""
        if not 1 <= int(filtros["pageSize"]) <= maximo:
            return 400, {"error": {"status": "INVALID_ARGUMENT"}}
        posicao = int(filtros.get("pageToken", "pagina-1").removeprefix("pagina-"))
        resposta = {nome: itens[posicao - 1:posicao]} if itens else {}
        if posicao < len(itens):
            resposta["nextPageToken"] = f"pagina-{posicao + 1}"
        return 200, resposta
