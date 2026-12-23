"""O servidor de teste mostra site/ com o arquivo do serviço, sem usar o site/dados/ do repositório."""

import http.client
import socket
import threading
import unittest

import servidor_de_teste

from .apoio import Caso


class ServidorDeTeste(Caso):
    def pegar(self, caminho: str) -> tuple[int, bytes]:
        conexao = http.client.HTTPConnection("127.0.0.1", self.servidor.server_address[1], timeout=10)
        self.addCleanup(conexao.close)
        conexao.request("GET", caminho)
        resposta = conexao.getresponse()
        return resposta.status, resposta.read()

    def setUp(self):
        super().setUp()
        self.servidor = servidor_de_teste.criar(self.saida, 0)
        self.servidor.RequestHandlerClass.func.log_message = lambda *_: None
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def test_atende_muitas_conexoes_de_uma_vez(self):
        """Com o servidor ainda sem atender, todas têm de caber na fila."""
        parado = servidor_de_teste.criar(self.saida, 0)
        self.addCleanup(parado.server_close)
        for _ in range(40):
            self.addCleanup(socket.create_connection(parado.server_address, 5).close)

    def test_entrega_o_arquivo_do_servico(self):
        self.assertEqual(self.pegar("/dados/avaliacoes.json")[0], 404)
        self.assertIn(b"Roberto Rezende", self.pegar("/")[1])
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        self.assertEqual(self.pegar("/dados/avaliacoes.json?x=1"), (200, (self.saida / "avaliacoes.json").read_bytes()))
        self.assertEqual(self.pegar("/dados/../ESPEC.md")[0], 404)


if __name__ == "__main__":
    unittest.main()
