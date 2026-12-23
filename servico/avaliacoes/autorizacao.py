"""A parte do comando autorizar que acontece no PC: recebe a resposta do navegador e grava a chave no .env."""

import queue
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import arquivos
from .comum import Falha
from .google import Google

ESPERA = 300  # segundos que Roberto tem para responder no navegador

PAGINA = """<!DOCTYPE html>
<html lang="pt-BR"><meta charset="utf-8"><title>Autorização</title>
<body style="font: 20px/1.5 sans-serif; margin: 3rem"><p>{texto}</p></body></html>
"""
RECEBIDA = "Resposta recebida. Volte ao PowerShell para ver o resultado. Pode fechar esta aba."
NAO_FEITA = "A autorização não foi feita. Volte ao PowerShell para ver o motivo. Pode fechar esta aba."

LINHA_DA_CHAVE = re.compile(r"^(\ufeff?[ \t]*GOOGLE_REFRESH_TOKEN[ \t]*=)[^\r\n]*", re.MULTILINE)


class Pagina(BaseHTTPRequestHandler):
    timeout = 10  # o navegador abre conexão de reserva e não manda nada

    def do_GET(self):
        partes = urlsplit(self.path)
        campos = {nome: valores[0] for nome, valores in parse_qs(partes.query).items()}
        if partes.path != "/" or not campos.keys() & {"code", "error"}:  # ícone da aba, por exemplo
            self.send_error(404)
            return
        certo = secrets.compare_digest(campos.get("state", "").encode(), self.server.state.encode())
        try:
            corpo = PAGINA.format(texto=RECEBIDA if certo and "code" in campos else NAO_FEITA).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)
        finally:
            self.server.respostas.put(campos if certo else {"error": "state"})

    def log_message(self, *_):
        """Calado: o endereço pedido traz o código da autorização."""


class Servidor(ThreadingHTTPServer):
    allow_reuse_address = False  # no Windows, o contrário deixaria outro programa escutar na mesma porta

    def __init__(self, state: str):
        super().__init__(("127.0.0.1", 0), Pagina)
        self.state = state
        self.respostas: queue.SimpleQueue[dict[str, str]] = queue.SimpleQueue()
        self.endereco = f"http://127.0.0.1:{self.server_address[1]}"

    def handle_error(self, pedido, endereco):
        """Calado: navegador que desistiu da conexão não é falha."""


def autorizar(google: Google, env: Path) -> None:
    """Pede a permissão no navegador e grava a chave. Em qualquer falha, o .env fica intocado."""
    state, verificador = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    with Servidor(state) as servidor:
        threading.Thread(target=servidor.serve_forever, args=(0.1,), daemon=True).start()
        try:
            if not webbrowser.open(google.pedido_de_permissao(servidor.endereco, state, verificador)):
                raise Falha("não consegui abrir o navegador")
            resposta = servidor.respostas.get(timeout=ESPERA)
        except queue.Empty:
            raise Falha("passaram 5 minutos sem resposta do navegador") from None
        finally:
            servidor.shutdown()
    erro = resposta.get("error")
    if erro == "access_denied":
        raise Falha("o acesso foi recusado no navegador")
    if erro == "state":
        raise Falha("chegou uma resposta que não é a deste pedido (state diferente)")
    if erro:
        nome = erro if re.fullmatch(r"[A-Za-z_]{1,40}", erro) else "sem detalhe"
        raise Falha(f"o Google não autorizou ({nome})")
    gravar_chave(env, google.trocar_codigo(resposta["code"], servidor.endereco, verificador))


def gravar_chave(env: Path, chave: str) -> None:
    """Troca só a linha GOOGLE_REFRESH_TOKEN. Lê o .env na hora, porque ele pode ter mudado durante a espera."""
    # Termina em .env.alguma-coisa, que o .gitignore cobre.
    provisorio = env.with_name(f"{env.name}.provisorio")
    try:
        texto = env.read_bytes().decode("utf-8")  # em bytes, para não mexer no BOM nem no fim de linha do Windows
        novo, trocas = LINHA_DA_CHAVE.subn(lambda linha: linha[1] + chave, texto)
        if not trocas:
            fim = "\r\n" if "\r\n" in texto else "\n"
            novo += ("" if texto.endswith("\n") or not texto else fim) + f"GOOGLE_REFRESH_TOKEN={chave}{fim}"
        arquivos.gravar(env, novo, provisorio)
    except OSError as erro:
        raise Falha(f"não consegui gravar o .env ({type(erro).__name__}): feche o arquivo e rode de novo") from None
    finally:
        provisorio.unlink(missing_ok=True)
