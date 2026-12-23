"""Testes do serviço. Rodar, dentro de servico/: .venv\\Scripts\\python -m unittest

Nenhum teste chama a internet: qualquer conexão para fora do próprio PC falha aqui.
"""

import socket

_conectar = socket.socket.connect


def _so_no_pc(self, endereco):
    if endereco[0] not in ("127.0.0.1", "::1"):
        raise AssertionError(f"teste tentou sair para a internet: {endereco[0]}")
    return _conectar(self, endereco)


socket.socket.connect = _so_no_pc
