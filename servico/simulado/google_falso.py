"""Google falso: responde aos mesmos endereços do verdadeiro.

As avaliações vêm dos arquivos desta pasta. Os horários ficam na memória, e a mudança aceita aparece na leitura seguinte.
"""

import base64
import copy
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

PASTA = Path(__file__).resolve().parent
PERFIS = PASTA.parent / "perfis.json"

CONTAS = "mybusinessaccountmanagement.googleapis.com/v1/accounts"
LOCAIS = re.compile(r"mybusinessbusinessinformation\.googleapis\.com/v1/(accounts/\d+)/locations")
HORARIOS = re.compile(r"mybusinessbusinessinformation\.googleapis\.com/v1/(locations/\d+)")
CAMPOS_DOS_HORARIOS = {"name", "regularHours", "specialHours", "openInfo", "metadata"}
AVALIACOES = re.compile(r"mybusiness\.googleapis\.com/v4/(accounts/\d+)/(locations/\d+)/reviews")
ESCOPO = "https://www.googleapis.com/auth/business.manage"


def local(numero: int, place_id: str | None = None) -> dict:
    """Um local como na lista do Google. O que não está no mapa vem sem place_id."""
    return {"name": f"locations/{numero}", "metadata": {"placeId": place_id} if place_id else {}}


def contas_inventadas(so_com_arquivo: bool = True) -> dict[str, list[dict]]:
    """Os perfis do perfis.json ficam na segunda conta, depois da primeira página."""
    perfis = [p for p in json.loads(PERFIS.read_text(encoding="utf-8")) if "arquivo" in p or not so_com_arquivo]
    return {
        "accounts/900000000000000001": [local(800000000000000001, "lugar-de-exemplo-1")],
        "accounts/900000000000000002": [local(800000000000000002)]
        + [local(800000000000000003 + i, perfil["place_id"]) for i, perfil in enumerate(perfis)],
    }


def hora(texto: str) -> dict:
    """08:45 como o Google escreve; 00:00 vira {}."""
    horas, minutos = map(int, texto.split(":"))
    return {n: v for n, v in (("hours", horas), ("minutes", minutos)) if v}


def semana(**dias: str) -> dict:
    """O regularHours, a partir de monday="08:45-18:00"."""
    return {"periods": [{"openDay": dia.upper(), "openTime": hora(faixa.split("-")[0]),
                         "closeDay": dia.upper(), "closeTime": hora(faixa.split("-")[1])} for dia, faixa in dias.items()]}


# O horário do site (seção 5.8 da especificação) e um de exemplo para o segundo perfil.
DO_PRIMEIRO = semana(monday="08:45-18:00", tuesday="08:45-18:00", wednesday="08:45-13:00", friday="11:00-18:00")
DOS_OUTROS = semana(**{dia: "08:00-18:00" for dia in ("monday", "tuesday", "wednesday", "thursday", "friday")})


def recusa(razao: str) -> tuple[int, dict]:
    return 400, {"error": {"status": "INVALID_ARGUMENT", "details": [
        {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": razao, "metadata": {"field_mask": "special_hours"}}]}}


def se_cruzam(periodos: list[dict]) -> bool:
    """Datas repetidas: dois períodos do mesmo dia com hora em comum, ou um deles fechado."""
    vistos: dict[tuple, list[tuple[int, int]]] = {}
    for periodo in periodos:
        dia = tuple(periodo["startDate"][campo] for campo in ("year", "month", "day"))
        abre, fecha = ((periodo.get(campo) or {}).get("hours", 0) * 60 + (periodo.get(campo) or {}).get("minutes", 0)
                       for campo in ("openTime", "closeTime"))
        if periodo.get("closed") or fecha <= abre:
            abre, fecha = 0, 24 * 60
        if any(abre < outro[1] and outro[0] < fecha for outro in vistos.get(dia, [])):
            return True
        vistos.setdefault(dia, []).append((abre, fecha))
    return False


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
        # Por place_id: regularHours, specialHours e openInfo de cada perfil.
        self.horarios = {um["place_id"]: {"regularHours": copy.deepcopy(DOS_OUTROS if n else DO_PRIMEIRO)}
                         for n, um in enumerate(json.loads(PERFIS.read_text(encoding="utf-8")))}
        self.em_analise = False  # o hasPendingEdits de todos os perfis
        self.falha_dos_horarios = {}  # (place_id, "GET", "PATCH" ou "ENSAIO"): um OSError, ou (código, resposta)
        self.atraso = 0  # depois de cada mudança, quantas leituras ainda mostram o que havia antes
        self._antigas: dict[str, tuple[int, dict]] = {}
        self.ao_gravar = lambda place_id: None  # chamado com a mudança já aceita, antes da resposta

    def com_todos_os_perfis(self) -> "GoogleFalso":
        """Também os perfis que só têm horário."""
        self.contas = contas_inventadas(so_com_arquivo=False)
        return self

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
        if achado := HORARIOS.fullmatch(endereco):
            return self._dos_horarios(metodo, achado[1], filtros, corpo)
        if achado := AVALIACOES.fullmatch(endereco):
            if self.recusa_das_avaliacoes:
                return self.recusa_das_avaliacoes
            if achado[2] in [um["name"] for um in self.contas.get(achado[1], [])]:
                marca = filtros.get("pageToken")
                posicao = 0 if marca is None else [p.get("nextPageToken") for p in self.paginas].index(marca) + 1
                return 200, self.paginas[posicao]
        return 404, {"error": {"status": "NOT_FOUND"}}

    def _dos_horarios(self, metodo: str, nome: str, filtros: dict[str, str], corpo: bytes | None):
        place_id = next((um["metadata"].get("placeId") for locais in self.contas.values() for um in locais if um["name"] == nome), None)
        if place_id not in self.horarios:
            return 404, {"error": {"status": "NOT_FOUND"}}
        ensaio = filtros.get("validateOnly") == "true"
        falha = self.falha_dos_horarios.get((place_id, "ENSAIO" if ensaio else metodo))
        if isinstance(falha, OSError):
            raise falha
        if falha:
            return falha
        if metodo == "GET":
            campos = set(filtros.get("readMask", "").split(","))
            if not campos or campos - CAMPOS_DOS_HORARIOS:
                return 400, {"error": {"status": "INVALID_ARGUMENT"}}
            faltam, antigo = self._antigas.get(place_id, (0, {}))
            self._antigas[place_id] = faltam - 1, antigo
            guardado = antigo if faltam > 0 else self.horarios[place_id]
            tudo = {"name": nome, "openInfo": {"status": "OPEN"}, **guardado,
                    "metadata": {"placeId": place_id} | ({"hasPendingEdits": True} if self.em_analise else {})}
            return 200, copy.deepcopy({campo: valor for campo, valor in tudo.items() if campo in campos})
        if metodo != "PATCH" or filtros.get("updateMask") != "specialHours":
            return 400, {"error": {"status": "INVALID_ARGUMENT"}}  # sem updateMask, ou com um campo que este programa não muda
        periodos = json.loads(corpo)["specialHours"]["specialHourPeriods"]
        if not self.horarios[place_id].get("regularHours"):
            return recusa("SPECIAL_HOURS_SET_WITHOUT_REGULAR_HOURS")
        if se_cruzam(periodos):
            return recusa("OVERLAPPED_SPECIAL_HOURS")
        if ensaio:
            return 200, {}
        self._antigas[place_id] = self.atraso, copy.deepcopy(self.horarios[place_id])
        self.horarios[place_id]["specialHours"] = {"specialHourPeriods": periodos}
        self.ao_gravar(place_id)
        return 200, copy.deepcopy({"name": nome, **self.horarios[place_id]})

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
