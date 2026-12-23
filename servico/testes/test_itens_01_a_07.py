"""Seção 9, itens 1 a 7: coleta, aprovação, o que se guarda, publicação, edição, prazo e falha."""

import json
import re
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from avaliacoes import arquivos
from avaliacoes.servico import proximas_7h

from .apoio import CHAT, SP, Caso, crua, paginas, sp

PACOTE = Path(arquivos.__file__).parent


class Item01Coleta(Caso):
    def test_coleta_ao_subir_e_as_7h_de_sao_paulo(self):
        self.relogio.instante = sp(4, 23, 30)
        self.ligar()
        coletas = []
        original = self.servico.google.coletar
        self.servico.google.coletar = lambda p: coletas.append(self.relogio.agora().astimezone(SP)) or original(p)
        while self.relogio.agora() < sp(7, 8):
            self.passar()
        self.assertEqual([c.strftime("%d %H:%M") for c in coletas], ["04 23:30", "05 07:00", "06 07:00", "07 07:00"])
        self.assertTrue(all(c.second <= 1 for c in coletas[1:]))

    def test_proximas_7h(self):
        self.assertEqual(proximas_7h(sp(4, 6, 59), SP), sp(4, 7))
        self.assertEqual(proximas_7h(sp(4, 7), SP), sp(5, 7))
        self.assertEqual(proximas_7h(sp(4, 23), SP), sp(5, 7))

    def test_pedido_ao_google_e_todas_as_paginas(self):
        self.google.paginas = paginas([crua(n) for n in range(1, 131)])
        self.ligar()
        self.passar()
        pedidos = [urlsplit(url) for metodo, url in self.google.pedidos if "/reviews?" in url]
        self.assertEqual({p.netloc + p.path for p in pedidos}, {
            "mybusiness.googleapis.com/v4/accounts/900000000000000002/locations/800000000000000003/reviews"})
        filtros = [parse_qs(p.query) for p in pedidos]
        self.assertTrue(all(f["pageSize"] == ["50"] and f["orderBy"] == ["updateTime desc"] for f in filtros))
        self.assertEqual([f.get("pageToken") for f in filtros], [None, ["pagina-2"], ["pagina-3"]])
        self.assertEqual(len(self.banco.do_perfil("roberto")), 130)

    def test_pagina_que_falha_derruba_a_coleta_inteira(self):
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        antes = self.site()
        folhas = paginas([crua(n) for n in range(2, 60)])
        folhas[1] = {"reviews": [{"reviewId": "id-99"}]}
        self.google.paginas = folhas
        self.coletar_agora()
        self.assertEqual(self.site(), antes)
        self.assertNotIn("id-59", self.banco.do_perfil("roberto"))

    def test_lista_que_nao_termina_e_resposta_vazia_viram_falha(self):
        for folhas in ([{"reviews": [crua(1)], "averageRating": 5, "totalReviewCount": 1, "nextPageToken": "x"}] * 2, [{}]):
            with self.subTest(folhas=len(folhas)):
                self.ligar()
                self.google.paginas = paginas([crua(1)])
                self.coletar_agora()
                self.google.paginas = folhas
                self.coletar_agora()
                self.assertEqual(self.linha(1).decisao, "pendente")
                self.assertIn("Coleta falhou", self.log.getvalue())

    def test_so_um_arquivo_fala_com_o_google(self):
        falam = [a.name for a in PACOTE.glob("*.py") if re.search(r"googleapis|accounts\.google", a.read_text(encoding="utf-8"))]
        self.assertEqual(falam, ["google.py"])


class Item02Aprovacao(Caso):
    def test_cada_avaliacao_vai_com_os_dois_botoes_e_so_publica_a_aprovada(self):
        self.ligar()
        self.passar()
        self.assertEqual(len(self.enviadas()), 3)
        self.assertEqual(self.rotulos(1), ["Publicar", "Não publicar"])
        self.assertEqual(self.no_site(), [])
        self.tocar(1, "Publicar")
        self.tocar(2, "Não publicar")
        self.assertEqual(self.no_site(), ["Exemplo 1"])

    def test_primeira_rodada_manda_so_as_20_mais_recentes(self):
        todas = [crua(n) for n in range(1, 831)]
        self.google.paginas = paginas(todas)
        self.ligar()
        self.passar()
        self.assertEqual(len(self.enviadas()), 20)
        decisoes = {n: self.linha(n).decisao for n in (1, 20, 21, 830)}
        self.assertEqual(decisoes, {1: "pendente", 20: "pendente", 21: "antiga", 830: "antiga"})
        # No dia seguinte: uma nova e uma antiga editada vão; as outras antigas, não.
        todas[499] = crua(500, "Texto de exemplo editado.", editada=sp(5, 1))
        self.google.paginas = paginas([crua(0, quando=sp(5, 2))] + todas)
        self.ir_para(sp(5, 7))
        self.assertEqual(len(self.enviadas()), 22)
        self.assertIn("Exemplo 500", self.enviadas()[-2])
        self.assertIn("Exemplo 0", self.enviadas()[-1])

    def test_so_obedece_ao_chat_de_roberto(self):
        self.ligar()
        self.passar()
        pedidos = len(self.tg.pedidos)
        numero = self.linha(1).mensagens[-1]
        self.tg.tocar(numero, "Publicar", de=999)
        self.tg.escrever("/start", de=999)
        self.passar()
        self.assertEqual(self.no_site(), [])
        self.assertEqual(self.linha(1).decisao, "pendente")
        self.assertEqual({acao for acao, _ in self.tg.pedidos[pedidos:]}, {"getUpdates"})
        self.assertTrue(all(d["chat_id"] == CHAT for _, d in self.tg.pedidos if "chat_id" in d))

    def test_telegram_fora_do_ar_nao_perde_avaliacao(self):
        self.ligar()
        self.tg.fora_do_ar = True
        self.passar(3)
        self.assertEqual(self.enviadas(), [])
        self.tg.fora_do_ar = False
        self.passar()
        self.assertEqual(len(self.enviadas()), 3)


class Item03OQueSeGuarda(Caso):
    def test_colunas_do_banco(self):
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        colunas = [c[1] for c in self.banco.conexao.execute("PRAGMA table_info(avaliacoes)")]
        self.assertEqual(colunas, ["numero", "perfil", "id_google", "decisao", "editada_em", "decidida_em", "enviada_em",
                                   "mensagens"])
        valores = [v for linha in self.banco.conexao.execute("SELECT * FROM avaliacoes") for v in linha]
        self.assertFalse([v for v in valores if "xemplo" in str(v)])

    def test_pasta_de_dados_so_tem_o_previsto(self):
        self.ligar()
        self.passar()
        self.assertEqual({a.name for a in self.dados.iterdir()}, {"decisoes.sqlite", "ultima_execucao"})
        # Cópia simples do arquivo, como a da infra, abre e tem as linhas.
        copia = self.pasta / "copia.sqlite"
        copia.write_bytes((self.dados / "decisoes.sqlite").read_bytes())
        conexao = sqlite3.connect(copia)
        self.addCleanup(conexao.close)
        self.assertEqual(conexao.execute("SELECT count(*) FROM avaliacoes").fetchone(), (3,))


class Item04Publicacao(Caso):
    def test_formato_do_arquivo(self):
        self.google.paginas = paginas([crua(1, quando=sp(3, 22))], media=4.9, total=830)
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        self.assertEqual(self.site(), {
            "gerado_em": "2027-01-04T15:00:00Z", "media": 4.9, "total": 830,
            "avaliacoes": [{"autor": "Exemplo 1", "nota": 5, "texto": "Texto de exemplo.", "data": "2027-01-03",
                            "link": "https://search.google.com/local/reviews?placeid=ChIJc_K1E6kjGZURsByBGtpQWkg"}],
        })

    def test_no_maximo_6_da_mais_recente_para_a_mais_antiga(self):
        self.google.paginas = paginas([crua(n) for n in range(1, 10)])
        self.ligar()
        self.passar()
        for n in (9, 3, 1, 5, 7, 2, 8):
            self.tocar(n, "Publicar")
        self.assertEqual(self.no_site(), [f"Exemplo {n}" for n in (1, 2, 3, 5, 7, 8)])

    def test_grava_ao_lado_e_renomeia(self):
        self.ligar()
        self.passar()
        alvo = self.saida / "avaliacoes.json"
        antes = alvo.read_bytes()
        with mock.patch.object(arquivos.os, "replace", side_effect=OSError("queda no meio")):
            self.tg.tocar(self.linha(1).mensagens[-1], "Publicar")
            self.passar()
        self.assertEqual(alvo.read_bytes(), antes)
        # O toque não se perde: a volta seguinte grava.
        self.passar()
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.assertEqual([a.name for a in self.saida.iterdir()], ["avaliacoes.json"])

    def test_vps_reinicia_e_o_volume_volta_vazio(self):
        self.ligar()
        self.passar()
        self.tocar(2, "Publicar")
        (self.saida / "avaliacoes.json").unlink()
        enviadas = len(self.enviadas())
        self.ligar()
        self.passar()
        self.assertEqual(self.no_site(), ["Exemplo 2"])
        self.assertEqual(len(self.enviadas()), enviadas)

    def test_perfis_em_lista(self):
        from avaliacoes.comum import Perfil
        from .apoio import PERFIL
        self.ligar([PERFIL, Perfil("outro", "lugar-de-exemplo-1", "outro.json")])
        self.passar()
        self.assertEqual({a.name for a in self.saida.iterdir()}, {"avaliacoes.json", "outro.json"})
        self.assertEqual(len(self.enviadas()), 6)


class Item05EditadaOuApagada(Caso):
    def setUp(self):
        super().setUp()
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        self.tocar(2, "Publicar")

    def test_editada_sai_do_site_e_volta_para_aprovacao(self):
        velha = self.linha(1).mensagens[-1]
        self.google.paginas = paginas([crua(1, "Texto de exemplo, versão nova.", editada=sp(5, 1)), crua(2), crua(3)])
        self.ir_para(sp(5, 7))
        self.assertEqual(self.no_site(), ["Exemplo 2"])
        self.assertIn("editada pelo autor", self.enviadas()[-1])
        self.assertIn("versão nova", self.enviadas()[-1])
        self.assertNotIn("Exemplo", self.tg.mensagens[velha]["texto"])
        self.assertEqual(self.tg.mensagens[velha]["botoes"], [])
        # Toque atrasado na mensagem velha não publica o texto que Roberto não viu.
        self.tg.tocar_dado(velha, f"publicar:{self.linha(1).numero}")
        self.passar()
        self.assertEqual(self.no_site(), ["Exemplo 2"])
        self.tocar(1, "Publicar")
        self.assertEqual(self.site()["avaliacoes"][0]["texto"], "Texto de exemplo, versão nova.")

    def test_apagada_sai_na_rodada_seguinte(self):
        self.google.paginas = paginas([crua(2), crua(3)])
        self.ir_para(sp(5, 7))
        self.assertEqual(self.no_site(), ["Exemplo 2"])
        self.assertEqual(self.linha(1).decisao, "apagada")
        textos = [m["texto"] for m in self.tg.mensagens.values()]
        self.assertFalse([t for t in textos if "Exemplo 1" in t])
        self.assertTrue([t for t in textos if "Foi apagada no Google" in t])
        # Se voltar ao Google, volta para aprovação, e não direto para o site.
        self.google.paginas = paginas([crua(1), crua(2), crua(3)])
        self.ir_para(sp(6, 7))
        self.assertEqual(self.no_site(), ["Exemplo 2"])
        self.assertEqual(self.rotulos(1), ["Publicar", "Não publicar"])


class Item06PrazoDoGoogle(Caso):
    def setUp(self):
        super().setUp()
        self.relogio.instante = sp(4, 7)
        self.ligar()
        self.passar()
        self.tocar(1, "Publicar")
        self.google.erro = OSError("fora do ar")

    def test_30_dias_sem_coleta_apagam_o_conteudo(self):
        self.ir_para(sp(4, 7) + timedelta(days=30) - timedelta(minutes=2))
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.assertTrue(self.servico.coletas)
        self.ir_para(sp(4, 7) + timedelta(days=30))
        self.assertIsNone(self.site())
        self.assertEqual(self.servico.coletas, {})

    def test_vale_tambem_depois_de_reiniciar(self):
        self.relogio.instante = sp(4, 7) + timedelta(days=29)
        self.ligar()
        self.passar()
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.ir_para(sp(4, 7) + timedelta(days=30))
        self.assertIsNone(self.site())

    def test_mudar_uma_decisao_nao_renova_o_prazo(self):
        antes = self.site()["gerado_em"]
        self.relogio.instante = sp(20, 12)
        self.tocar(2, "Publicar")
        self.assertEqual(self.no_site(), ["Exemplo 1", "Exemplo 2"])
        self.assertEqual(self.site()["gerado_em"], antes)

    def test_a_coleta_diaria_renova(self):
        self.google.erro = None
        for dia in range(1, 41):
            self.ir_para(sp(4, 7) + timedelta(days=dia))
        self.assertEqual(self.no_site(), ["Exemplo 1"])


class Item07Falha(Caso):
    def avisos(self):
        return [t for t in self.enviadas() if "Não consegui atualizar" in t]

    def test_um_aviso_por_dia_com_o_motivo(self):
        self.ligar()
        self.passar()
        self.google.erro = (403, {"error": {"status": "PERMISSION_DENIED"}})
        while self.relogio.agora() < sp(6, 23):
            self.passar()
        self.assertEqual(len(self.avisos()), 2)
        self.assertIn("código 403, PERMISSION_DENIED", self.avisos()[0])
        self.assertIn("04/01/2027 às 12h00", self.avisos()[0])
        self.assertIn("saem em 03/02/2027", self.avisos()[0])

    def test_reiniciar_no_mesmo_dia_nao_repete_o_aviso(self):
        self.google.erro = OSError("fora do ar")
        for _ in range(4):
            self.ligar()
            self.passar()
        self.assertEqual(len(self.avisos()), 1)
        self.assertIn("O site está sem avaliações", self.avisos()[0])

    def test_motivos(self):
        for erro, motivo in (
            ((400, {"error": "invalid_grant"}), "invalid_grant"),
            (OSError("x"), "o Google não respondeu"),
            ((500, {}), "código 500"),
        ):
            with self.subTest(motivo=motivo):
                self.google.erro = erro
                (self.dados / "ultimo_aviso").unlink(missing_ok=True)
                self.ligar()
                self.passar()
                self.assertIn(motivo, self.avisos()[-1])

    def test_tenta_de_novo_a_cada_hora_e_volta_sozinho(self):
        self.google.erro = OSError("fora do ar")
        self.ligar()
        self.passar()
        self.assertEqual(self.servico.proxima_coleta - self.relogio.agora() <= timedelta(hours=1), True)
        self.google.erro = None
        while self.relogio.agora() < sp(4, 13, 2):
            self.passar()
        self.assertIsNotNone(self.site())

    def test_defeito_no_programa_tambem_avisa(self):
        self.ligar()
        self.servico._comparar = lambda *_: {}["Texto de exemplo"]
        self.passar()
        self.assertTrue(re.search(r"erro interno do programa \(KeyError em test_itens_01_a_07.py:\d+\)", self.avisos()[0]))
        self.assertNotIn("Texto de exemplo", self.avisos()[0] + self.log.getvalue())


if __name__ == "__main__":
    unittest.main()
