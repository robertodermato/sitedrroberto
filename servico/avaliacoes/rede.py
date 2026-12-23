"""Pedidos HTTPS só por IPv4: os contêineres da VPS de sites não têm saída IPv6."""

import http.client
import json
import socket
import ssl
from urllib.parse import urlsplit


def conectar_ipv4(servidor: str, porta: int, espera: float) -> socket.socket:
    ultimo = OSError("endereço sem IPv4")
    for familia, tipo, protocolo, _, endereco in socket.getaddrinfo(
        servidor, porta, socket.AF_INET, socket.SOCK_STREAM
    ):
        conexao = socket.socket(familia, tipo, protocolo)
        try:
            conexao.settimeout(espera)
            conexao.connect(endereco)
            return conexao
        except OSError as erro:
            conexao.close()
            ultimo = erro
    raise ultimo


class ConexaoIPv4(http.client.HTTPSConnection):
    def __init__(self, servidor: str, porta: int, espera: float):
        self.contexto = ssl.create_default_context()
        super().__init__(servidor, porta, timeout=espera, context=self.contexto)

    def connect(self) -> None:
        crua = conectar_ipv4(self.host, self.port, self.timeout)
        try:
            self.sock = self.contexto.wrap_socket(crua, server_hostname=self.host)
        except BaseException:
            crua.close()
            raise


def pedir(metodo: str, url: str, corpo: bytes | None = None, cabecalhos: dict | None = None,
          espera: float = 30) -> tuple[int, dict]:
    """Devolve o código HTTP e o JSON da resposta. Resposta que não é JSON vira um dicionário vazio."""
    partes = urlsplit(url)
    conexao = ConexaoIPv4(partes.hostname, partes.port or 443, espera)
    try:
        caminho = partes.path + (f"?{partes.query}" if partes.query else "")
        conexao.request(metodo, caminho, corpo, cabecalhos or {})
        resposta = conexao.getresponse()
        cru = resposta.read()
    finally:
        conexao.close()
    try:
        dados = json.loads(cru)
    except ValueError:
        dados = {}
    return resposta.status, dados if isinstance(dados, dict) else {}
