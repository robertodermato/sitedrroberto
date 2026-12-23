"""Seção 9, itens 8 a 19: segredos, simulado, IPv4, sinal de vida, Telegram, limites, log e primeiro contato."""

import os
import re
import socket
import threading
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from avaliacoes import config, rede
from avaliacoes.google import so_o_original
from avaliacoes.servico import saudavel
from avaliacoes.telegram import FalhaTelegram, tamanho
from simulado.google_falso import GoogleFalso

from .apoio import CHAT, RENOVACAO, SEGREDO, TOKEN, Caso, ComEnv, comandos, crua, paginas, sp

SERVICO = Path(config.__file__).resolve().parent.parent
OS_CINCO = ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]


class Item08Segredos(ComEnv):
    def test_so_estes_nomes(self):
        self.assertEqual(sorted(config.NOMES), sorted(OS_CINCO + ["MODO", "TZ"]))
        leem = [a.name for a in (SERVICO / "avaliacoes").glob("*.py") if re.search(r"environ|getenv", a.read_text(encoding="utf-8"))]
        self.assertEqual(leem, ["config.py"])

    def test_exemplo_so_tem_nomes(self):
        linhas = [li for li in (SERVICO / ".env.exemplo").read_text(encoding="utf-8").splitlines() if li and li[0] != "#"]
        self.assertEqual(sorted(linhas), sorted(f"{nome}=" for nome in config.NOMES))

    def test_erro_diz_o_nome_e_nunca_o_valor(self):
        for valores, esperado in (
            ({}, "falta preencher no .env: MODO, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID"),
            ({"MODO": "outro", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT}, "MODO tem de ser simulado ou real"),
            ({"MODO": "real", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT, "GOOGLE_CLIENT_ID": "x"},
             "falta preencher no .env: GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN"),
            ({"MODO": "simulado", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "@alguem"}, "tem de ser um número"),
            ({"MODO": "simulado", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT, "TZ": "Lua/Mar"}, "TZ tem um fuso"),
        ):
            with self.subTest(esperado=esperado):
                codigo, tela = self.comando("rodar", "--env", self.env(**valores), "--dados", self.dados, "--saida", self.saida)
                self.assertEqual(codigo, 2)
                self.assertIn(esperado, tela)
                self.assertNotIn(TOKEN, tela)

    def test_na_vps_vem_do_ambiente_e_nao_aparece_impresso(self):
        ambiente = {"MODO": "real", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": str(CHAT), "GOOGLE_CLIENT_ID": "i",
                    "GOOGLE_CLIENT_SECRET": SEGREDO, "GOOGLE_REFRESH_TOKEN": RENOVACAO, "TZ": "America/Sao_Paulo"}
        with mock.patch.dict(os.environ, ambiente, clear=True):
            c = config.carregar(self.pasta / "nao-existe")
        self.assertFalse(c.simulado)
        self.assertEqual(c.chat, CHAT)
        self.assertFalse([s for s in (TOKEN, SEGREDO, RENOVACAO) if s in repr(c)])


class Item09Simulado(ComEnv):
    simulado = True

    def simular(self, rodada: int) -> None:
        self.google = GoogleFalso.da_rodada(rodada)
        self.ligar()
        self.passar()

    def do_exemplo(self, n: int):
        return self.banco.do_perfil("simulado-roberto")[f"exemplo-{n:02d}"]

    def test_comando_rodar_inteiro_com_respostas_falsas(self):
        env = self.env(MODO="simulado", TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID=CHAT)

        def duas_voltas(servico):
            servico.passo()
            numero = next(n for n, m in self.tg.mensagens.items() if "\nExemplo 1\n" in m["texto"])
            self.tg.tocar(numero, "Publicar")
            servico.passo()
            servico.banco.fechar()

        with mock.patch.object(comandos.Servico, "rodar", duas_voltas):
            codigo, tela = self.comando("rodar", "--env", env, "--dados", self.dados / "d", "--saida", self.saida)
        self.assertEqual((codigo, self.no_site()), (0, ["Exemplo 1"]))
        self.assertIn("Modo simulado", tela)
        self.assertTrue((self.dados / "d" / "decisoes.sqlite").exists())

    def test_toda_mensagem_comeca_por_simulado(self):
        self.simular(1)
        self.tg.tocar(self.do_exemplo(1).mensagens[-1], "Publicar")
        self.tg.tocar(self.do_exemplo(11).mensagens[-1], "Publicar")
        self.passar()
        self.simular(2)
        self.google.erro = OSError("fora do ar")
        self.coletar_agora()
        self.ir_para(self.relogio.agora() + timedelta(days=26))
        textos = [t for acao, _, t, _ in self.tg.historico if acao != "apagou"] + self.tg.avisos
        self.assertGreater(len(textos), 25)
        self.assertEqual([t for t in textos if not t.startswith("SIMULADO")], [])

    def test_segunda_rodada_traz_nova_editada_e_apagada(self):
        self.simular(1)
        for n in (10, 11):
            self.tg.tocar(self.do_exemplo(n).mensagens[-1], "Publicar")
        self.passar()
        self.assertEqual(self.no_site(), ["Exemplo 10", "Exemplo 11"])
        self.simular(2)
        self.assertEqual(self.no_site(), [])
        self.assertEqual([self.do_exemplo(n).decisao for n in (10, 11, 13)], ["pendente", "apagada", "pendente"])

    def test_depois_do_simulado_a_primeira_rodada_real_ainda_manda_so_20(self):
        self.simular(1)
        enviadas = len(self.enviadas())
        self.simulado = False
        self.google = GoogleFalso(paginas([crua(n) for n in range(1, 101)]))
        self.ligar()
        self.passar()
        self.assertEqual(len(self.enviadas()) - enviadas, 20)


class Item10IPv4(unittest.TestCase):
    def test_pedido_resolve_so_por_ipv4(self):
        """Pedido de verdade pela rede.pedir, contra um servidor no próprio PC, sem a parte do certificado."""
        servidor = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(servidor.close)
        recebido = []

        def atender():
            conexao, _ = servidor.accept()
            with conexao:
                pedido = parte = conexao.recv(4096)
                while parte and not pedido.endswith(b"\r\n\r\n{}"):  # o corpo vem separado; fechar sem ler derruba a conexão
                    parte = conexao.recv(4096)
                    pedido += parte
                recebido.append(pedido)
                conexao.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 11\r\nConnection: close\r\n\r\n{"ok":true}')

        linha = threading.Thread(target=atender)
        linha.start()
        contexto = mock.Mock(wrap_socket=lambda s, server_hostname: self.assertEqual(server_hostname, "api.telegram.org") or s)
        endereco = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", servidor.getsockname())]
        with mock.patch.object(rede.socket, "getaddrinfo", return_value=endereco) as resolver, \
                mock.patch.object(rede.ssl, "create_default_context", return_value=contexto):
            resposta = rede.pedir("POST", "https://api.telegram.org/bot1:x/getMe?a=1", b"{}", {}, 5)
        linha.join(5)
        self.assertEqual(resposta, (200, {"ok": True}))
        self.assertTrue(recebido[0].startswith(b"POST /bot1:x/getMe?a=1 HTTP/1.1"))
        self.assertEqual([c.args[2] for c in resolver.call_args_list], [socket.AF_INET])

    def test_certificado_e_conferido(self):
        conexao = rede.ConexaoIPv4("example.com", 443, 5)
        self.assertTrue(conexao.contexto.check_hostname)
        self.assertEqual(conexao.contexto.verify_mode, rede.ssl.CERT_REQUIRED)

    def test_google_e_telegram_usam_esse_caminho(self):
        usam = [a.name for a in (SERVICO / "avaliacoes").glob("*.py")
                if re.search(r"urlopen|urllib\.request|import requests|HTTPSConnection|create_connection", a.read_text(encoding="utf-8"))]
        self.assertEqual(usam, ["rede.py"])


class Item11SinalDeVida(ComEnv):
    def sinal(self):
        arquivo = self.dados / "ultima_execucao"
        return arquivo.read_text().strip() if arquivo.exists() else None

    def test_grava_a_hora_so_na_execucao_boa(self):
        self.ligar()
        self.passar()
        primeiro = self.sinal()
        self.assertEqual(primeiro[:16], "2027-01-04T15:00")
        self.google.erro = OSError("fora do ar")
        self.ir_para(sp(5, 7))
        self.assertEqual(self.sinal(), primeiro)
        self.google.erro = None
        self.ir_para(sp(5, 8, 1))
        self.assertEqual(self.sinal()[:16], "2027-01-05T11:01")

    def test_telegram_parado_nao_conta_como_boa(self):
        self.ligar()
        self.tg.fora_do_ar = True
        self.passar(3)
        self.assertIsNone(self.sinal())
        self.tg.fora_do_ar = False
        self.passar()
        self.assertIsNotNone(self.sinal())

    def test_comando_saude_vira_em_26_horas(self):
        self.assertEqual(self.comando("saude", "--dados", self.dados)[0], 1)
        self.ligar()
        self.passar()
        self.assertEqual(self.comando("saude", "--dados", self.dados)[0], 0)
        self.relogio.dormir(26 * 3600 - 60)
        self.assertTrue(saudavel(self.dados, self.relogio.agora()))
        self.relogio.dormir(120)
        self.assertEqual(self.comando("saude", "--dados", self.dados)[0], 1)


class Item12TextoNoTelegram(Caso):
    def setUp(self):
        super().setUp()
        self.ligar()
        self.passar()

    def test_decisao_tira_o_texto_e_deixa_nome_decisao_e_botao(self):
        self.tocar(1, "Publicar")
        self.tocar(2, "Não publicar")
        self.assertEqual(self.mensagem(1)["texto"], "Exemplo 1\nDecisão: aprovada para o site")
        self.assertEqual(self.mensagem(2)["texto"], "Exemplo 2\nDecisão: não publicada")

    def test_no_25o_dia_sai_o_nome(self):
        self.tocar(1, "Publicar")
        enviada = min(self.linha(n).enviada_em for n in (1, 2, 3))
        self.ir_para(enviada + timedelta(days=25) - timedelta(minutes=2))
        self.assertIn("Exemplo 1", self.mensagem(1)["texto"])
        self.assertIn("Texto de exemplo.", self.mensagem(2)["texto"])
        self.ir_para(enviada + timedelta(days=25, minutes=1))
        self.assertEqual(self.mensagem(1)["texto"], "Avaliação de 31/12/2026\nDecisão: aprovada para o site")
        self.assertEqual(self.rotulos(1), ["Tirar do site"])
        self.assertEqual(self.mensagem(2)["texto"], "Avaliação de 31/12/2026\nAinda sem decisão")
        self.assertEqual(self.rotulos(2), ["Ver de novo"])
        self.assertFalse([m for m in self.tg.mensagens.values() if "xemplo" in m["texto"]])
        # O botão da decidida ainda funciona, e o nome não volta.
        self.tocar(1, "Tirar do site")
        self.assertEqual(self.no_site(), [])
        self.assertEqual(self.mensagem(1)["texto"], "Avaliação de 31/12/2026\nDecisão: não publicada")

    def test_ver_de_novo_reenvia_com_o_texto_da_ultima_coleta(self):
        self.ir_para(self.relogio.agora() + timedelta(days=26))
        velha = self.linha(2).mensagens[-1]
        self.tocar(2, "Ver de novo")
        self.assertNotEqual(self.linha(2).mensagens[-1], velha)
        self.assertEqual(self.tg.mensagens[velha]["botoes"], [])
        self.assertIn("Exemplo 2\n31/12/2026\n\nTexto de exemplo.", self.mensagem(2)["texto"])
        self.assertEqual(self.rotulos(2), ["Publicar", "Não publicar"])
        self.ir_para(self.relogio.agora() + timedelta(days=26))
        self.assertEqual(self.rotulos(2), ["Ver de novo"])

    def test_ver_de_novo_nao_estica_o_prazo_do_google(self):
        self.google.erro = OSError("fora do ar")
        self.ir_para(self.relogio.agora() + timedelta(days=26))
        self.tocar(2, "Ver de novo")
        self.assertIn("O Google não está respondendo", self.tg.avisos[-1])
        self.assertEqual(self.rotulos(2), ["Ver de novo"])

    def test_limpeza_interrompida_continua_depois(self):
        self.tg.fora_do_ar = True
        self.ir_para(self.relogio.agora() + timedelta(days=25, hours=1))
        self.assertIn("Texto de exemplo.", self.mensagem(1)["texto"])
        self.tg.fora_do_ar = False
        self.passar()
        self.assertFalse([m for m in self.tg.mensagens.values() if "xemplo" in m["texto"]])


class Item13TodaAvaliacaoComTexto(Caso):
    def test_qualquer_nota_chega_com_estrelas_nome_data_e_texto(self):
        notas = ["ONE", "TWO", "THREE", "FOUR", "FIVE"]
        self.google.paginas = paginas([crua(i, f"Texto de exemplo {i}.", nota) for i, nota in enumerate(notas, 1)])
        self.ligar()
        self.passar()
        for i in range(1, 6):
            self.assertEqual(self.mensagem(i)["texto"], "Avaliação no Google\n" + "★" * i + "☆" * (5 - i)
                             + f"\nExemplo {i}\n31/12/2026\n\nTexto de exemplo {i}.")

    def test_so_com_estrelas_nao_vai_mas_conta(self):
        self.google.paginas = paginas([crua(1), crua(2, None), crua(3, "  ")], media=4.7, total=830)
        self.ligar()
        self.passar()
        self.assertEqual(len(self.enviadas()), 1)
        self.assertEqual((self.site()["media"], self.site()["total"]), (4.7, 830))
        # Ganhou texto depois: aí vai. Perdeu o texto: sai do site.
        self.tocar(1, "Publicar")
        self.google.paginas = paginas([crua(1, None, editada=sp(5, 1)), crua(2, "Texto de exemplo.", editada=sp(5, 1))])
        self.ir_para(sp(5, 7))
        self.assertEqual(self.no_site(), [])
        self.assertIn("Exemplo 2", self.enviadas()[-1])


class Item14MudarDeIdeia(Caso):
    def test_vai_e_volta_na_hora(self):
        self.ligar()
        self.passar()
        coletas = len(self.google.pedidos)
        self.tocar(1, "Publicar")
        self.assertEqual(self.rotulos(1), ["Tirar do site"])
        self.tocar(1, "Tirar do site")
        self.assertEqual((self.no_site(), self.rotulos(1)), ([], ["Publicar"]))
        self.tocar(1, "Publicar")
        self.assertEqual((self.no_site(), self.rotulos(1)), (["Exemplo 1"], ["Tirar do site"]))
        self.assertEqual(len(self.google.pedidos), coletas)
        self.assertEqual(self.tg.avisos, ["Aprovada e já no site.", "Não está no site.", "Aprovada e já no site."])

    def test_com_sete_aprovadas_o_bot_diz_o_que_esta_no_arquivo(self):
        self.google.paginas = paginas([crua(n) for n in range(1, 8)])
        self.ligar()
        self.passar()
        no_arquivo = {"Aprovada e já no site.": True, "Aprovada, mas o site mostra só as seis mais recentes.": False,
                      "Não está no site.": False}
        aprovadas = set()
        # Da mais antiga (7) para a mais recente (1); depois, a 7 sai e volta, e a 3 sai e volta.
        for n, rotulo, ficam in (
            (7, "Publicar", [7]), (6, "Publicar", [6, 7]), (5, "Publicar", [5, 6, 7]), (4, "Publicar", [4, 5, 6, 7]),
            (3, "Publicar", [3, 4, 5, 6, 7]), (2, "Publicar", [2, 3, 4, 5, 6, 7]), (1, "Publicar", [1, 2, 3, 4, 5, 6]),
            (7, "Tirar do site", [1, 2, 3, 4, 5, 6]), (7, "Publicar", [1, 2, 3, 4, 5, 6]),
            (3, "Tirar do site", [1, 2, 4, 5, 6, 7]), (3, "Publicar", [1, 2, 3, 4, 5, 6]),
        ):
            with self.subTest(n=n, rotulo=rotulo):
                self.tocar(n, rotulo)
                (aprovadas.add if rotulo == "Publicar" else aprovadas.discard)(n)
                self.assertEqual(self.no_site(), [f"Exemplo {i}" for i in ficam])
                self.assertEqual(no_arquivo[self.tg.avisos[-1]], f"Exemplo {n}" in self.no_site())
                self.assertEqual(self.tg.avisos[-1].startswith("Aprovada"), n in aprovadas)
                # A mensagem que fica na conversa vale também para a que saiu das seis ou entrou nelas sem toque.
                for i in aprovadas:
                    self.assertEqual(self.mensagem(i)["texto"], f"Exemplo {i}\nDecisão: aprovada para o site")
                    self.assertEqual(self.rotulos(i), ["Tirar do site"])

    def test_setima_aprovada_com_o_google_fora_do_ar(self):
        self.google.paginas = paginas([crua(n) for n in range(1, 8)])
        self.ligar()
        self.passar()
        for n in range(1, 7):
            self.tocar(n, "Publicar")
        seis = [f"Exemplo {n}" for n in range(1, 7)]
        # Reinicia sem o Google: o arquivo continua no site, mas o texto das avaliações não está mais na memória.
        self.google.erro = OSError("fora do ar")
        self.ligar()
        self.passar()
        antes = self.site()
        self.tocar(7, "Publicar")
        self.assertEqual(self.tg.avisos[-1], "Decisão guardada. O site será refeito quando o Google voltar a responder.")
        self.assertEqual(self.mensagem(7)["texto"], "Avaliação de 31/12/2026\nDecisão: aprovada para o site")
        self.assertEqual((self.site(), self.no_site()), (antes, seis))
        # O Google volta: o site é refeito, e a sétima continua fora das seis mais recentes.
        self.google.erro = None
        self.coletar_agora()
        self.assertGreater(self.site()["gerado_em"], antes["gerado_em"])
        self.assertEqual(self.no_site(), seis)
        self.assertEqual(self.linha(7).decisao, "publicada")
        # Uma das seis sai, e a sétima entra: a decisão tomada sem o Google valeu.
        self.tocar(2, "Tirar do site")
        self.assertEqual(self.no_site(), [f"Exemplo {n}" for n in (1, 3, 4, 5, 6, 7)])

    def test_tirar_funciona_mesmo_sem_o_google_depois_de_reiniciar(self):
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        self.google.erro = OSError("fora do ar")
        self.ligar()
        self.passar()
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.tocar(2, "Publicar")
        self.assertEqual(self.tg.avisos[-1], "Decisão guardada. O site será refeito quando o Google voltar a responder.")
        self.tocar(1, "Tirar do site")
        self.assertIsNone(self.site())
        self.google.erro = None
        self.coletar_agora()
        self.assertEqual(self.no_site(), ["Exemplo 2"])


class Item15Anonimo(Caso):
    def test_usuario_do_google_no_telegram_e_no_site(self):
        self.google.paginas = paginas([crua(1, isAnonymous=True), crua(2, displayName=""), crua(3, isAnonymous=True, displayName="A Google user")])
        self.ligar()
        self.passar()
        for n in (1, 2, 3):
            self.assertIn("\nUsuário do Google\n", self.mensagem(n)["texto"])
            self.tocar(n, "Publicar")
        self.assertEqual(self.no_site(), ["Usuário do Google"] * 3)


class Item16Traducao(unittest.TestCase):
    def test_vale_so_o_original(self):
        for veio, fica in (
            ("Texto de exemplo.\n\n(Translated by Google)\nExample text.", "Texto de exemplo."),
            ("(Translated by Google) Example text.\n\n(Original)\nTexto de exemplo.", "Texto de exemplo."),
            ("Texto de exemplo.", "Texto de exemplo."),
            ("Texto (Original) de exemplo.", "Texto (Original) de exemplo."),
            ("(Translated by Google) Example text.", "(Translated by Google) Example text."),
        ):
            with self.subTest(veio=veio):
                self.assertEqual(so_o_original(veio), fica)


class Item17Limites(Caso):
    def longa(self, texto: str) -> None:
        self.google.paginas = paginas([crua(1, texto)])
        self.ligar()
        self.passar()

    def test_texto_longo_vai_em_duas_sem_perder_nada(self):
        for texto in ("Texto de exemplo longo. " * 170, "😀" * 2040, "x" * 4096):
            with self.subTest(inicio=texto[:5]):
                self.tg.historico.clear()
                self.google.paginas = paginas([crua(1, texto, editada=self.relogio.agora())])
                self.ligar()
                self.passar()
                partes = self.enviadas()
                self.assertEqual(len(partes), 2)
                self.assertTrue(all(tamanho(p) <= 4096 for p in partes))
                junto = partes[0].split("\n\n", 1)[1].removesuffix("\n\n(continua na próxima mensagem)") + " " + partes[1].removeprefix("(continuação)\n\n")
                self.assertEqual(junto.replace(" ", ""), texto.replace(" ", ""))
                self.relogio.dormir(60)

    def test_decisao_apaga_as_duas(self):
        self.longa("Texto de exemplo longo. " * 170)
        primeira, segunda = self.linha(1).mensagens
        self.tocar(1, "Publicar")
        self.assertNotIn(primeira, self.tg.mensagens)
        self.assertEqual(self.tg.mensagens[segunda]["texto"], "Exemplo 1\nDecisão: aprovada para o site")

    def test_depois_de_48_horas_a_primeira_perde_o_texto(self):
        self.longa("Texto de exemplo longo. " * 170)
        primeira, _ = self.linha(1).mensagens
        self.ir_para(self.relogio.agora() + timedelta(days=25))
        self.assertEqual(self.tg.mensagens[primeira]["texto"], "Texto apagado.")
        self.assertEqual(self.rotulos(1), ["Ver de novo"])

    def test_queda_entre_as_duas_partes(self):
        self.longa("Texto de exemplo longo. " * 170)
        self.google.paginas = paginas([crua(1, "Texto de exemplo novo e longo. " * 135, editada=sp(5, 1))])
        original, partes = self.tg._sendMessage, []

        def cai_na_segunda(dados):
            partes.append(dados)
            return ("queda", None) if len(partes) == 2 else original(dados)

        self.tg._sendMessage = cai_na_segunda
        self.ir_para(sp(5, 7))
        self.passar()
        com_texto = [m for m in self.tg.mensagens.values() if "exemplo novo" in m["texto"]]
        self.assertEqual(len(com_texto), 2)
        self.assertEqual(self.rotulos(1), ["Publicar", "Não publicar"])

    def test_botao_leva_o_numero_interno(self):
        self.ligar()
        self.passar()
        for n in (1, 2, 3):
            for _, dado in self.mensagem(n)["botoes"]:
                self.assertRegex(dado, rf"^(publicar|recusar):{self.linha(n).numero}$")
        self.assertLessEqual(len(f"publicar:{2**63}".encode()), 64)

    def test_espera_quando_o_telegram_pede(self):
        self.ligar()
        self.tg.respostas_forcadas = [(429, {"ok": False, "parameters": {"retry_after": 30}})]
        inicio = self.relogio.agora()
        self.servico.telegram.enviar("x")
        self.assertGreaterEqual((self.relogio.agora() - inicio).total_seconds(), 30)


class Item18Registro(Caso):
    PROIBIDOS = ("Texto de exemplo", "xemplo", "Usuário do Google", "Example", "emoji", "negrito", "★", "FIVE", "nota",
                 TOKEN, "TOKEN-DE-TESTE", SEGREDO, RENOVACAO, "ACESSO-DE-TESTE", str(CHAT))

    def test_nada_no_banco_nem_no_log(self):
        self.google = GoogleFalso.da_rodada(1)
        # O identificador "exemplo-01" iria para o banco com razão; troca por um neutro para a busca valer.
        for pagina in self.google.paginas:
            for a in pagina["reviews"]:
                a["reviewId"] = a["reviewId"].replace("exemplo", "id")
        self.ligar()
        self.passar()
        for numero, m in list(self.tg.mensagens.items()):
            if m["botoes"]:
                self.tg.tocar(numero, "Publicar")
        self.tg.tocar(self.banco.do_perfil("roberto")["id-01"].mensagens[-1], "Não publicar")
        self.passar()
        self.tg.fora_do_ar = True
        self.passar(2)
        self.tg.fora_do_ar = False
        for erro in (OSError(f"não abriu https://x/?k={RENOVACAO}"), (400, {"error": "invalid_grant", "error_description": SEGREDO})):
            self.google.erro = erro
            self.coletar_agora()
        self.servico._comparar = lambda *_: (_ for _ in ()).throw(ValueError(f"Texto de exemplo {TOKEN}"))
        self.google.erro = None
        self.coletar_agora()
        log = self.log.getvalue()
        self.assertGreater(len(log.splitlines()), 20)
        self.banco.fechar()
        lugares = {a.name: a.read_bytes() for a in self.dados.iterdir()} | {"log": log.encode()}
        self.assertIn("decisoes.sqlite", lugares)
        achados = [(lugar, p) for lugar, cru in lugares.items() for p in self.PROIBIDOS if p.encode() in cru]
        self.assertEqual(achados, [])
        # Prova de que a busca acha: no arquivo do site, o texto e o nome estão lá.
        self.assertIn("Texto de exemplo".encode(), (self.saida / "avaliacoes.json").read_bytes())

    def test_token_que_escapasse_seria_tirado(self):
        from avaliacoes.registro import registro
        registro.error("abrindo https://api.telegram.org/bot%s/getMe com %s", TOKEN, SEGREDO)
        registro.error("abrindo https://api.telegram.org/bot987:OUTRO_token-9/getMe")
        try:
            raise OSError(f"bot{TOKEN}")
        except OSError:
            registro.exception("falhou")
        self.assertNotRegex(self.log.getvalue(), "TESTE|OUTRO|Traceback")

    def test_erro_de_rede_do_telegram_nao_leva_o_endereco(self):
        self.tg.fora_do_ar = True
        with self.assertRaises(FalhaTelegram) as erro:
            self.ligar().telegram.enviar("x")
        self.assertNotIn("TOKEN", str(erro.exception))
        self.assertTrue(erro.exception.__suppress_context__)


class Item19QuemSou(ComEnv):
    def test_mostra_o_numero_de_quem_mandou_start(self):
        self.tg.escrever("oi", de=5)
        self.tg.escrever("/start", de=777, nome="Pessoa")
        codigo, tela = self.comando("quem-sou", "--env", self.env(TELEGRAM_BOT_TOKEN=TOKEN))
        self.assertEqual(codigo, 0)
        self.assertIn("TELEGRAM_CHAT_ID=777   (Pessoa)", tela)
        self.assertNotIn("=5", tela)
        self.assertNotIn(TOKEN, tela)
        self.assertEqual({acao for acao, _ in self.tg.pedidos}, {"getUpdates"})
        self.assertFalse([d for _, d in self.tg.pedidos if "offset" in d])

    def test_espera_ate_alguem_mandar(self):
        dormir = self.relogio.dormir

        def chega_depois(segundos):
            dormir(segundos)
            if self.relogio.agora() > sp(4, 12, 1) and not self.tg.fila:
                self.tg.escrever("/start", de=777)

        self.relogio.dormir = chega_depois
        self.assertIn("=777", self.comando("quem-sou", "--env", self.env(TELEGRAM_BOT_TOKEN=TOKEN))[1])

    def test_token_errado_da_erro_claro(self):
        codigo, tela = self.comando("quem-sou", "--env", self.env(TELEGRAM_BOT_TOKEN="1:ERRADO"))
        self.assertEqual(codigo, 2)
        self.assertIn("recusou o TELEGRAM_BOT_TOKEN", tela)


if __name__ == "__main__":
    unittest.main()
