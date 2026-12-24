"""Seção 9A, itens 1 a 9 e 15: a conversa com o bot, o menu, a gravação no Google, o desfazer e as falhas."""

import ast
import json
import re
import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qsl, urlsplit

from avaliacoes import arquivos, config, horarios, rede
from avaliacoes import mensagens_horarios as textos
from avaliacoes.telegram import LIMITE_DO_TEXTO, MARCA_DO_SIMULADO, tamanho

from .apoio import CHAT, RENOVACAO, SEGREDO, TOKEN
from .apoio_horarios import (CLINICA, ERRO_500, FORA_DO_AR, OS_DOIS, OS_QUATRO, PERFIS, ROBERTO, SO_CLINICA, SO_ROBERTO, ComHorarios,
                             em, marcada)

PACOTE = Path(arquivos.__file__).parent
D = date
NAVEGANTES = D(2027, 2, 2)
# Onze datas marcadas à mão, com o que o programa não escreve: endDate, minutos, campos vazios e um campo desconhecido.
ONZE = [marcada(15, 2, 2027), marcada(16, 2, 2027), marcada(1, 3, 2027, "08:00-12:00"), marcada(2, 3, 2027, "00:00-06:00"),
        marcada(3, 3, 2027, "13:30-17:45", endDate={"year": 2027, "month": 3, "day": 3}), marcada(4, 3, 2027, campoNovo={"a": [1]}),
        marcada(5, 3, 2027, "08:00-12:00"), marcada(5, 3, 2027, "14:00-18:00"), marcada(8, 3, 2027), marcada(20, 12, 2026),
        marcada(9, 3, 2027, closed=False, openTime={"hours": 9}, closeTime={"hours": 24})]


class Queda(BaseException):
    """O programa morre no meio, sem tempo de tratar nada."""


class Menu(ComHorarios):
    """Item 15: o menu da barra, cadastrado uma vez a cada subida."""

    COMANDOS = ["ajuda", "tutorial", "datas"]

    def rodar(self, voltas: int = 3) -> None:
        """Sobe pela porta da frente, dá algumas voltas e cai."""
        self.ligar(PERFIS)
        passo, feitas = self.servico.passo, []

        def contado():
            if len(feitas) == voltas:
                raise Queda
            feitas.append(1)
            passo()

        with mock.patch.object(self.servico, "passo", contado), self.assertRaises(Queda):
            self.servico.rodar()

    def cadastros(self) -> list[dict]:
        return [dados for acao, dados in self.tg.pedidos if acao == "setMyCommands"]

    def test_uma_vez_por_subida_e_so_na_conversa_de_roberto(self):
        self.rodar()
        self.assertEqual(self.tg.pedidos[0][0], "setMyCommands")
        self.assertEqual(len(self.cadastros()), 1)
        self.assertEqual(self.cadastros()[0]["scope"], {"type": "chat", "chat_id": CHAT})
        self.assertEqual(list(self.tg.menus), ["chat"])
        self.assertEqual([nome for nome, _ in self.tg.menus["chat"]], self.COMANDOS)
        self.rodar()
        self.assertEqual(len(self.cadastros()), 2)

    def test_todo_item_do_menu_funciona_com_um_toque(self):
        self.rodar()
        for nome, comeco in zip(self.COMANDOS, ("Mande o pedido assim:", "Como mudar o horário no Google", "Datas marcadas no Google"), strict=True):
            self.assertTrue(self.dizer(f"/{nome}").startswith(comeco))

    def test_falha_no_cadastro_nao_derruba_nem_avisa(self):
        recusas = [(400, {"ok": False, "description": "Bad Request: chat not found"}), (401, {"ok": False}), (404, {"ok": False}),
                   (500, {"ok": False}), (429, {"ok": False}), (200, {})]
        for resposta in recusas:
            with self.subTest(resposta=resposta):
                self.log.truncate(0)
                self.tg.respostas_forcadas = [resposta]
                self.rodar()
                self.assertEqual(self.cadastros(), [])  # recusado, e sem nova tentativa
                self.assertIn("Menu do Telegram não cadastrado: ", self.log.getvalue())
                self.assertIn("Execução boa registrada.", self.log.getvalue())
        self.assertEqual([t for t in self.enviadas() if "menu" in t.lower() or "Não consegui" in t or "Deu erro" in t], [])
        self.assertIn("Fechar terça-feira", self.dizer("/fechar 02/02"))

    def test_telegram_fora_do_ar_na_subida(self):
        self.tg.fora_do_ar = True
        self.rodar(voltas=1)
        self.assertIn("Menu do Telegram não cadastrado: o Telegram não respondeu (setMyCommands).", self.log.getvalue())
        self.assertNotIn(TOKEN, self.log.getvalue())
        self.tg.fora_do_ar = False
        self.passar(2)
        self.assertEqual(self.dizer("/ajuda"), textos.AJUDA)

    def test_resposta_que_o_programa_nao_espera(self):
        with mock.patch.object(self.tg, "_setMyCommands", side_effect=ValueError("resposta estranha"), create=True):
            self.rodar()
        self.assertIn("Menu do Telegram não cadastrado", self.log.getvalue())


class Ensina(unittest.TestCase):
    """Item 15: toda frase que ensina um comando o mostra com a barra, e os textos cabem numa mensagem."""

    COMANDO = r"(?:fechar|abrir|hor[aá]rio|datas|ajuda|tutorial|help)"

    def test_nenhuma_frase_ensina_comando_sem_a_barra(self):
        """Vale para todo texto escrito nos módulos que falam com Roberto, inclusive o das falhas raras."""
        vistas = 0
        for nome in ("pedidos", "mensagens_horarios", "agenda", "horarios", "feriados", "google", "mensagens", "servico", "telegram"):
            arvore = ast.parse((PACOTE / f"{nome}.py").read_text(encoding="utf-8"))
            for no in ast.walk(arvore):
                if isinstance(no, ast.JoinedStr):  # f"...": o que é calculado vira uma data qualquer
                    frase = "".join(p.value if isinstance(p, ast.Constant) else "02/02" for p in no.values)
                elif isinstance(no, ast.Constant) and isinstance(no.value, str):
                    frase = no.value
                else:
                    continue
                vistas += len(re.findall(rf"/{self.COMANDO}\b", frase))
                with self.subTest(modulo=nome, frase=frase[:80]):
                    self.assertNotRegex(frase, rf"(?i)\b(?:escreva|mande)(?: assim)?:? \"?{self.COMANDO}\b")
                    # Em minúscula e sem acento é comando. "Fechar 02/02" e "o horário 02/02" são a pergunta.
                    self.assertNotRegex(frase, r"(?<![/\w])(?:fechar|abrir|horario) \d\d/\d\d")
                    self.assertNotRegex(frase, r"(?i)\bescreva(?: assim)?:? \d\d/\d\d")
        self.assertGreater(vistas, 20)

    def test_cabem_numa_mensagem(self):
        recusa = 'Não entendi "' + '" e "'.join(["🙂" * 40] * 3) + '" e não fiz nada.\n\n'
        for texto in (textos.AJUDA, textos.TUTORIAL, recusa + textos.AJUDA):
            self.assertLessEqual(tamanho(f"{MARCA_DO_SIMULADO}\n{texto}"), LIMITE_DO_TEXTO)


class LinhasDaTabela(ComHorarios):
    """Item 5: cada linha da tabela, da mensagem ao que fica no Google."""

    AGORA = em(24, 12, 2026)

    def setUp(self):
        super().setUp()
        for perfil in (ROBERTO, CLINICA):  # sem lembretes de fim de ano no meio
            self.marcar(perfil, *(marcada(d, m, a, "08:00-10:00") for d, m, a in ((24, 12, 2026), (25, 12, 2026), (31, 12, 2026), (1, 1, 2027))))
        self.subir()

    def test_fechar_02_02(self):
        self.assertEqual(self.dizer("fechar 02/02"),
                         "Fechar terça-feira, 02/02/2027?\nHoje no Google:\nDr. Roberto: 8h45 às 18h\nClínica: 8h às 18h")
        self.assertEqual(self.botoes, OS_QUATRO)
        self.assertEqual(self.gravacoes() + self.gravacoes(ensaio=True), [])
        self.assertEqual(self.apertar(OS_DOIS), "Feito e conferido no Google: terça-feira, 02/02/2027, fechado nos dois perfis.")
        self.assertEqual(self.botoes, ["Desfazer"])
        self.assertEqual(self.datas(ROBERTO)[NAVEGANTES] + self.datas(CLINICA)[NAVEGANTES], "fechado" * 2)

    def test_fechar_26_12_a_02_01(self):
        texto = self.dizer("fechar 26/12 a 02/01")
        self.assertEqual(texto.split("\n")[0], "Fechar de sábado, 26/12/2026, a sábado, 02/01/2027 (8 dias)?")
        # Do período, só as datas que já têm marcação.
        self.assertEqual(texto.split("\n")[1:], ["Já marcadas no Google:"] + [
            f"{nome}: de quinta-feira, 31/12/2026, a sexta-feira, 01/01/2027: 8h às 10h" for nome in ("Dr. Roberto", "Clínica")])
        self.assertEqual(self.apertar(OS_DOIS),
                         "Feito e conferido no Google: de sábado, 26/12/2026, a sábado, 02/01/2027 (8 dias), fechado nos dois perfis.")
        for perfil in (ROBERTO, CLINICA):
            datas = self.datas(perfil)
            self.assertEqual([d for d, como in datas.items() if como == "fechado"], [D(2026, 12, 26) + timedelta(days=n) for n in range(8)])
            self.assertEqual(datas[D(2026, 12, 25)], "8:0-10:0")
        self.assertEqual(len(self.gravacoes()), 2)  # um PATCH por perfil, com quantos dias forem

    def test_escrita_apressada_do_pedido_ao_google(self):
        self.assertEqual(self.dizer("fecha 02/02").split("\n")[0], "Fechar terça-feira, 02/02/2027?")
        self.assertEqual(self.gravacoes(), [])  # a tolerância não dispensa o toque
        self.apertar(OS_DOIS)
        self.assertEqual(self.datas(ROBERTO)[NAVEGANTES], "fechado")
        self.assertIn("voltar ao horário normal?", self.dizer("reabre 02/02"))
        self.apertar(SO_ROBERTO)
        self.assertNotIn(NAVEGANTES, self.datas(ROBERTO))
        self.assertIn("para 8h às 12h?", self.dizer("02/02 das 8 às 12"))
        self.apertar(SO_ROBERTO)
        self.assertEqual((self.datas(ROBERTO)[NAVEGANTES], self.datas(CLINICA)[NAVEGANTES]), ("8:0-12:0", "fechado"))

    def test_periodo_sem_nada_marcado_mostra_so_a_pergunta(self):
        self.assertEqual(self.dizer("fechar 08/02 a 12/02"), "Fechar de segunda-feira, 08/02/2027, a sexta-feira, 12/02/2027 (5 dias)?")

    def test_fechar_08_02_e_09_02(self):
        self.assertEqual(self.dizer("fechar 08/02 e 09/02"),
                         "Fechar segunda-feira, 08/02/2027, e terça-feira, 09/02/2027?\nHoje no Google:\n"
                         "Dr. Roberto: 08/02, 8h45 às 18h; 09/02, 8h45 às 18h\nClínica: 08/02, 8h às 18h; 09/02, 8h às 18h")
        self.assertIn("fechado no perfil da clínica", self.apertar(SO_CLINICA))
        self.assertEqual([self.datas(CLINICA)[D(2027, 2, d)] for d in (8, 9)], ["fechado"] * 2)
        self.assertNotIn(D(2027, 2, 8), self.datas(ROBERTO))

    def test_31_12_das_8h_as_12h(self):
        texto = self.dizer("30/12 das 8h às 12h30")
        self.assertEqual(texto, "Trocar o horário de quarta-feira, 30/12/2026, para 8h às 12h30?\nHoje no Google:\n"
                                "Dr. Roberto: 8h45 às 13h\nClínica: 8h às 18h")
        self.assertEqual(self.apertar(OS_DOIS), "Feito e conferido no Google: quarta-feira, 30/12/2026, das 8h às 12h30 nos dois perfis.")
        self.assertEqual({self.datas(p)[D(2026, 12, 30)] for p in (ROBERTO, CLINICA)}, {"8:0-12:30"})

    def test_num_dia_so_vale_em_dia_sem_atendimento(self):
        texto = self.dizer("07/01 das 8h às 12h")  # uma quinta-feira extra
        self.assertIn("Dr. Roberto: sem atendimento", texto)
        self.apertar(SO_ROBERTO)
        self.assertEqual(self.datas(ROBERTO)[D(2027, 1, 7)], "8:0-12:0")

    def test_no_periodo_so_vale_nos_dias_em_que_o_perfil_atende(self):
        self.marcar(ROBERTO, marcada(5, 1, 2027))
        self.assertIn("Vale só nos dias em que cada perfil atende. Dia já fechado continua fechado.", self.dizer("04/01 a 10/01 das 9h às 12h"))
        self.apertar(OS_DOIS)
        self.assertEqual({f"{d:%d}": como for d, como in self.datas(ROBERTO).items()}, {"04": "9:0-12:0", "05": "fechado", "06": "9:0-12:0", "08": "9:0-12:0"})
        self.assertEqual([d.day for d, como in self.datas(CLINICA).items() if como == "9:0-12:0"], [4, 5, 6, 7, 8])

    def test_fechar_31_12_as_12h(self):
        # Cada perfil abre no próprio horário. Quinta, o Dr. Roberto não atende.
        self.assertIn("Dr. Roberto: não atende nesse dia", self.dizer("fechar 31/12 às 12h"))
        self.assertEqual(self.botoes, [SO_CLINICA, "Cancelar"])
        self.dizer("fechar 08/01 às 12h")
        self.assertEqual(self.apertar(OS_DOIS), "Feito e conferido no Google: sexta-feira, 08/01/2027, fechando às 12h nos dois perfis.")
        self.assertEqual([self.datas(p)[D(2027, 1, 8)] for p in (ROBERTO, CLINICA)], ["11:0-12:0", "8:0-12:0"])
        self.assertIn("Dr. Roberto: só abre às 11h nesse dia", self.dizer("fechar 15/01 às 10h"))
        self.assertEqual(self.botoes, [SO_CLINICA, "Cancelar"])

    def test_abrir_02_02(self):
        self.marcar(ROBERTO, *ONZE, marcada(2, 2, 2027))
        self.assertEqual(self.dizer("abrir 02/02"), "Tirar a marcação de terça-feira, 02/02/2027, e voltar ao horário normal?\n"
                                                    "Hoje no Google:\nDr. Roberto: fechado\nClínica: não tem marcação nesse dia")
        self.assertEqual(self.botoes, [SO_ROBERTO, "Cancelar"])
        self.assertEqual(self.apertar(SO_ROBERTO), "Feito e conferido no Google: terça-feira, 02/02/2027, no horário normal no perfil do Dr. Roberto.")
        self.assertEqual(self.no_google(ROBERTO), ONZE)

    def test_abrir_a_unica_data_esvazia_a_lista(self):
        self.marcar(ROBERTO, marcada(2, 2, 2027))
        self.dizer("abrir 02/02")
        self.apertar(SO_ROBERTO)
        self.assertEqual(self.no_google(ROBERTO), [])

    def test_datas(self):
        self.marcar(ROBERTO, *ONZE)
        self.marcar(CLINICA)
        self.assertEqual(self.dizer("datas"), "\n".join([
            "Datas marcadas no Google, de hoje em diante:", "", "Dr. Roberto:",
            "de segunda-feira, 15/02/2027, a terça-feira, 16/02/2027: fechado", "segunda-feira, 01/03/2027: 8h às 12h",
            "terça-feira, 02/03/2027: 0h às 6h", "quarta-feira, 03/03/2027: 13h30 às 17h45", "quinta-feira, 04/03/2027: fechado",
            "sexta-feira, 05/03/2027: 8h às 12h e 14h às 18h", "segunda-feira, 08/03/2027: fechado", "terça-feira, 09/03/2027: 9h às 0h",
            "", "Clínica:", "nenhuma"]))
        self.assertEqual(self.botoes, [])

    def test_ajuda_start_e_o_que_nao_entende_mostram_os_exemplos(self):
        for texto in ("ajuda", "/start", "/help", "bom dia", "fechar 31/12 depois do almoço"):
            with self.subTest(texto=texto):
                resposta = self.dizer(texto)
                self.assertTrue(resposta.endswith(textos.AJUDA))
                for exemplo in ("/fechar 02/02\n", "/fechar 26/12 a 02/01\n", "/fechar 08/02 e 09/02\n", "/horario 31/12 das 8h às 12h\n",
                                "/fechar 31/12 às 12h\n", "/abrir 02/02\n", "/datas\n"):
                    self.assertIn("\n" + exemplo, resposta)
                self.assertEqual(self.botoes, [])
        self.assertTrue(resposta.startswith('Não entendi "depois" e "almoço" e não fiz nada.'))
        self.assertEqual(self.gravacoes() + self.gravacoes(ensaio=True), [])

    def test_tutorial(self):
        for texto in ("/tutorial", "tutorial"):
            self.assertEqual(self.dizer(texto), textos.TUTORIAL)
            self.assertEqual(self.botoes, [])

    def test_comando_horario_do_pedido_ao_desfazer(self):
        self.assertEqual(self.dizer("/horario 24/02 das 8h às 12h"),
                         "Trocar o horário de quarta-feira, 24/02/2027, para 8h às 12h?\nHoje no Google:\nDr. Roberto: 8h45 às 13h\nClínica: 8h às 18h")
        self.assertEqual((self.botoes, self.gravacoes()), (OS_QUATRO, []))
        self.assertEqual(self.apertar(OS_DOIS), "Feito e conferido no Google: quarta-feira, 24/02/2027, das 8h às 12h nos dois perfis.")
        self.assertEqual([self.datas(perfil)[D(2027, 2, 24)] for perfil in (ROBERTO, CLINICA)], ["8:0-12:0"] * 2)
        self.assertTrue(self.apertar("Desfazer").startswith("Desfeito e conferido no Google: quarta-feira, 24/02/2027"))
        self.assertNotIn(D(2027, 2, 24), self.datas(ROBERTO))

    def test_comando_sem_data_recebe_so_o_que_falta(self):
        for texto, resposta in (("/fechar", "Falta a data. Escreva assim: /fechar 02/02"), ("/abrir", "Falta a data. Escreva assim: /abrir 02/02"),
                                ("/horario", "Faltam a data e as horas. Escreva assim: /horario 24/02 das 8h às 12h")):
            self.assertEqual(self.dizer(texto), resposta)
            self.assertEqual(self.botoes, [])
        self.assertEqual(self.gravacoes() + self.gravacoes(ensaio=True), [])

    def test_recusas_chegam_com_o_motivo_e_sem_botao(self):
        antes = len(self.google.pedidos)
        for texto, motivo in (("fechar quarta, 02/02", "02/02/2027 é terça-feira, e você escreveu quarta. Escreva de novo."),
                              ("fechar 02/02/2026", "02/02/2026 já passou. Escreva de novo."),
                              ("fechar 01/02 a 30/04", "O pedido tem 89 dias, e o máximo é 60. Escreva um período menor."),
                              ("fechar 02/02/2028", "02/02/2028 está a mais de 12 meses. Escreva uma data mais próxima."),
                              ("31/12 das 12h às 8h", "A hora final, 8h, tem de ser depois da inicial, 12h. Escreva de novo.")):
            with self.subTest(texto=texto):
                self.assertEqual(self.dizer(texto), motivo)
                self.assertEqual(self.botoes, [])
        self.assertEqual(len(self.google.pedidos), antes)

    def test_mensagem_sem_texto_recebe_os_exemplos(self):
        self.tg._entra({"message": {"message_id": 1, "voice": {}, "from": {"id": CHAT}, "chat": {"id": CHAT, "type": "private"}}})
        self.passar()
        self.assertIn("Não entendi o pedido", self.texto)


class Confirmacao(ComHorarios):
    def setUp(self):
        super().setUp()
        self.subir()

    def test_so_obedece_a_roberto(self):
        self.dizer("fechar 02/02")
        numero, enviadas = self.numero, len(self.enviadas())
        self.tg.tocar(numero, OS_DOIS, de=999)
        self.tg.escrever("fechar 03/02", de=999)
        self.tg._entra({"message": {"message_id": 1, "text": "fechar 03/02", "from": {"id": CHAT}, "chat": {"id": -5, "type": "group"}}})
        self.passar()
        self.assertEqual((len(self.enviadas()), self.gravacoes()), (enviadas, []))
        self.assertEqual(self.log.getvalue().count("Contato de outra pessoa ignorado"), 3)

    def test_quem_muda_horario_nao_ganha_a_aprovacao_das_avaliacoes(self):
        """As duas conferências são separadas: abrir uma não abre a outra."""
        self.servico.agenda.pode_mudar_horario = lambda de_quem, onde: True
        self.tg.escrever("datas", de=999)
        self.tg.tocar(self.linha(1).mensagens[-1], "Publicar", de=999)
        self.passar()
        self.assertIn("Datas marcadas no Google", self.texto)
        self.assertEqual(self.linha(1).decisao, "pendente")

    def test_botoes_um_por_linha(self):
        self.dizer("fechar 02/02")
        teclado = [d for acao, d in self.tg.pedidos if acao == "sendMessage"][-1]["reply_markup"]["inline_keyboard"]
        self.assertEqual([[b["text"] for b in linha] for linha in teclado], [[r] for r in OS_QUATRO])
        self.assertTrue(all(len(b["callback_data"].encode()) <= 64 for linha in teclado for b in linha))
        # Os das avaliações continuam lado a lado.
        avaliacao = next(d for acao, d in self.tg.pedidos if acao == "sendMessage" and "Avaliação" in d["text"])
        self.assertEqual([len(linha) for linha in avaliacao["reply_markup"]["inline_keyboard"]], [2])

    def test_perfil_em_que_nada_muda_nao_ganha_botao(self):
        self.marcar(ROBERTO, marcada(2, 2, 2027))
        self.assertEqual(self.dizer("fechar 02/02"),
                         "Fechar terça-feira, 02/02/2027?\nHoje no Google:\nDr. Roberto: já está fechado nesse dia\nClínica: 8h às 18h")
        self.assertEqual(self.botoes, [SO_CLINICA, "Cancelar"])
        self.marcar(CLINICA, marcada(2, 2, 2027))
        self.assertEqual(self.dizer("fechar 02/02"), "Nada a mudar: terça-feira, 02/02/2027.\n"
                                                     "Dr. Roberto: já está fechado nesse dia\nClínica: já está fechado nesse dia")
        self.assertEqual(self.botoes, [])

    def test_cancelar(self):
        self.dizer("fechar 02/02")
        self.assertEqual(self.apertar("Cancelar"), "Cancelado: fechar terça-feira, 02/02/2027. Nada mudou no Google.")
        self.assertEqual((self.botoes, self.gravacoes(), self.tg.avisos[-1]), ([], [], "Cancelado."))

    def test_vence_em_24_horas(self):
        self.dizer("fechar 02/02")
        inicio, dado = self.relogio.agora(), dict(self.tg.mensagens[self.numero]["botoes"])[OS_DOIS]
        numero = self.numero
        self.ir_para(inicio + timedelta(hours=23, minutes=55))
        self.assertIn("Fechar terça-feira, 02/02/2027?", self.tg.mensagens[numero]["texto"])
        self.ir_para(inicio + timedelta(hours=24))
        self.assertEqual(self.tg.mensagens[numero]["texto"], "Fechar terça-feira, 02/02/2027.\nEste pedido venceu. Escreva de novo.")
        self.assertEqual(self.tg.mensagens[numero]["botoes"], [])
        self.tg.tocar_dado(numero, dado)
        self.passar()
        self.assertEqual(self.gravacoes(), [])

    def test_toque_que_chega_depois_de_vencer(self):
        self.dizer("fechar 02/02")
        numero = self.numero
        self.relogio.dormir(25 * 3600)
        self.tg.tocar(numero, OS_DOIS)
        with mock.patch.object(self.servico.agenda, "_vencer_prazos"):  # o toque chega antes da volta que vence os prazos
            self.passar()
        self.assertIn("Este pedido venceu", self.tg.mensagens[numero]["texto"])
        self.assertEqual((self.gravacoes(), self.tg.avisos[-1]), ([], "Este pedido venceu."))

    def test_botao_de_mensagem_que_nao_e_a_do_pedido(self):
        self.dizer("fechar 02/02")
        dado = dict(self.tg.mensagens[self.numero]["botoes"])[OS_DOIS]
        self.dizer("ajuda")
        self.tg.tocar_dado(self.numero, dado)
        self.passar()
        self.assertEqual((self.texto, self.gravacoes()), ("Esta mensagem não vale mais.", []))

    def test_dois_toques_seguidos_valem_por_um(self):
        self.dizer("fechar 02/02")
        self.tg.tocar(self.numero, SO_ROBERTO)
        self.tg.tocar(self.numero, OS_DOIS)
        self.passar()
        self.assertEqual(len(self.gravacoes()), 1)
        self.assertIn("fechado no perfil do Dr. Roberto.", self.texto)
        self.assertEqual(self.datas(CLINICA), {})

    def test_mensagem_cabe_no_telegram(self):
        """O maior pedido, com cada data marcada de um jeito, nos dois perfis."""
        dias = [D(2027, 2, 1) + timedelta(days=2 * n) for n in range(60)]
        for perfil in (ROBERTO, CLINICA):
            self.marcar(perfil, *(marcada(d.day, d.month, d.year, "08:15-12:45") for d in dias))
        for texto in ("fechar " + ", ".join(f"{d:%d/%m}" for d in dias), "fechar 01/02 a 01/04", "datas"):
            with self.subTest(texto=texto[:20]):
                self.assertLessEqual(tamanho(self.dizer(texto)), 4096)
        self.dizer("fechar 01/02 a 01/04")
        self.assertEqual(self.botoes, OS_QUATRO)
        self.assertIn("(60 dias), fechado nos dois perfis", self.apertar(OS_DOIS))


class Gravacao(ComHorarios):
    def setUp(self):
        super().setUp()
        self.marcar(ROBERTO, *ONZE)
        self.subir()

    def test_onze_datas_voltam_iguais_mais_a_nova(self):
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)
        self.assertEqual(self.no_google(ROBERTO), ONZE + [marcada(2, 2, 2027)])
        self.assertEqual(self.no_google(CLINICA), [marcada(2, 2, 2027)])

    def test_so_as_datas_do_pedido_sao_trocadas(self):
        self.dizer("fechar 05/03 a 08/03")
        self.apertar(SO_ROBERTO)
        novas = [marcada(d, 3, 2027) for d in (5, 6, 7)]
        self.assertEqual(self.no_google(ROBERTO), [e for e in ONZE if e["startDate"] != novas[0]["startDate"]] + novas)

    def test_so_o_campo_special_hours(self):
        """Item 4: o endereço, a máscara e o corpo de cada PATCH."""
        original, corpos = self.google.pedir, []

        def espia(metodo, url, corpo=None, cabecalhos=None, espera=30):
            if metodo == "PATCH":
                corpos.append((dict(parse_qsl(urlsplit(url).query)), json.loads(corpo)))
            self.assertIn(metodo, ("GET", "PATCH") if "/token" not in url else ("POST",))
            return original(metodo, url, corpo, cabecalhos, espera)

        self.servico.google._pedir = espia
        semana = json.dumps(self.google.horarios[ROBERTO]["regularHours"])
        for pedido in ("fechar 02/02", "03/02 das 8h às 12h", "fechar 04/02 a 10/02 às 12h", "abrir 02/02"):
            self.dizer(pedido)
            self.apertar(OS_DOIS)
        self.apertar("Desfazer")
        self.assertEqual(len(corpos), 5 * 2 * 2)
        for filtros, corpo in corpos:
            self.assertEqual({n: v for n, v in filtros.items() if n != "validateOnly"}, {"updateMask": "specialHours"})
            self.assertEqual((list(corpo), list(corpo["specialHours"])), (["specialHours"], ["specialHourPeriods"]))
        self.assertEqual([f.get("validateOnly") for f, _ in corpos], ["true", None] * 10)  # o ensaio vem sempre antes
        self.assertTrue(all(corpos[n][1] == corpos[n + 1][1] for n in range(0, len(corpos), 2)))
        self.assertEqual(json.dumps(self.google.horarios[ROBERTO]["regularHours"]), semana)

    def test_no_codigo_updateMask_so_leva_specialHours(self):
        mascaras = [linha.strip() for a in PACOTE.glob("*.py") for linha in a.read_text(encoding="utf-8").splitlines()
                    if re.search("update_?mask", linha, re.IGNORECASE)]
        self.assertEqual(mascaras, ['filtros = {"updateMask": "specialHours"} | ({"validateOnly": "true"} if ensaio else {})'])
        metodos = {(a.name, m) for a in PACOTE.glob("*.py") for m in re.findall(r'"(PATCH|PUT|DELETE|POST)"', a.read_text(encoding="utf-8"))}
        self.assertEqual(metodos, {("google.py", "PATCH"), ("google.py", "POST"), ("telegram.py", "POST")})
        self.assertEqual((PACOTE / "google.py").read_text(encoding="utf-8").count('"PATCH"'), 1)

    def test_leitura_pede_os_campos_certos(self):
        leituras = [urlsplit(url) for metodo, url in self.google.pedidos if metodo == "GET" and "readMask=name%2CregularHours" in url]
        self.assertEqual({p.path for p in leituras}, {"/v1/locations/800000000000000003", "/v1/locations/800000000000000004"})
        self.assertEqual({dict(parse_qsl(p.query))["readMask"] for p in leituras}, {"name,regularHours,specialHours,openInfo,metadata"})

    def test_recusa_no_ensaio_nao_grava_nada(self):
        self.google.horarios[CLINICA].pop("regularHours")
        self.dizer("fechar 02/02")
        texto = self.apertar(SO_CLINICA)
        self.assertEqual(texto, "Fechar terça-feira, 02/02/2027: não deu certo.\n"
                                "Não deu certo no perfil da clínica: o Google recusou a mudança do horário: o perfil não tem horário da semana.")
        self.assertEqual((self.botoes, self.gravacoes(), len(self.gravacoes(ensaio=True))), (["Tentar de novo"], [], 1))

    def test_atraso_do_google_ate_tres_leituras(self):
        for atraso, conferido in ((1, True), (2, True), (3, False)):
            with self.subTest(atraso=atraso):
                self.google.atraso = atraso
                self.dizer(f"fechar {atraso + 1}/02")
                inicio = self.relogio.agora()
                texto = self.apertar(SO_CLINICA)
                self.assertEqual(texto.startswith("Feito e conferido"), conferido)
                self.assertGreaterEqual((self.relogio.agora() - inicio).total_seconds(), 5 * min(atraso, 2))
        self.assertEqual(texto, "Quinta-feira, 04/02/2027, fechado no perfil da clínica: o Google aceitou, mas ainda não mostra a mudança. "
                                "Escreva /datas daqui a alguns minutos.")
        self.assertIn(D(2027, 2, 4), self.datas(CLINICA))

    def test_mudanca_que_ainda_nao_aparece_nao_se_perde_no_pedido_seguinte(self):
        """O Google aceitou 02/02 e mostra a lista velha: gravar outra data em cima dela apagaria a primeira."""
        self.google.atraso = 5
        self.dizer("fechar 02/02")
        self.assertIn("ainda não mostra", self.apertar(SO_CLINICA))  # três leituras
        self.dizer("fechar 03/02")  # a quarta
        self.assertIn("o Google ainda não mostra a mudança anterior", self.apertar(SO_CLINICA))  # a quinta
        self.assertEqual(self.datas(CLINICA), {NAVEGANTES: "fechado"})
        self.google.atraso = 0
        self.assertIn("Feito e conferido", self.apertar("Tentar de novo"))
        self.assertEqual(self.datas(CLINICA), {NAVEGANTES: "fechado", D(2027, 2, 3): "fechado"})

    def test_mudanca_em_analise(self):
        self.google.em_analise = True
        self.dizer("fechar 02/02")
        self.assertEqual(self.apertar(OS_DOIS), "Feito e conferido no Google: terça-feira, 02/02/2027, fechado nos dois perfis.\n"
                                                "O Google ainda está analisando a mudança.")

    def test_avisa_se_outra_data_sumir_junto(self):
        self.google.ao_gravar = lambda place_id: self.marcar(place_id, marcada(2, 2, 2027))
        self.dizer("fechar 02/02")
        self.assertIn("Atenção: outra data marcada também mudou no Google.", self.apertar(SO_ROBERTO))
        # Só a data que já passou pode sair sem alarme.
        self.marcar(CLINICA, marcada(20, 12, 2026))
        self.dizer("fechar 02/02")
        self.assertNotIn("Atenção", self.apertar(SO_CLINICA))

    def test_marcada_a_mao_entre_a_pergunta_e_o_toque(self):
        self.dizer("fechar 02/02")
        self.marcar(CLINICA, marcada(10, 2, 2027, "08:00-12:00"), marcada(2, 2, 2027))
        self.assertIn("Feito e conferido", self.apertar(OS_DOIS))
        self.assertEqual(self.no_google(CLINICA), [marcada(10, 2, 2027, "08:00-12:00"), marcada(2, 2, 2027)])


class Desfazer(ComHorarios):
    def setUp(self):
        super().setUp()
        self.subir()

    def test_volta_so_as_datas_do_pedido_exatamente_como_eram(self):
        self.marcar(ROBERTO, *ONZE)
        self.dizer("fechar 02/03 a 05/03")
        self.apertar(OS_DOIS)
        numero = self.numero
        self.google.horarios[ROBERTO]["specialHours"]["specialHourPeriods"].append(marcada(20, 3, 2027))  # à mão, depois
        self.assertEqual(self.apertar("Desfazer", numero), "Desfeito e conferido no Google: de terça-feira, 02/03/2027, a sexta-feira, "
                                                           "05/03/2027 (4 dias), como estava antes nos dois perfis.")
        ordem = lambda e: json.dumps(e, sort_keys=True)
        self.assertEqual(sorted(self.no_google(ROBERTO), key=ordem), sorted(ONZE + [marcada(20, 3, 2027)], key=ordem))
        self.assertEqual((self.no_google(CLINICA), self.botoes), ([], []))

    def test_fechar_desfazer_e_fechar_de_novo(self):
        for _ in range(2):
            self.dizer("fechar 02/02")
            self.assertIn("Feito e conferido", self.apertar(OS_DOIS))
            self.assertIn("Desfeito e conferido", self.apertar("Desfazer"))
            self.assertEqual((self.no_google(ROBERTO), self.no_google(CLINICA)), ([], []))

    def test_data_que_mudou_depois_nao_e_tocada(self):
        for como in ("à mão", "por outro pedido"):
            with self.subTest(como=como):
                self.marcar(ROBERTO)
                self.marcar(CLINICA)
                self.dizer("fechar 08/02 e 09/02")
                self.apertar(OS_DOIS)
                numero = self.numero
                if como == "à mão":
                    self.marcar(CLINICA, marcada(8, 2, 2027), marcada(9, 2, 2027, "08:00-12:00"))
                else:
                    self.dizer("09/02 das 8h às 12h")
                    self.apertar(SO_CLINICA)
                antes, gravacoes = (self.no_google(ROBERTO), self.no_google(CLINICA)), len(self.gravacoes())
                self.assertTrue(self.apertar("Desfazer", numero).endswith("\nEssa data mudou depois. Escreva /datas para ver como está."))
                self.assertEqual((self.no_google(ROBERTO), self.no_google(CLINICA)), antes)
                self.assertEqual((len(self.gravacoes()), self.tg.mensagens[numero]["botoes"]), (gravacoes, []))

    def test_vale_por_7_dias(self):
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)
        numero, feito = self.numero, self.relogio.agora()
        self.ir_para(feito + timedelta(days=7) - timedelta(minutes=5))
        self.assertEqual([r for r, _ in self.tg.mensagens[numero]["botoes"]], ["Desfazer"])
        dado = self.tg.mensagens[numero]["botoes"][0][1]
        self.assertTrue(self.guardado())
        self.ir_para(feito + timedelta(days=7))
        self.assertEqual(self.tg.mensagens[numero]["botoes"], [])
        self.assertIn("Feito e conferido", self.tg.mensagens[numero]["texto"])
        self.assertEqual(self.guardado(), [])
        self.tg.tocar_dado(numero, dado)
        self.passar()
        self.assertIn(NAVEGANTES, self.datas(ROBERTO))

    def guardado(self) -> list:
        return self.banco.conexao.execute("SELECT 1 FROM mudancas_de_horario WHERE antes IS NOT NULL OR depois IS NOT NULL").fetchall()

    def test_falha_ao_desfazer(self):
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)
        for falha in ((CLINICA, "GET"), (CLINICA, "ENSAIO"), (CLINICA, "PATCH")):
            self.google.falha_dos_horarios = {falha: ERRO_500}
            texto = self.apertar("Desfazer" if falha[1] == "GET" else "Tentar de novo")
            self.assertIn("Desfeito e conferido no Google: terça-feira, 02/02/2027, como estava antes no perfil do Dr. Roberto.", texto)
            self.assertIn("Não consegui desfazer no perfil da clínica: o Google recusou", texto)
            self.assertEqual((self.botoes, self.datas(CLINICA), self.datas(ROBERTO)), (["Tentar de novo"], {NAVEGANTES: "fechado"}, {}))
        self.google.falha_dos_horarios = {}
        self.assertEqual(self.apertar("Tentar de novo"),
                         "Desfeito e conferido no Google: terça-feira, 02/02/2027, como estava antes nos dois perfis.")

    def test_desfazer_o_que_o_google_ainda_nao_mostra(self):
        self.google.atraso = 4
        self.dizer("fechar 02/02")
        self.assertIn("ainda não mostra a mudança", self.apertar(SO_CLINICA))
        self.assertIn("Não consegui desfazer no perfil da clínica: o Google ainda não mostra a mudança.", self.apertar("Desfazer"))
        self.google.atraso = 0
        self.assertIn("Desfeito e conferido", self.apertar("Tentar de novo"))
        self.assertEqual(self.datas(CLINICA), {})


class QuedaNoMeio(ComHorarios):
    """Item 8: o serviço morre em cada ponto, sobe de novo, e o Telegram repete o toque."""

    def setUp(self):
        super().setUp()
        self.marcar(CLINICA, *ONZE, marcada(2, 2, 2027, "09:00-11:00"))
        self.subir()

    def cair(self) -> None:
        with self.assertRaises(Queda):
            self.passar()
        self.subir()

    def confere_resultado(self) -> None:
        self.assertEqual(self.texto, "Feito e conferido no Google: terça-feira, 02/02/2027, fechado nos dois perfis.")
        self.assertEqual(self.botoes, ["Desfazer"])
        self.assertEqual(self.no_google(CLINICA), ONZE + [marcada(2, 2, 2027)])
        self.assertIn("Desfeito e conferido", self.apertar("Desfazer"))
        self.assertEqual(self.no_google(CLINICA), ONZE + [marcada(2, 2, 2027, "09:00-11:00")])
        self.assertEqual(self.no_google(ROBERTO), [])

    def test_entre_o_patch_e_a_resposta(self):
        for perfil in (ROBERTO, CLINICA):
            with self.subTest(perfil=perfil):
                self.dizer("fechar 02/02")

                def cai(place_id):
                    if place_id == perfil:
                        self.google.ao_gravar = lambda _: None
                        raise Queda

                self.google.ao_gravar = cai
                self.tg.tocar(self.numero, OS_DOIS)
                self.cair()
                self.confere_resultado()

    def test_em_cada_ponto_do_toque(self):
        """Cai na enésima conversa com o Google ou com o Telegram, uma a uma, até o toque terminar inteiro."""
        quedas = 0
        while True:
            self.dizer("fechar 02/02")
            faltam = quedas

            def contar(original):
                def pedir(metodo, url, *resto, **outros):
                    nonlocal faltam
                    if "getUpdates" not in url:
                        faltam -= 1
                        if faltam == -1:
                            original(metodo, url, *resto, **outros)  # chegou lá, e a resposta não voltou
                            raise Queda
                    return original(metodo, url, *resto, **outros)
                return pedir

            self.servico.google._pedir = contar(self.servico.google._pedir)
            self.servico.telegram._pedir = contar(self.servico.telegram._pedir)
            self.tg.tocar(self.numero, OS_DOIS)
            try:
                self.passar()
            except Queda:
                quedas += 1
                self.subir()
                self.confere_resultado()
                continue
            break
        self.assertGreaterEqual(quedas, 16)  # 2 perfis x (chave e pedido) x (ler, ensaiar, gravar, ler), mais o Telegram

    def test_no_desfazer(self):
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)

        def cai(_):
            self.google.ao_gravar = lambda _: None
            raise Queda

        self.google.ao_gravar = cai
        self.tg.tocar(self.numero, "Desfazer")
        self.cair()
        self.assertEqual(self.texto, "Desfeito e conferido no Google: terça-feira, 02/02/2027, como estava antes nos dois perfis.")
        self.assertEqual((self.no_google(ROBERTO), self.no_google(CLINICA)), ([], ONZE + [marcada(2, 2, 2027, "09:00-11:00")]))

    def test_telegram_cai_depois_da_gravacao(self):
        self.dizer("fechar 02/02")
        self.tg.tocar(self.numero, OS_DOIS)
        original = self.tg._editMessageText
        self.tg._editMessageText = lambda dados: (_ for _ in ()).throw(OSError("fora do ar"))
        self.passar(2)
        self.tg._editMessageText = original
        self.passar()
        self.assertEqual(len(self.gravacoes()), 2)
        self.confere_resultado()


class FalhaDoGoogle(ComHorarios):
    """Item 9: a falha vira mensagem, o toque é confirmado, e as avaliações seguem."""

    def setUp(self):
        super().setUp()
        self.subir()

    def test_um_perfil_falha_e_o_outro_nao(self):
        for ponto in ("GET", "ENSAIO", "PATCH"):
            for quem, outro, certo, errado in ((CLINICA, ROBERTO, "no perfil do Dr. Roberto", "no perfil da clínica"), (ROBERTO, CLINICA, "no perfil da clínica", "no perfil do Dr. Roberto")):
                with self.subTest(ponto=ponto, falha=errado):
                    self.marcar(ROBERTO)
                    self.marcar(CLINICA)
                    self.dizer("fechar 02/02")
                    self.google.falha_dos_horarios = {(quem, ponto): (403, {"error": {"status": "PERMISSION_DENIED"}})}
                    texto = self.apertar(OS_DOIS)
                    self.assertTrue(texto.startswith(f"Feito e conferido no Google: terça-feira, 02/02/2027, fechado {certo}.\nNão deu certo {errado}: "))
                    self.assertIn("(código 403, PERMISSION_DENIED)", texto)
                    self.assertEqual((self.botoes, self.datas(quem), self.datas(outro)), (["Tentar de novo", "Desfazer"], {}, {NAVEGANTES: "fechado"}))
                    gravacoes = len(self.gravacoes())
                    self.google.falha_dos_horarios = {}
                    self.assertEqual(self.apertar("Tentar de novo"), "Feito e conferido no Google: terça-feira, 02/02/2027, fechado nos dois perfis.")
                    self.assertEqual((self.botoes, len(self.gravacoes()) - gravacoes), (["Desfazer"], 1))  # só para o que falhou
                    self.apertar("Desfazer")
                    self.assertEqual((self.datas(ROBERTO), self.datas(CLINICA)), ({}, {}))

    def test_google_fora_do_ar_no_toque_nao_trava_as_avaliacoes(self):
        self.dizer("fechar 02/02")
        horario = self.numero
        self.google.erro = FORA_DO_AR
        self.tg.tocar(horario, OS_DOIS)
        self.tg.tocar(self.linha(1).mensagens[-1], "Publicar")
        self.passar(2)
        self.assertEqual(self.tg.mensagens[horario]["texto"], "Fechar terça-feira, 02/02/2027: não deu certo.\nNão deu certo no perfil do Dr. Roberto: "
                                                              "o Google não respondeu.\nNão deu certo no perfil da clínica: o Google não respondeu.")
        self.assertEqual([r for r, _ in self.tg.mensagens[horario]["botoes"]], ["Tentar de novo"])
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.assertEqual(self.tg.fila, [])  # os dois toques foram confirmados
        self.google.erro = None
        self.assertIn("fechado nos dois perfis", self.apertar("Tentar de novo", horario))

    def test_gravou_e_a_resposta_nao_chegou(self):
        """A leitura mostra que entrou: é Feito, e não falha."""
        def cai(_):
            raise OSError("a resposta se perdeu")

        self.google.ao_gravar = cai
        self.dizer("fechar 02/02")
        self.assertIn("Feito e conferido no Google", self.apertar(OS_DOIS))
        self.assertEqual(len(self.gravacoes()), 2)

    def test_falha_ao_ler_antes_da_pergunta(self):
        self.google.erro = FORA_DO_AR
        self.assertEqual(self.dizer("fechar 02/02"), "Fechar terça-feira, 02/02/2027\nNão consegui ler os horários no Google.\n"
                                                     "Motivo: o Google não respondeu.\nNada mudou.")
        self.assertEqual(self.botoes, ["Tentar de novo", "Cancelar"])
        self.google.erro = None
        self.google.falha_dos_horarios = {(CLINICA, "GET"): FORA_DO_AR}
        self.assertEqual(self.apertar("Tentar de novo"), "Fechar terça-feira, 02/02/2027?\nHoje no Google:\nDr. Roberto: 8h45 às 18h\n"
                                                         "Clínica: não consegui ler (o Google não respondeu)")
        self.assertEqual(self.botoes, ["Tentar de novo", SO_ROBERTO, "Cancelar"])
        self.google.falha_dos_horarios = {}
        self.assertIn("Clínica: 8h às 18h", self.apertar("Tentar de novo"))
        self.assertEqual(self.botoes, OS_QUATRO)

    def test_datas_sem_o_google(self):
        self.google.erro = FORA_DO_AR
        self.assertEqual(self.dizer("datas"), "Não consegui ler os horários no Google.\nMotivo: o Google não respondeu.\n"
                                              "Escreva /datas de novo daqui a alguns minutos.")
        self.google.erro = None
        self.google.falha_dos_horarios = {(CLINICA, "GET"): ERRO_500}
        self.assertIn("Clínica:\nnão consegui ler (o Google recusou a leitura dos horários (código 500, INTERNAL))", self.dizer("datas"))

    def test_tentar_de_novo_vence_em_24_horas(self):
        self.google.falha_dos_horarios = {(CLINICA, "PATCH"): ERRO_500}
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)
        numero = self.numero
        self.ir_para(self.relogio.agora() + timedelta(hours=24))
        self.assertEqual([r for r, _ in self.tg.mensagens[numero]["botoes"]], ["Desfazer"])
        self.assertTrue(self.tg.mensagens[numero]["texto"].endswith("(código 500, INTERNAL).\nEste pedido venceu. Escreva de novo."))

    def test_403_e_404_fazem_procurar_o_perfil_de_novo(self):
        for codigo in (403, 404):
            self.google.falha_dos_horarios = {(CLINICA, "GET"): (codigo, {"error": {"status": "X"}})}
            self.dizer("datas")
            self.google.falha_dos_horarios = {}
            self.google.pedidos.clear()
            self.assertNotIn("não consegui", self.dizer("datas"))
            self.assertTrue([url for _, url in self.google.pedidos if "/v1/accounts?" in url])

    def test_formato_desconhecido_vira_falha(self):
        for estrago in ({"specialHours": {"specialHourPeriods": [{"closed": True}]}}, {"regularHours": {"periods": [{"openDay": "LUNDI"}]}},
                        {"specialHours": {"specialHourPeriods": [marcada(31, 2, 2027)]}}):
            with self.subTest(estrago=estrago), mock.patch.dict(self.google.horarios[CLINICA], estrago):
                self.assertIn("o Google mandou os horários em formato desconhecido", self.dizer("datas"))

    def test_defeito_no_programa_avisa_e_nao_trava(self):
        with mock.patch.object(horarios, "agrupar", side_effect=KeyError("segredo")), \
                mock.patch("avaliacoes.mensagens_horarios.agrupar", side_effect=KeyError("segredo")):
            self.marcar(ROBERTO, *ONZE)
            texto = self.dizer("datas")
        self.assertRegex(texto, r"^Deu erro no programa dos horários: erro interno do programa \(KeyError em \w+\.py:\d+\)\.")
        self.assertNotIn("segredo", texto + self.log.getvalue())
        self.assertEqual(self.tg.fila[:-1], [])
        self.tocar(1, "Publicar")
        self.assertEqual(self.no_site(), ["Exemplo 1"])

    def test_disco_do_site_cheio_nao_trava_o_pedido(self):
        self.dizer("fechar 02/02")
        with mock.patch.object(arquivos.os, "replace", side_effect=OSError("cheio")):
            self.assertIn("Feito e conferido", self.apertar(OS_DOIS))
        self.assertEqual(self.tg.fila[:-1], [])
        self.dizer("datas")
        self.assertEqual([a["de"] for a in self.do_site()], ["2027-02-02"])


class OQueSeGuarda(ComHorarios):
    def test_tabelas_proprias_e_nada_de_segredo(self):
        self.subir()
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)
        self.google.erro = OSError(self.google.pedidos[-1][1])
        self.dizer("datas")
        tabelas = [n for n, in self.banco.conexao.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        self.assertEqual(tabelas, ["avaliacoes", "pedidos_de_horario", "mudancas_de_horario", "lembretes_de_feriado"])
        self.banco.fechar()
        lugares = {a.name: a.read_bytes() for a in self.dados.iterdir()} | {
            "log": self.log.getvalue().encode(), "telegram": json.dumps(self.tg.pedidos).encode(), "site": (self.saida / "avaliacoes.json").read_bytes()}
        proibidos = ("80000000", "90000000", "accounts/", "locations/", TOKEN, SEGREDO, RENOVACAO, "ACESSO-DE-TESTE")
        self.assertEqual([(onde, p) for onde, cru in lugares.items() for p in proibidos if p.encode() in cru], [])

    def test_banco_de_antes_ganha_as_tabelas_sem_perder_nada(self):
        """O banco da VPS foi feito pela versão anterior."""
        with sqlite3.connect(self.dados / "decisoes.sqlite") as velho:
            from avaliacoes.banco import TABELA
            velho.execute(TABELA)
            velho.execute("INSERT INTO avaliacoes (perfil, id_google, decisao, editada_em, mensagens) VALUES ('roberto', 'id-1', 'publicada',"
                          " '2026-12-31T11:00:00Z', '7')")
        velho.close()
        self.subir()
        self.assertEqual((self.no_site(), self.linha(1).mensagens), (["Exemplo 1"], (7,)))
        self.dizer("fechar 02/02")
        self.assertIn("Feito", self.apertar(OS_DOIS))

    def test_pedido_do_simulado_nao_vale_no_real(self):
        self.simulado = True
        self.subir()
        self.assertTrue(self.dizer("fechar 02/02").startswith("SIMULADO\nFechar terça-feira"))
        numero = self.numero
        self.simulado = False
        self.subir()
        self.assertEqual(self.apertar(OS_DOIS, numero), "Esta mensagem não vale mais.")
        self.assertEqual(self.gravacoes(), [])

    def test_perfis_json(self):
        self.assertEqual([(p.chave, p.nome, p.place_id, p.arquivo) for p in PERFIS], [
            ("roberto", "Dr. Roberto", "ChIJc_K1E6kjGZURsByBGtpQWkg", "avaliacoes.json"), ("clinica", "Clínica", "ChIJC76XIPN4GZURbMKC5c_Zp8M", None)])
        self.assertEqual(config.PERFIS.name, "perfis.json")

    def test_perfil_sem_arquivo_fica_fora_das_avaliacoes(self):
        self.subir()
        self.assertEqual({m.split("/v4/")[1].split("/reviews")[0] for _, m in self.google.pedidos if "/reviews" in m},
                         {"accounts/900000000000000002/locations/800000000000000003"})
        self.assertEqual([a.name for a in self.saida.iterdir()], ["avaliacoes.json"])
        self.assertEqual(list(self.servico.perfis), ["roberto"])
        self.google.erro = FORA_DO_AR
        self.ir_para(self.relogio.agora() + timedelta(days=31))
        self.assertNotIn("clinica", self.servico.coletas)

    def test_saida_para_a_internet_e_a_mesma_das_avaliacoes(self):
        self.assertIs(type(self.ligar(PERFIS).google).__init__.__defaults__[-1], rede.pedir)


if __name__ == "__main__":
    unittest.main()
