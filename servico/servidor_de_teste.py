"""Servidor só para o PC: mostra site/ e entrega em /dados/avaliacoes.json o arquivo que o serviço gravou.

    python servidor_de_teste.py --saida .local/saida

Não lê nem muda site/dados/. Sem o arquivo do serviço, responde 404, como na VPS.
"""

import argparse
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

SITE = Path(__file__).resolve().parent.parent / "site"


class Pagina(SimpleHTTPRequestHandler):
    def __init__(self, *resto, saida: Path, **outros):
        self.saida = saida
        super().__init__(*resto, directory=str(SITE), **outros)

    def translate_path(self, caminho: str) -> str:
        partes = [p for p in urlsplit(caminho).path.split("/") if p]
        if partes[:1] == ["dados"]:
            return str(self.saida / "avaliacoes.json") if partes == ["dados", "avaliacoes.json"] else str(self.saida / "nada")
        return super().translate_path(caminho)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Servidor(ThreadingHTTPServer):
    request_queue_size = 128  # o padrão é 5, e o navegador abre mais do que isso de uma vez

    def handle_error(self, pedido, endereco):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # navegador que desistiu de um arquivo
            super().handle_error(pedido, endereco)


def criar(saida: Path, porta: int) -> Servidor:
    return Servidor(("127.0.0.1", porta), partial(Pagina, saida=saida.resolve()))


if __name__ == "__main__":
    leitor = argparse.ArgumentParser(description=__doc__)
    leitor.add_argument("--saida", type=Path, default=Path(".local/saida"), help="pasta em que o serviço grava")
    leitor.add_argument("--porta", type=int, default=8000)
    opcoes = leitor.parse_args()
    servidor = criar(opcoes.saida, opcoes.porta)
    print(f"Site com as avaliações do serviço em http://127.0.0.1:{opcoes.porta} (Ctrl+C encerra)", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
