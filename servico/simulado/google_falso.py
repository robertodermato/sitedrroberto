"""Google falso: responde aos mesmos endereços com os arquivos desta pasta."""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PASTA = Path(__file__).resolve().parent


class GoogleFalso:
    def __init__(self, paginas: list[dict]):
        self.paginas = paginas
        self.pedidos: list[tuple[str, str]] = []
        self.erro = None  # um OSError, ou (código, resposta)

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
        if urlsplit(url).path == "/token":
            return 200, {"access_token": "ACESSO-DE-TESTE", "expires_in": 3599}
        if (cabecalhos or {}).get("Authorization") != "Bearer ACESSO-DE-TESTE":
            return 401, {"error": {"status": "UNAUTHENTICATED"}}
        marca = parse_qs(urlsplit(url).query).get("pageToken", [None])[0]
        posicao = 0 if marca is None else [p.get("nextPageToken") for p in self.paginas].index(marca) + 1
        return 200, self.paginas[posicao]
