"""Seção 9A, itens 3 e 9 a 14: a rodada das 7h, os lembretes de feriado, o arquivo do site e o comando horarios."""

import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from avaliacoes import __main__ as comandos
from avaliacoes.servico import saudavel
from simulado.google_falso import GoogleFalso

from .apoio import RENOVACAO, SEGREDO, TOKEN, ComEnv
from .apoio_horarios import (CLINICA, ERRO_500, FORA_DO_AR, OS_DOIS, PERFIS, ROBERTO, SO_CLINICA, SO_ROBERTO, ComHorarios, em,
                             marcada)

VAMOS_ABRIR = "Vamos abrir"
NAO_LI = "Não consegui ler os horários no Google.\nMotivo: o Google não respondeu.\nTento de novo a cada hora."


class Lembretes(ComHorarios):
    """Item 10. O relógio pula de rodada em rodada."""

    def dias(self, de: date, ate: date) -> dict[str, list[str]]:
        """Passa pela rodada das 7h de cada dia e devolve os lembretes de cada um."""
        saiu = {}
        while de <= ate:
            antes = len(self.lembretes())
            self.ir_para(em(de.day, de.month, de.year, 7))
            self.passar()
            if novos := self.lembretes()[antes:]:
                saiu[f"{de:%d/%m}"] = novos
            de += timedelta(days=1)
        return saiu

    def test_navegantes_de_2027(self):
        self.subir()
        saiu = self.dias(date(2027, 1, 5), date(2027, 1, 28))
        self.assertEqual(saiu, {"23/01": ["Terça-feira, 02/02/2027, é Navegantes. O Google mostra aberto:\nDr. Roberto: 8h45 às 18h\n"
                                          "Clínica: 8h às 18h\nPara encurtar o horário, escreva: /horario 02/02 das 8h às 12h"]})
        self.assertEqual(self.botoes, [OS_DOIS, SO_ROBERTO, SO_CLINICA, VAMOS_ABRIR])
        primeiro = self.numero
        # Sem resposta, repete uma vez, a 2 dias, e o primeiro perde os botões. Os de Carnaval vêm no meio.
        saiu = {dia: [t.split(".")[0] for t in textos] for dia, textos in self.dias(date(2027, 1, 29), date(2027, 2, 2)).items()}
        self.assertEqual(saiu, {"29/01": ["Segunda-feira, 08/02/2027, é Carnaval"], "30/01": ["Terça-feira, 09/02/2027, é Carnaval"],
                                "31/01": ["Terça-feira, 02/02/2027, é Navegantes"]})
        self.assertEqual(self.tg.mensagens[primeiro], self.tg.mensagens[primeiro] | {
            "texto": "Esta mensagem não vale mais. O lembrete está em outra, mais abaixo.", "botoes": []})

    def test_carnaval_de_2027(self):
        self.marcar(ROBERTO, marcada(2, 2, 2027))
        self.marcar(CLINICA, marcada(2, 2, 2027))
        self.subir()
        saiu = self.dias(date(2027, 1, 20), date(2027, 2, 9))
        self.assertEqual({dia: [t.split(".")[0] for t in textos] for dia, textos in saiu.items()}, {
            "29/01": ["Segunda-feira, 08/02/2027, é Carnaval"], "30/01": ["Terça-feira, 09/02/2027, é Carnaval"],
            "06/02": ["Segunda-feira, 08/02/2027, é Carnaval"], "07/02": ["Terça-feira, 09/02/2027, é Carnaval"]})

    def test_fechar_pelo_lembrete(self):
        self.subir()
        self.dias(date(2027, 1, 23), date(2027, 1, 23))
        numero = self.numero
        self.ir_para(em(27, 1, 2027))  # quatro dias depois, os botões ainda valem
        self.assertEqual(self.apertar(OS_DOIS, numero), "Feito e conferido no Google: terça-feira, 02/02/2027, fechado nos dois perfis.")
        self.assertEqual([r for r, _ in self.tg.mensagens[numero]["botoes"]], ["Desfazer"])
        self.assertIn("Desfeito", self.apertar("Desfazer", numero))
        self.assertNotIn("31/01", self.dias(date(2027, 1, 28), date(2027, 2, 2)))  # já teve resposta

    def test_vamos_abrir_encerra(self):
        self.subir()
        self.dias(date(2027, 1, 23), date(2027, 1, 23))
        self.assertEqual(self.apertar(VAMOS_ABRIR),
                         "Terça-feira, 02/02/2027, Navegantes: vamos abrir. Não lembro mais dessa data.")
        self.assertEqual((self.botoes, self.gravacoes()), ([], []))
        self.assertNotIn("31/01", self.dias(date(2027, 1, 24), date(2027, 2, 2)))

    def test_marcar_a_data_encerra(self):
        for como in ("à mão", "pelo bot"):
            with self.subTest(como=como):
                self.setUp()
                self.subir()
                self.dias(date(2027, 1, 23), date(2027, 1, 23))
                if como == "à mão":
                    self.marcar(ROBERTO, marcada(2, 2, 2027, "09:00-11:00"))
                    self.marcar(CLINICA, marcada(2, 2, 2027))
                else:
                    self.dizer("02/02 das 8h às 12h")
                    self.apertar(OS_DOIS)
                self.assertNotIn("31/01", self.dias(date(2027, 1, 24), date(2027, 2, 2)))

    def test_so_o_perfil_que_esta_aberto(self):
        self.marcar(ROBERTO, marcada(2, 2, 2027))
        self.subir()
        texto = self.dias(date(2027, 1, 23), date(2027, 1, 23))["23/01"][0]
        self.assertNotIn("Dr. Roberto", texto)
        self.assertEqual(self.botoes, [SO_CLINICA, VAMOS_ABRIR])

    def test_dia_da_semana_sem_atendimento(self):
        """Corpus Christi é quinta: só a clínica atende. 1º de maio é sábado: ninguém."""
        self.relogio.instante = em(10, 4, 2027)
        self.subir()
        saiu = self.dias(date(2027, 4, 22), date(2027, 5, 17))
        self.assertEqual(list(saiu), ["17/05"])
        self.assertEqual(saiu["17/05"][0].split("\n")[:2], ["Quinta-feira, 27/05/2027, é Corpus Christi. O Google mostra aberto:",
                                                             "Clínica: 8h às 18h"])

    def test_perfil_fechado_no_google_nao_lembra(self):
        self.google.horarios[ROBERTO]["openInfo"] = {"status": "CLOSED_TEMPORARILY"}
        self.subir()
        self.assertNotIn("Dr. Roberto", self.dias(date(2027, 1, 23), date(2027, 1, 23))["23/01"][0])

    def test_servico_parado_no_dia_certo_nao_perde(self):
        self.relogio.instante = em(28, 1, 2027, 15)
        self.subir()
        self.assertEqual(len(self.lembretes()), 1)
        self.subir()  # reiniciar não repete
        self.assertEqual(len(self.lembretes()), 1)
        self.assertEqual(list(self.dias(date(2027, 1, 29), date(2027, 2, 1))), ["29/01", "30/01", "31/01"])

    def test_sobe_na_vespera_e_nao_manda_dois_no_mesmo_dia(self):
        self.relogio.instante = em(1, 2, 2027, 10)
        self.subir()
        self.subir()
        self.assertEqual(sum("Navegantes" in t for t in self.lembretes()), 1)

    def test_de_madrugada_espera_as_7h(self):
        self.relogio.instante = em(23, 1, 2027, 3)
        self.subir()
        self.assertEqual(self.lembretes(), [])
        self.assertEqual(list(self.dias(date(2027, 1, 23), date(2027, 1, 23))), ["23/01"])

    def test_vence_quando_o_feriado_passa(self):
        self.subir()
        self.dias(date(2027, 1, 23), date(2027, 1, 31))
        numero = self.numero
        self.ir_para(em(2, 2, 2027, 23, 50))
        self.assertIn("é Navegantes", self.tg.mensagens[numero]["texto"])
        self.ir_para(em(3, 2, 2027, 0, 5))
        self.assertEqual((self.tg.mensagens[numero]["texto"], self.tg.mensagens[numero]["botoes"]),
                         ("Terça-feira, 02/02/2027, foi Navegantes. Este lembrete venceu.", []))


class LeituraDaRodada(ComHorarios):
    """Item 9: a falha ao ler os horários não derruba a coleta nem o sinal de vida."""

    def leituras(self) -> int:
        return sum(m == "GET" and "regularHours" in url for m, url in self.google.pedidos)

    def test_le_os_dois_ao_subir_na_rodada_e_a_cada_pedido(self):
        self.subir()
        self.assertEqual(self.leituras(), 2)
        self.passar(20)
        self.assertEqual(self.leituras(), 2)
        self.ir_para(em(5, 1, 2027, 7))
        self.assertEqual(self.leituras(), 4)
        self.dizer("fechar 02/02")
        self.assertEqual(self.leituras(), 6)

    def test_falha_avisa_uma_vez_por_dia_e_nao_para_o_resto(self):
        self.google.falha_dos_horarios = {(p, "GET"): FORA_DO_AR for p in (ROBERTO, CLINICA)}
        self.subir()
        self.assertEqual([t for t in self.enviadas() if "Avaliação" not in t], [NAO_LI])
        self.tocar(1, "Publicar")
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.assertTrue(saudavel(self.dados, self.relogio.agora()))
        for hora in range(13, 24):
            self.ir_para(em(4, 1, 2027, hora))
        self.subir()  # nem reiniciando avisa de novo
        self.assertEqual(self.enviadas().count(NAO_LI), 1)
        self.ir_para(em(5, 1, 2027, 7))
        self.assertEqual(self.enviadas().count(NAO_LI), 2)
        self.assertTrue(saudavel(self.dados, self.relogio.agora()))

    def test_tenta_de_novo_a_cada_hora_e_o_lembrete_sai_quando_volta(self):
        self.relogio.instante = em(23, 1, 2027, 7)
        self.google.falha_dos_horarios = {(CLINICA, "GET"): ERRO_500}
        self.subir()
        antes = self.leituras()
        self.ir_para(em(23, 1, 2027, 7, 50))
        self.assertEqual((self.leituras(), self.lembretes()), (antes, []))
        self.google.falha_dos_horarios = {}
        self.ir_para(em(23, 1, 2027, 8, 5))
        self.assertEqual((self.leituras(), len(self.lembretes())), (antes + 2, 1))


class NoSite(ComHorarios):
    """Item 12: a chave horarios no mesmo arquivo das avaliações."""

    def sem_avaliacoes(self) -> None:
        """O Google só falha na leitura das avaliações."""
        original = self.google.pedir

        def pedir(metodo, url, *resto, **outros):
            if "/reviews" in url:
                raise FORA_DO_AR
            return original(metodo, url, *resto, **outros)

        self.servico.google._pedir = pedir

    def test_formato(self):
        self.marcar(ROBERTO, *(marcada(d, 1, 2027) for d in (25, 26, 27, 29)), marcada(2, 2, 2027, "08:45-12:00"))
        self.marcar(CLINICA, marcada(20, 1, 2027))  # da clínica, nada
        self.subir()
        self.tocar(1, "Publicar")
        dados = self.site()
        self.assertEqual(list(dados), ["gerado_em", "media", "total", "avaliacoes", "horarios"])
        self.assertEqual(dados["horarios"], [{"de": "2027-01-25", "ate": "2027-01-29", "fechado": True},
                                             {"de": "2027-02-02", "ate": "2027-02-02", "abre": "08:45", "fecha": "12:00"}])
        self.assertEqual([a["autor"] for a in dados["avaliacoes"]], ["Exemplo 1"])

    def test_sem_nada_marcado_a_lista_vai_vazia(self):
        self.subir()
        self.assertEqual(self.do_site(), [])

    def test_marcada_a_mao_aparece_na_rodada_ou_no_datas(self):
        self.subir()
        self.marcar(ROBERTO, marcada(1, 2, 2027))
        self.assertEqual(self.do_site(), [])
        self.dizer("datas")
        self.assertEqual([a["de"] for a in self.do_site()], ["2027-02-01"])
        self.marcar(ROBERTO, marcada(5, 2, 2027))
        self.ir_para(em(5, 1, 2027, 7))
        self.assertEqual([a["de"] for a in self.do_site()], ["2027-02-05"])

    def test_pedido_pelo_bot_e_desfazer(self):
        self.subir()
        self.tocar(1, "Publicar")
        self.dizer("fechar 02/02")
        self.assertEqual(self.do_site(), [])  # sem toque, nada
        self.apertar(OS_DOIS)
        self.assertEqual([a["de"] for a in self.do_site()], ["2027-02-02"])
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.apertar("Desfazer")
        self.assertEqual((self.do_site(), self.no_site()), ([], ["Exemplo 1"]))

    def test_horarios_sem_leitura_ficam_como_estavam(self):
        self.marcar(ROBERTO, marcada(1, 2, 2027))
        self.subir()
        self.google.falha_dos_horarios = {(ROBERTO, "GET"): FORA_DO_AR}
        self.subir()
        self.tocar(1, "Publicar")
        self.assertEqual((self.no_site(), [a["de"] for a in self.do_site()]), (["Exemplo 1"], ["2027-02-01"]))

    def test_nunca_lidos_a_chave_nao_aparece(self):
        self.google.falha_dos_horarios = {(ROBERTO, "GET"): FORA_DO_AR}
        self.subir()
        self.assertNotIn("horarios", self.site())

    def test_reinicio_sem_as_avaliacoes_mantem_as_que_estao_no_site(self):
        self.subir()
        self.tocar(1, "Publicar")
        antes = self.site()
        self.marcar(ROBERTO, marcada(1, 2, 2027))
        self.ligar(PERFIS)
        self.sem_avaliacoes()
        self.passar()
        depois = self.site()
        self.assertEqual([a["de"] for a in depois.pop("horarios")], ["2027-02-01"])
        antes.pop("horarios")
        self.assertEqual(depois, antes)

    def test_prazo_de_30_dias_tira_as_avaliacoes_e_deixa_os_horarios(self):
        self.marcar(ROBERTO, marcada(26, 2, 2027))
        self.subir()
        self.tocar(1, "Publicar")
        self.sem_avaliacoes()
        self.ir_para(em(3, 2, 2027, 7))
        self.assertEqual(self.no_site(), ["Exemplo 1"])
        self.ir_para(em(4, 2, 2027, 7))
        self.assertEqual(self.site(), {"horarios": [{"de": "2027-02-26", "ate": "2027-02-26", "fechado": True}]})

    def test_o_aviso_que_passou_sai_na_rodada(self):
        self.marcar(ROBERTO, marcada(5, 1, 2027))
        self.subir()
        self.ir_para(em(5, 1, 2027, 7))
        self.assertEqual(len(self.do_site()), 1)
        self.ir_para(em(6, 1, 2027, 7))
        self.assertEqual(self.do_site(), [])


class Simulado(ComHorarios):
    simulado = True

    def test_toda_mensagem_diz_simulado(self):
        """Item 14, com o Google falso do comando rodar."""
        self.relogio.instante = em(24, 12, 2026)
        self.google = GoogleFalso.da_rodada(1).com_todos_os_perfis()
        self.subir()
        self.assertEqual(len(self.lembretes()), 4)
        self.dizer("fechar 02/02")
        self.apertar(OS_DOIS)
        self.assertIn("fechado", self.dizer("datas"))
        self.apertar("Desfazer", self.numero - 1)
        self.dizer("nada disso")
        self.google.erro = FORA_DO_AR
        self.dizer("datas")
        self.assertEqual([t for _, _, t, _ in self.tg.historico if not t.startswith("SIMULADO\n")], [])

    def test_o_google_falso_recusa_o_que_o_verdadeiro_recusa(self):
        self.subir()
        cabecalho, local = {"Authorization": "Bearer ACESSO-DE-TESTE"}, "https://mybusinessbusinessinformation.googleapis.com/v1/locations/"
        numero = next(u["name"].split("/")[1] for locais in self.google.contas.values() for u in locais
                      if u["metadata"].get("placeId") == CLINICA)

        def gravar(filtros, *datas):
            return self.google.pedir("PATCH", f"{local}{numero}{filtros}",
                                     json.dumps({"specialHours": {"specialHourPeriods": list(datas)}}).encode(), cabecalho)[0]

        certo = "?updateMask=specialHours"
        self.assertEqual(gravar(certo + "&validateOnly=true", marcada(2, 2, 2027)), 200)
        self.assertEqual(self.no_google(CLINICA), [])  # o ensaio não grava
        for filtros in ("", "?updateMask=regularHours", "?updateMask=specialHours,regularHours"):
            self.assertEqual(gravar(filtros, marcada(2, 2, 2027)), 400)
        self.assertEqual(gravar(certo, marcada(2, 2, 2027), marcada(2, 2, 2027)), 400)
        self.assertEqual(gravar(certo, marcada(2, 2, 2027, "08:00-12:00"), marcada(2, 2, 2027, "11:00-18:00")), 400)
        self.assertEqual(gravar(certo, marcada(2, 2, 2027, "08:00-12:00"), marcada(2, 2, 2027, "14:00-18:00")), 200)
        self.google.horarios[CLINICA].pop("regularHours")
        self.assertEqual(gravar(certo, marcada(2, 2, 2027)), 400)


class Comando(ComHorarios, ComEnv):
    """Item 13: o comando horarios lê, ensaia e nunca grava."""

    def setUp(self):
        super().setUp()
        self.chaves = self.env(GOOGLE_CLIENT_ID="ID-DE-TESTE", GOOGLE_CLIENT_SECRET=SEGREDO, GOOGLE_REFRESH_TOKEN=RENOVACAO,
                               TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID=4242, MODO="real")
        self.marcar(ROBERTO, marcada(1, 2, 2027), marcada(20, 12, 2026))

    def horarios(self, *outros) -> tuple[int, str]:
        antes = json.dumps(self.google.horarios), sorted(self.pasta.rglob("*")), self.chaves.read_bytes()
        codigo, tela = self.comando("horarios", "--env", self.chaves, *outros)
        # Em todo teste: nada muda no Google, nem no disco, nem no Telegram.
        self.assertEqual((json.dumps(self.google.horarios), sorted(self.pasta.rglob("*")), self.chaves.read_bytes()), antes)
        self.assertEqual((self.gravacoes(), self.tg.pedidos), ([], []))
        for segredo in (SEGREDO, RENOVACAO, TOKEN, "locations/", "accounts/"):
            self.assertNotIn(segredo, tela)
        return codigo, tela

    def test_mostra_a_semana_e_as_datas(self):
        codigo, tela = self.horarios()
        self.assertEqual(codigo, 0)
        self.assertEqual(tela.split("Clínica:")[0], "\n".join([
            "Dr. Roberto: lendo os horários no Google...", "  Horário da semana:", "    segunda: 8h45 às 18h",
            "    terça: 8h45 às 18h", "    quarta: 8h45 às 13h", "    quinta: sem atendimento",
            "    sexta: 11h às 18h", "    sábado: sem atendimento", "    domingo: sem atendimento",
            "  Datas marcadas, de hoje em diante:", "    segunda-feira, 01/02/2027: fechado", "  Datas marcadas que já passaram: 1", ""]))
        self.assertIn("  Datas marcadas, de hoje em diante:\n    nenhuma", tela)
        self.assertEqual(self.gravacoes(ensaio=True), [])

    def test_ensaio(self):
        codigo, tela = self.horarios("--ensaio", "fechar 02/02")
        self.assertEqual(codigo, 0)
        self.assertTrue(tela.endswith("\n".join([
            "Mensagem que o bot mandaria:", "", "Fechar terça-feira, 02/02/2027?", "Hoje no Google:", "Dr. Roberto: 8h45 às 18h",
            "Clínica: 8h às 18h", "[Nos dois perfis]", "[Só no Dr. Roberto]", "[Só na clínica]", "[Cancelar]", "",
            "Ensaio no Google, que confere o pedido e não muda nada:",
            "  Dr. Roberto: o Google aceitaria a lista, com 3 datas marcadas. Conferi depois: o perfil continua como estava.",
            "  Clínica: o Google aceitaria a lista, com 1 data marcada. Conferi depois: o perfil continua como estava.", ""])), tela)
        self.assertEqual(len(self.gravacoes(ensaio=True)), 2)

    def test_ensaio_recusado(self):
        self.google.horarios[CLINICA].pop("regularHours")
        codigo, tela = self.horarios("--ensaio", "fechar 02/02")
        self.assertEqual(codigo, 2)
        self.assertIn("Clínica: o Google recusou a mudança do horário: o perfil não tem horário da semana.", tela)
        self.assertIn("Dr. Roberto: o Google aceitaria", tela)

    def test_ensaio_sem_nada_a_mudar_e_pedido_que_nao_entende(self):
        self.assertIn("Dr. Roberto: nada a mudar, já está fechado nesse dia.", self.horarios("--ensaio", "fechar 01/02")[1])
        feitos = len(self.gravacoes(ensaio=True))
        self.assertIn('Não entendi "depois" e "almoço" e não fiz nada.', self.horarios("--ensaio", "fechar 31/12 depois do almoço")[1])
        self.assertIn("Datas marcadas no Google", self.horarios("--ensaio", "datas")[1])
        self.assertIn("mande /tutorial.", self.horarios("--ensaio", "ajuda")[1])
        self.assertIn("Como mudar o horário no Google", self.horarios("--ensaio", "tutorial")[1])
        self.assertIn("Falta a data. Escreva assim: /fechar 02/02", self.horarios("--ensaio", "fechar")[1])
        self.assertEqual(len(self.gravacoes(ensaio=True)), feitos)

    def test_google_fora_do_ar(self):
        self.google.erro = FORA_DO_AR
        codigo, tela = self.horarios("--ensaio", "fechar 02/02")
        self.assertEqual((codigo, tela.count("Não consegui ler: o Google não respondeu.")), (2, 2))

    def test_falta_uma_chave(self):
        self.chaves = self.env(GOOGLE_CLIENT_ID="ID-DE-TESTE", GOOGLE_CLIENT_SECRET=SEGREDO)
        codigo, tela = self.horarios()
        self.assertEqual(codigo, 2)
        self.assertIn("GOOGLE_REFRESH_TOKEN", tela)
        self.assertEqual(self.google.pedidos, [])

    def test_nao_existe_forma_de_gravar_por_ele(self):
        fonte = Path(comandos.__file__).read_text(encoding="utf-8")
        self.assertEqual(fonte.count("mudar_datas("), 1)
        self.assertIn("ensaio=True)", next(linha for linha in fonte.splitlines() if "mudar_datas(" in linha))
        self.horarios("--ensaio", "fechar 26/01 a 02/02")
        patches = [parse_qs(urlsplit(url).query) for m, url in self.google.pedidos if m == "PATCH"]
        self.assertEqual(patches, [{"updateMask": ["specialHours"], "validateOnly": ["true"]}] * 2)

    def test_conferir_so_olha_o_perfil_das_avaliacoes(self):
        codigo, tela = self.comando("conferir", "--env", self.chaves)
        self.assertEqual((codigo, tela.count("lendo as avaliações")), (0, 1))

    def test_rodar_simulado_sobe_com_os_dois_perfis(self):
        achados = {}
        with mock.patch.object(comandos.Servico, "rodar", lambda servico: (achados.update(servico=servico), servico.passo())), \
                mock.patch.object(comandos, "Google", comandos.Google):
            arquivo = self.env(TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID=4242, MODO="simulado")
            tela = self.comando("rodar", "--env", arquivo, "--dados", self.dados, "--saida", self.saida)[1]
        self.addCleanup(lambda: achados["servico"].banco.fechar())
        self.assertEqual(list(achados["servico"].agenda.nomes.values()), ["Dr. Roberto", "Clínica"], tela)
        self.assertEqual(list(achados["servico"].perfis), ["simulado-roberto"])


if __name__ == "__main__":
    unittest.main()
