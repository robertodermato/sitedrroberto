"""Seção 9, itens 21 a 23: autorizar, busca do perfil pelo place_id e conferir."""

import http.client
import json
import os
import re
import socket
import threading
import unittest
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

from avaliacoes import autorizacao, config, rede
from avaliacoes.comum import Falha, Perfil
from avaliacoes.google import Google
from simulado.google_falso import ESCOPO, GoogleFalso, local

from .apoio import PERFIL, RENOVACAO, SEGREDO, TOKEN, Caso, ComEnv, crua, paginas, sp

ESPERA_DE_VERDADE = autorizacao.ESPERA  # os testes encurtam a espera
NOVA = "1//0RENOVACAO-NOVA-DE-TESTE"
CODIGO = "CODIGO-DE-TESTE"
CLIENTE = "ID-DE-TESTE"
CHAVES = (CLIENTE, SEGREDO, RENOVACAO, NOVA, CODIGO, "ACESSO-DE-TESTE", TOKEN)
CONTEUDO = ("xemplo", "Example", "Usuário do Google", "emoji", "negrito", "id-1")
NUMEROS = ("90000000", "80000000", "accounts/", "locations/")
RECUSA = {403: (403, {"error": {"status": "PERMISSION_DENIED"}}), 404: (404, {"error": {"status": "NOT_FOUND"}}),
          500: (500, {"error": {"status": "INTERNAL"}})}


class Navegador:
    """Faz o papel do navegador e de Roberto: abre o pedido do Google e volta ao endereço do PC."""

    def __init__(self, google: GoogleFalso):
        self.google = google
        self.resposta = {"code": CODIGO, "scope": ESCOPO}  # None: Roberto não responde
        self.state = None  # um state errado, no lugar do que veio no pedido
        self.antes = lambda endereco: None  # o que acontece antes de Roberto responder
        self.pedido = self.pagina = self.linha = None

    def open(self, url: str) -> bool:
        self.pedido = urlsplit(url)
        self.campos = {nome: valor[0] for nome, valor in parse_qs(self.pedido.query).items()}
        self.google.desafio = self.campos["code_challenge"]
        self.linha = threading.Thread(target=self._responder)
        self.linha.start()
        return True

    def _responder(self) -> None:
        endereco = urlsplit(self.campos["redirect_uri"])
        self.antes((endereco.hostname, endereco.port))
        if self.resposta is not None:
            self.pagina = self.pegar((endereco.hostname, endereco.port),
                                     "/?" + urlencode(self.resposta | {"state": self.state or self.campos["state"]}))[1]

    @staticmethod
    def pegar(endereco: tuple[str, int], caminho: str) -> tuple[int, str]:
        conexao = http.client.HTTPConnection(*endereco, timeout=10)
        try:
            conexao.request("GET", caminho)
            resposta = conexao.getresponse()
            return resposta.status, resposta.read().decode()
        finally:
            conexao.close()


class Item21Autorizar(ComEnv):
    # Como Roberto pode ter deixado: BOM, comentários, linha em branco, espaço, fim de linha do Windows e nome desconhecido.
    ANTES = ("\ufeff# Minhas anotações\r\nMODO=simulado\r\n\r\n# GOOGLE_REFRESH_TOKEN=comentada\r\n"
             f"GOOGLE_CLIENT_ID={CLIENTE}\r\n  GOOGLE_CLIENT_SECRET = {SEGREDO}  \r\nGOOGLE_REFRESH_TOKEN={RENOVACAO}\r\n"
             "OUTRA=coisa com = no meio\r\n\r\n# fim, sem quebra de linha")

    def setUp(self):
        super().setUp()
        self.arquivo = self.pasta / ".env"
        self.arquivo.write_bytes(self.ANTES.encode())
        self.navegador = Navegador(self.google)
        for alvo in (mock.patch.object(autorizacao.webbrowser, "open", self.navegador.open),
                     mock.patch.object(autorizacao, "ESPERA", 20)):
            alvo.start()
            self.addCleanup(alvo.stop)

    def autorizar(self) -> tuple[int, str]:
        codigo, tela = self.comando("autorizar", "--env", self.arquivo)
        if self.navegador.linha:
            self.navegador.linha.join(20)
        self.assertEqual([chave for chave in CHAVES + CONTEUDO + NUMEROS if chave in tela + self.log.getvalue()], [])
        self.assertNotIn(self.navegador.campos["state"] if self.navegador.pedido else "sem pedido", tela)
        self.assertEqual([a.name for a in self.pasta.iterdir() if a.is_file()], [".env"])  # nenhum provisório para trás
        return codigo, tela

    def recusa(self, motivo: str) -> None:
        """O .env não muda nem é regravado, e a tela diz o motivo."""
        antes = self.arquivo.stat()
        codigo, tela = self.autorizar()
        depois = self.arquivo.stat()
        self.assertEqual(codigo, 2)
        self.assertIn(f"Erro: {motivo}. O .env ficou como estava.", tela)
        self.assertEqual(self.arquivo.read_bytes(), self.ANTES.encode())
        self.assertEqual((antes.st_mtime_ns, antes.st_ino), (depois.st_mtime_ns, depois.st_ino))
        self.assertNotIn("Perfil", tela)

    def test_aceita_grava_a_chave_e_roda_o_conferir(self):
        codigo, tela = self.autorizar()
        self.assertEqual(codigo, 0)
        self.assertEqual(self.arquivo.read_bytes(),
                         self.ANTES.replace(f"\r\nGOOGLE_REFRESH_TOKEN={RENOVACAO}", f"\r\nGOOGLE_REFRESH_TOKEN={NOVA}").encode())
        self.assertLess(tela.index("Acesso autorizado."), tela.index("Perfil roberto"))
        self.assertIn("  Lidas agora: 3\n", tela)
        self.assertIn("Resposta recebida", self.navegador.pagina)
        self.assertEqual([f["grant_type"] for f in self.google.formularios], ["authorization_code", "refresh_token"])
        self.assertEqual(self.google.formularios[1]["refresh_token"], NOVA)

    def test_o_pedido_ao_google(self):
        self.autorizar()
        campos = self.navegador.campos
        self.assertEqual((self.navegador.pedido.scheme, self.navegador.pedido.netloc, self.navegador.pedido.path),
                         ("https", "accounts.google.com", "/o/oauth2/v2/auth"))
        self.assertRegex(campos["redirect_uri"], r"^http://127\.0\.0\.1:\d+$")
        self.assertGreaterEqual(len(campos["state"]), 40)
        fixos = {n: v for n, v in campos.items() if n not in ("redirect_uri", "state", "code_challenge")}
        self.assertEqual(fixos, {"client_id": CLIENTE, "response_type": "code", "code_challenge_method": "S256",
                                 "scope": "https://www.googleapis.com/auth/business.manage", "access_type": "offline",
                                 "prompt": "consent"})
        troca = self.google.formularios[0]
        self.assertRegex(troca["code_verifier"], r"^[\w.~-]{43,128}$")
        self.assertNotIn(troca["code_verifier"], self.navegador.pedido.query)
        self.assertEqual((troca["code"], troca["redirect_uri"], troca["client_id"], troca["client_secret"]),
                         (CODIGO, campos["redirect_uri"], CLIENTE, SEGREDO))
        # Outra autorização, outros segredos.
        self.autorizar()
        self.assertNotEqual(self.navegador.campos["state"], campos["state"])
        self.assertNotEqual(self.google.formularios[2]["code_verifier"], troca["code_verifier"])

    def test_recusada(self):
        self.navegador.resposta = {"error": "access_denied"}
        self.recusa("o acesso foi recusado no navegador")
        self.assertIn("A autorização não foi feita", self.navegador.pagina)
        self.assertEqual(self.google.pedidos, [])

    def test_outro_erro_do_google_nao_leva_texto_estranho_para_a_tela(self):
        self.navegador.resposta = {"error": "invalid_scope"}
        self.recusa("o Google não autorizou (invalid_scope)")
        self.navegador.resposta = {"error": f"<b>{CODIGO}</b>"}
        self.recusa("o Google não autorizou (sem detalhe)")

    def test_state_errado(self):
        for state in ("outro", "não-é-ascii"):
            for resposta in ({"code": CODIGO}, {"error": "access_denied"}):
                with self.subTest(state=state, resposta=list(resposta)):
                    self.navegador.state, self.navegador.resposta = state, resposta
                    self.recusa("chegou uma resposta que não é a deste pedido (state diferente)")
                    self.assertIn("A autorização não foi feita", self.navegador.pagina)
        self.assertEqual(self.google.pedidos, [])

    def test_sem_o_escopo(self):
        for escopo in (None, "", "openid", ESCOPO + ".readonly"):
            with self.subTest(escopo=escopo):
                self.google.autorizacao["scope"] = escopo
                self.recusa("a autorização veio sem o acesso ao perfil no Google")
        del self.google.autorizacao["scope"]
        self.recusa("a autorização veio sem o acesso ao perfil no Google")
        self.google.autorizacao["scope"] = f"openid {ESCOPO}"
        self.assertEqual(self.autorizar()[0], 0)

    def test_sem_a_chave_de_renovacao(self):
        for chave in (None, "", "com espaço", "linha\nMODO=real"):
            with self.subTest(chave=chave):
                self.google.autorizacao["refresh_token"] = chave
                self.recusa("a autorização veio sem a chave de renovação")
        del self.google.autorizacao["refresh_token"]
        self.recusa("a autorização veio sem a chave de renovação")

    def test_tempo_esgotado(self):
        self.navegador.resposta = None
        with mock.patch.object(autorizacao, "ESPERA", 0.3):
            self.recusa("passaram 5 minutos sem resposta do navegador")
        self.assertEqual(ESPERA_DE_VERDADE, 5 * 60)

    def test_o_google_recusa_a_troca_do_codigo(self):
        self.google.erro = (401, {"error": "invalid_client", "error_description": SEGREDO})
        self.recusa("o Google recusou a autorização (código 401, invalid_client)")
        self.google.erro = OSError("fora do ar")
        self.recusa("o Google não respondeu")

    def test_sem_navegador(self):
        with mock.patch.object(autorizacao.webbrowser, "open", return_value=False):
            self.recusa("não consegui abrir o navegador")

    def test_conexao_vazia_e_icone_da_aba_nao_atrapalham(self):
        vistos = []

        def antes(endereco):
            self.addCleanup(socket.create_connection(endereco, 5).close)  # o navegador abre uma de reserva, calada
            vistos.extend(Navegador.pegar(endereco, caminho)[0] for caminho in ("/favicon.ico", "/", f"/outro?code={CODIGO}"))

        self.navegador.antes = antes
        self.assertEqual(self.autorizar()[0], 0)
        self.assertEqual(vistos, [404, 404, 404])

    def test_so_escuta_no_proprio_pc_e_fecha_a_porta(self):
        self.autorizar()
        endereco = urlsplit(self.navegador.campos["redirect_uri"])
        with self.assertRaises(OSError):
            socket.create_connection((endereco.hostname, endereco.port), 2)

    def test_edicao_feita_durante_a_espera_nao_se_perde(self):
        self.navegador.antes = lambda _: self.arquivo.write_bytes(self.ANTES.replace("OUTRA=coisa", "OUTRA=mudada").encode())
        self.assertEqual(self.autorizar()[0], 0)
        texto = self.arquivo.read_bytes().decode()
        self.assertIn("OUTRA=mudada com = no meio\r\n", texto)
        self.assertIn(f"\r\nGOOGLE_REFRESH_TOKEN={NOVA}\r\n", texto)

    def test_cada_jeito_de_escrever_a_linha(self):
        n = "GOOGLE_REFRESH_TOKEN"
        for antes, depois in (
            (f"A=1\n{n}=\nB=2\n", f"A=1\n{n}={NOVA}\nB=2\n"),
            (f"{n}=velha", f"{n}={NOVA}"),
            (f"\ufeff{n}=velha\r\nB=2\r\n", f"\ufeff{n}={NOVA}\r\nB=2\r\n"),
            (f"A=1\r\n {n} = 'velha'\r\n", f"A=1\r\n {n} ={NOVA}\r\n"),
            (f"{n}=uma\n{n}=duas\n", f"{n}={NOVA}\n{n}={NOVA}\n"),
            ("A=1\r\nB=2", f"A=1\r\nB=2\r\n{n}={NOVA}\r\n"),
            ("A=1\n", f"A=1\n{n}={NOVA}\n"),
            (f"#{n}=x\nX{n}=y\n", f"#{n}=x\nX{n}=y\n{n}={NOVA}\n"),
            ("", f"{n}={NOVA}\n"),
        ):
            with self.subTest(antes=antes):
                self.arquivo.write_bytes(antes.encode())
                autorizacao.gravar_chave(self.arquivo, NOVA)
                self.assertEqual(self.arquivo.read_bytes().decode(), depois)
                self.assertEqual(config.ler_env(self.arquivo)[n], NOVA)

    def test_env_aberto_em_outro_programa(self):
        provisorios = []

        def preso(de, para):
            provisorios.append(os.path.basename(de))
            raise PermissionError("preso")

        with mock.patch.object(autorizacao.arquivos.os, "replace", preso):
            self.recusa("não consegui gravar o .env (PermissionError): feche o arquivo e rode de novo")
        # O provisório cai na regra .env.* do .gitignore.
        self.assertEqual(provisorios, [".env.provisorio"])
        regras = (config.PASTA.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertLess(regras.index(".env.*"), regras.index("!servico/.env.exemplo"))

    def test_falta_o_cliente_ou_o_arquivo(self):
        self.arquivo.write_text("GOOGLE_CLIENT_ID=x\n", encoding="utf-8")
        self.assertIn("falta preencher no .env: GOOGLE_CLIENT_SECRET.", self.autorizar()[1])
        codigo, tela = self.comando("autorizar", "--env", self.pasta / "nao-existe")
        self.assertEqual((codigo, tela), (2, "Erro: não achei o arquivo .env.\n"))
        self.assertIsNone(self.navegador.pedido)

    def test_conferir_que_falha_depois_nao_desfaz_a_autorizacao(self):
        self.google.recusa_das_avaliacoes = RECUSA[403]
        codigo, tela = self.autorizar()
        self.assertEqual(codigo, 2)
        self.assertIn("Acesso autorizado. A chave está gravada no .env.", tela)
        self.assertIn("Não consegui conferir: o Google recusou a lista de avaliações (código 403, PERMISSION_DENIED).", tela)
        self.assertEqual(config.ler_env(self.arquivo)["GOOGLE_REFRESH_TOKEN"], NOVA)


class Item22AchaOPerfil(Caso):
    def buscas(self) -> list[str]:
        """O que foi pedido desde a última vez, sem as chaves: contas, locais ou avaliacoes."""
        nomes = [("contas" if "/v1/accounts?" in url else "locais" if "/locations?" in url else "avaliacoes")
                 for metodo, url in self.google.pedidos if metodo == "GET"]
        self.google.pedidos.clear()
        return nomes

    def test_acha_na_segunda_conta_e_na_segunda_pagina(self):
        self.ligar()
        self.passar()
        pedidos = [urlsplit(url) for metodo, url in self.google.pedidos if metodo == "GET"]
        contas, locais = "mybusinessaccountmanagement.googleapis.com/v1/accounts", "mybusinessbusinessinformation.googleapis.com/v1/accounts/"
        self.assertEqual([(p.netloc + p.path, parse_qs(p.query).get("pageToken")) for p in pedidos[:-1]], [
            (contas, None), (contas, ["pagina-2"]),
            (f"{locais}900000000000000001/locations", None),
            (f"{locais}900000000000000002/locations", None), (f"{locais}900000000000000002/locations", ["pagina-2"]),
        ])
        self.assertTrue(all(parse_qs(p.query)["readMask"] == ["name,metadata"] for p in pedidos if p.path.endswith("/locations")))
        self.assertEqual(pedidos[-1].path, "/v4/accounts/900000000000000002/locations/800000000000000003/reviews")

    def test_le_ate_a_ultima_pagina_e_guarda_so_na_memoria(self):
        self.google.contas["accounts/900000000000000002"] += [local(800000000000000009, "outro"), local(800000000000000010)]
        self.google.contas["accounts/900000000000000003"] = []
        self.ligar()
        self.passar()
        self.assertEqual(self.buscas(), ["contas"] * 3 + ["locais"] * (1 + 4 + 1) + ["avaliacoes"])
        self.coletar_agora()
        self.assertEqual(self.buscas(), ["avaliacoes"])
        self.ligar()
        self.passar()
        self.assertEqual(self.buscas(), ["contas"] * 3 + ["locais"] * 6 + ["avaliacoes"])

    def test_o_simulado_segue_o_mesmo_caminho(self):
        self.simulado = True
        self.google = GoogleFalso.da_rodada(1)
        self.ligar()
        self.passar()
        self.assertEqual(self.buscas(), ["contas"] * 2 + ["locais"] * 3 + ["avaliacoes"] * 2)
        self.assertGreater(len(self.enviadas()), 0)

    def test_uma_busca_serve_a_todos_os_perfis(self):
        self.ligar([PERFIL, Perfil("outro", "lugar-de-exemplo-1", "outro.json")])
        self.passar()
        self.assertEqual(self.buscas(), ["contas"] * 2 + ["locais"] * 3 + ["avaliacoes"] * 2)

    def test_perfil_ausente_avisa_qual_e_e_nao_derruba_o_outro(self):
        self.ligar([Perfil("clinica", "lugar-que-nao-esta", "clinica.json"), PERFIL])
        self.passar()
        aviso = [t for t in self.enviadas() if "Não consegui atualizar" in t]
        self.assertEqual(len(aviso), 1)
        self.assertIn("Motivo: o perfil clinica não está na conta do Google que deu a autorização.", aviso[0])
        self.assertIn("o perfil clinica não está", self.log.getvalue())
        self.assertIsNotNone(self.site())
        self.assertFalse((self.saida / "clinica.json").exists())
        # Entrou na conta: a tentativa seguinte acha.
        self.google.contas["accounts/900000000000000001"].append(local(800000000000000009, "lugar-que-nao-esta"))
        self.coletar_agora()
        self.assertTrue((self.saida / "clinica.json").exists())

    def test_conta_sem_nenhum_local(self):
        for contas in ({}, {"accounts/900000000000000001": []}):
            with self.subTest(contas=len(contas)):
                self.google.contas = contas
                self.ligar()
                with self.assertRaisesRegex(Falha, "o perfil roberto não está"):
                    self.servico.google.coletar(PERFIL)

    def test_403_e_404_fazem_procurar_de_novo(self):
        self.ligar()
        self.passar()
        self.buscas()
        for codigo in (403, 404):
            with self.subTest(codigo=codigo):
                self.google.recusa_das_avaliacoes = RECUSA[codigo]
                self.coletar_agora()
                self.assertEqual(self.buscas(), ["avaliacoes"])
                self.assertIn(f"o Google recusou a lista de avaliações (código {codigo}", self.log.getvalue())
                # O perfil mudou de conta e de número: a tentativa seguinte acha o lugar novo.
                self.google.recusa_das_avaliacoes = None
                self.google.contas = {"accounts/900000000000000007": [local(800000000000000000 + codigo, PERFIL.place_id)]}
                self.coletar_agora()
                self.assertEqual(self.google.pedidos[-1][1].split("?")[0].split("/v4/")[1],
                                 f"accounts/900000000000000007/locations/{800000000000000000 + codigo}/reviews")
                self.assertEqual(self.buscas(), ["contas", "locais", "avaliacoes"])

    def test_outra_falha_nao_faz_procurar_de_novo(self):
        self.ligar()
        self.passar()
        self.buscas()
        self.google.recusa_das_avaliacoes = RECUSA[500]
        self.coletar_agora()
        self.google.recusa_das_avaliacoes = None
        self.coletar_agora()
        self.assertEqual(self.buscas(), ["avaliacoes", "avaliacoes"])

    def test_formato_desconhecido_vira_falha(self):
        for contas in ({"accounts/1/../2": []}, {"accounts/900000000000000001": [{"metadata": {"placeId": "x"}}]},
                       {"accounts/900000000000000001": [{"name": "locations/1?x", "metadata": {"placeId": "x"}}]}):
            with self.subTest(contas=contas):
                self.google.contas = contas
                self.ligar()
                with self.assertRaisesRegex(Falha, "formato desconhecido"):
                    self.servico.google.coletar(PERFIL)

    def test_perfis_json_nao_tem_os_numeros(self):
        perfis = json.loads(config.PERFIS.read_text(encoding="utf-8"))
        self.assertEqual([sorted(p) for p in perfis], [["arquivo", "chave", "nome", "place_id"], ["chave", "nome", "place_id"]])

    def test_os_numeros_nao_vao_para_o_banco_o_log_o_site_nem_o_telegram(self):
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        self.google.recusa_das_avaliacoes = RECUSA[403]
        self.coletar_agora()
        self.google.erro = OSError(self.google.pedidos[-1][1])
        self.coletar_agora()
        self.banco.fechar()
        lugares = {a.name: a.read_bytes() for pasta in (self.dados, self.saida) for a in pasta.iterdir()}
        lugares |= {"log": self.log.getvalue().encode(), "telegram": json.dumps(self.tg.pedidos).encode()}
        self.assertLessEqual({"decisoes.sqlite", "avaliacoes.json", "log", "telegram"}, lugares.keys())
        self.assertEqual([(onde, p) for onde, cru in lugares.items() for p in NUMEROS if p.encode() in cru], [])
        self.assertEqual([(onde, p) for onde in ("decisoes.sqlite", "log") for p in CHAVES + ("xemplo",)
                          if p.encode() in lugares[onde]], [])


class Item23Conferir(ComEnv):
    def conferir(self, **outros) -> tuple[int, dict[str, str], str]:
        env = self.env(**{"GOOGLE_CLIENT_ID": CLIENTE, "GOOGLE_CLIENT_SECRET": SEGREDO, "GOOGLE_REFRESH_TOKEN": RENOVACAO} | outros)
        codigo, tela = self.comando("conferir", "--env", env)
        self.assertEqual([p for p in CHAVES + CONTEUDO + NUMEROS if p in tela + self.log.getvalue()], [])
        self.assertEqual(self.tg.pedidos, [])
        self.assertEqual([*self.dados.iterdir(), *self.saida.iterdir()], [])
        self.assertEqual({m for m, url in self.google.pedidos if "/token" not in url}, {"GET"} if codigo == 0 else mock.ANY)
        return codigo, dict(re.findall(r"^ +(.+?): (\S+)$", tela, re.MULTILINE)), tela

    def test_numeros_iguais_aos_dos_arquivos_falsos(self):
        for rodada in (1, 2):
            with self.subTest(rodada=rodada):
                self.google = GoogleFalso.da_rodada(rodada)
                codigo, numeros, tela = self.conferir()
                self.assertEqual(codigo, 0)
                self.assertTrue(tela.startswith("Perfil roberto: "))
                self.assertEqual(numeros, {
                    "Média": {1: "4,1", 2: "4,0"}[rodada], "Total no Google": "12", "Lidas agora": "12", "Com texto": "11",
                    "Só com estrelas": "1", "Anônimas": "1", 'Com "(Translated by Google)"': "2", 'Com "(Original)"': "1",
                    "Com resposta do dono": "6", "data de edição igual à da criação": "3",
                    "data de edição igual à da resposta": "2", "outra data de edição": "1",
                })
                # Contagem por fora, no texto dos arquivos.
                pasta = config.PASTA / "simulado"
                cru = "".join(a.read_text(encoding="utf-8") for a in pasta.glob(f"rodada_{rodada}_pagina_*.json"))
                for rotulo, marca in (("Lidas agora", '"reviewId"'), ("Com texto", '\n      "comment"'), ("Anônimas", '"isAnonymous": true'),
                                      ('Com "(Translated by Google)"', "(Translated by Google)"), ('Com "(Original)"', "(Original)"),
                                      ("Com resposta do dono", '"reviewReply"')):
                    self.assertEqual(int(numeros[rotulo]), cru.count(marca), rotulo)

    def test_limite_de_um_minuto_da_data_de_edicao(self):
        def respondida(n, editada, resposta):
            """Segundos depois da criação em que foi a última edição e a resposta."""
            return crua(n, quando=sp(1), editada=sp(1) + timedelta(seconds=editada)) | {"reviewReply": {
                "comment": "Resposta de exemplo.", "updateTime": (sp(1) + timedelta(seconds=resposta)).isoformat()}}

        dia = 86400
        sem_data = respondida(8, dia, dia)
        del sem_data["reviewReply"]["updateTime"]
        self.google.paginas = paginas([
            respondida(1, 0, dia), respondida(2, 60, dia), respondida(3, 0, 30),
            respondida(4, dia, dia), respondida(5, dia, dia + 60), respondida(6, dia, dia - 60),
            respondida(7, dia, dia + 61), sem_data, crua(9, editada=sp(3)),
        ])
        _, numeros, _ = self.conferir()
        self.assertEqual([numeros[r] for r in ("Com resposta do dono", "data de edição igual à da criação",
                                               "data de edição igual à da resposta", "outra data de edição")], ["8", "3", "3", "2"])

    def test_fala_com_o_google_de_verdade_em_qualquer_modo(self):
        self.google.paginas = paginas([crua(1), crua(2, None)], media=5, total=830)
        for outros in ({}, {"MODO": "simulado"}, {"MODO": "real"}, {"MODO": "outro", "TZ": "Lua/Mar"}):
            with self.subTest(outros=outros):
                self.google.pedidos.clear()
                codigo, numeros, _ = self.conferir(**outros)
                self.assertEqual((codigo, numeros["Média"], numeros["Total no Google"], numeros["Lidas agora"]), (0, "5", "830", "2"))
                self.assertTrue(self.google.pedidos)
        # Sem os falsos do teste, o caminho é o da rede de verdade.
        self.assertIs(Google.__init__.__defaults__[-1], rede.pedir)

    def test_falta_uma_chave(self):
        codigo, _, tela = self.conferir(GOOGLE_REFRESH_TOKEN="")
        self.assertEqual((codigo, tela), (2, "Erro: falta preencher no .env: GOOGLE_REFRESH_TOKEN.\n"))

    def test_falhas_dizem_o_motivo(self):
        for erro, motivo in (
            ((400, {"error": "invalid_grant", "error_description": RENOVACAO}), "(invalid_grant): rode o comando autorizar de novo"),
            ((403, {"error": {"status": "PERMISSION_DENIED", "message": SEGREDO}}), "o pedido da chave de acesso (código 403, PERMISSION_DENIED)"),
            (OSError(f"https://x/?{SEGREDO}"), "o Google não respondeu"),
        ):
            with self.subTest(motivo=motivo):
                self.google.erro = erro
                codigo, numeros, tela = self.conferir()
                self.assertEqual((codigo, numeros), (2, {}))
                self.assertIn(motivo, tela)

    def test_perfil_ausente_nao_esconde_os_outros(self):
        with mock.patch.object(config, "ler_perfis", return_value=[Perfil("clinica", "nao-esta", "c.json"), PERFIL]):
            codigo, numeros, tela = self.conferir()
        self.assertEqual((codigo, numeros["Lidas agora"]), (2, "3"))
        self.assertIn("Não consegui conferir: o perfil clinica não está na conta do Google que deu a autorização.", tela)


if __name__ == "__main__":
    unittest.main()
