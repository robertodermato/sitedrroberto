"""Seção 9A, itens 5 e 11, e a regra do item 12: o que o bot entende, o que recusa, os feriados e o que vai para o site."""

import unittest
from datetime import date, timedelta

from avaliacoes import feriados, pedidos
from avaliacoes.google import ler_horarios
from avaliacoes.horarios import para_o_site
from avaliacoes.pedidos import AJUDA, DATAS, Pedido, Recusa, entender
from simulado.google_falso import DO_PRIMEIRO, semana

from .apoio_horarios import marcada

HOJE = date(2026, 12, 24)  # uma quinta-feira
D = date


def dias(de: date, ate: date) -> tuple[date, ...]:
    return tuple(de + timedelta(days=n) for n in range((ate - de).days + 1))


class Entende(unittest.TestCase):
    def confere(self, esperado, *textos, hoje=HOJE):
        for texto in textos:
            with self.subTest(texto=texto):
                self.assertEqual(entender(texto, hoje), esperado)

    def test_fechar_um_dia(self):
        self.confere(Pedido("fechar", (D(2027, 2, 2),)), "fechar 02/02", "/fechar 02/02", "Fechar 2/2", "FECHAR 02/02/2027",
                     "fechar 02/02/27", "/fechar@rezende_avaliacoes_bot 02/02", "fechar 2 de fevereiro", "fechar dia 02/02.",
                     "fechar o Google no dia 2 de Fevereiro de 2027", "  fechar   02/02  ", "fechar 02/02!")

    def test_fechar_um_periodo(self):
        virada = Pedido("fechar", dias(D(2026, 12, 26), D(2027, 1, 2)), periodo=True)
        self.assertEqual(len(virada.datas), 8)
        self.confere(virada, "fechar 26/12 a 02/01", "fechar 26/12 até 02/01", "fechar 26/12 - 02/01", "fechar 26/12-02/01",
                     "fechar 26/12 – 2/1", "fechar de 26/12 a 02/01", "fechar do dia 26/12 ao dia 02/01", "fechar 26/12/2026 a 02/01",
                     "fechar 26/12 a 02/01/27", "fechar sábado, 26/12, a sábado, 02/01", "fechar 26 de dezembro a 2 de janeiro")

    def test_fechar_uma_lista(self):
        self.confere(Pedido("fechar", (D(2027, 2, 8), D(2027, 2, 9))), "fechar 08/02 e 09/02", "fechar 09/02, 08/02",
                     "fechar os dias 08/02 e 09/02", "fechar segunda, 08/02, e terça, 09/02", "fechar 08/02 segunda, 09/02 terça",
                     "fechar 08/02, terça 09/02", "fechar 08/02 e 09/02 e 08/02")
        self.confere(Pedido("fechar", (D(2026, 12, 24), D(2026, 12, 25), D(2026, 12, 31))), "fechar 24/12, 25/12 e 31/12",
                     "fechar hoje, amanhã e 31/12")

    def test_trocar_o_horario(self):
        self.confere(Pedido("horario", (D(2026, 12, 31),), abre=8 * 60, fecha=12 * 60), "31/12 das 8h às 12h", "31/12 das 08:00 as 12:00",
                     "31/12, das 8h até 12h", "31/12 8h-12h", "31/12 de 8:00 a 12h00", "dia 31/12 das 8H ÀS 12H", "quinta 31/12 das 8h às 12h")
        self.confere(Pedido("horario", (D(2026, 12, 31),), abre=8 * 60 + 45, fecha=12 * 60 + 30), "31/12 das 8h45 às 12h30",
                     "31/12 das 08:45 às 12:30", "31/12 das 8:45 às 12h30")
        self.confere(Pedido("horario", dias(D(2026, 12, 28), D(2026, 12, 30)), True, 8 * 60, 12 * 60), "28/12 a 30/12 das 8h às 12h")

    def test_fechar_mais_cedo(self):
        self.confere(Pedido("fechar_as", (D(2026, 12, 31),), fecha=12 * 60), "fechar 31/12 às 12h", "fechar 31/12 as 12:00",
                     "fechar dia 31/12, às 12h")
        self.confere(Pedido("fechar_as", (HOJE,), fecha=16 * 60 + 30), "fechar hoje às 16h30")

    def test_abrir(self):
        self.confere(Pedido("abrir", (D(2027, 2, 2),)), "abrir 02/02", "/abrir 2 de fevereiro", "Abrir terça-feira, 02/02")
        self.confere(Pedido("abrir", dias(D(2026, 12, 26), D(2027, 1, 2)), periodo=True), "abrir 26/12 a 02/01")

    def test_cada_forma_do_verbo(self):
        for escrito in ("fechar", "fecha", "feche"):
            self.confere(Pedido("fechar", (D(2027, 2, 2),)), f"{escrito} 02/02", f"/{escrito} 02/02", f"{escrito.upper()} dia 02/02",
                         f"{escrito} terça, 02/02")
            self.confere(Pedido("fechar", (D(2027, 2, 8), D(2027, 2, 9))), f"{escrito} 08/02 e 09/02")
            self.confere(Pedido("fechar_as", (D(2026, 12, 31),), fecha=12 * 60), f"{escrito} 31/12 às 12h")
        for escrito in ("abrir", "abre", "abra", "reabrir", "reabre", "reabra"):
            self.confere(Pedido("abrir", (D(2027, 2, 2),)), f"{escrito} 02/02", f"/{escrito} 02/02", f"{escrito.capitalize()} o dia 02/02")
            self.confere(Pedido("abrir", dias(D(2026, 12, 26), D(2027, 1, 2)), periodo=True), f"{escrito} 26/12 a 02/01")

    def test_hora_sem_o_h(self):
        self.confere(Pedido("horario", (D(2026, 12, 31),), abre=8 * 60, fecha=12 * 60), "31/12 das 8 às 12", "31/12 das 08 as 12",
                     "31/12 das 8 até 12", "31/12 das 8h às 12", "31/12 das 8 às 12h", "31/12 das 8h até 12", "31/12, das 8 às 12.")
        self.confere(Pedido("horario", (D(2026, 12, 31),), abre=8 * 60 + 45, fecha=12 * 60), "31/12 das 8h45 às 12", "31/12 das 8:45 até 12")
        self.confere(Pedido("horario", dias(D(2026, 12, 28), D(2026, 12, 30)), True, 9 * 60, 17 * 60), "28/12 a 30/12 das 9 às 17")
        self.confere(Pedido("fechar_as", (D(2026, 12, 31),), fecha=12 * 60), "fechar 31/12 às 12", "fechar 31/12 as 12", "fecha 31/12, às 12",
                     "feche quinta, 31/12, às 12")

    def test_datas_e_ajuda(self):
        self.confere(DATAS, "datas", "/datas", "Datas", "/datas@rezende_avaliacoes_bot")
        self.confere(AJUDA, "ajuda", "/ajuda", "/start", "Ajuda!")

    def test_cada_jeito_de_escrever_a_data(self):
        for texto, esperada in (("1º de maio", D(2027, 5, 1)), ("1° de maio", D(2027, 5, 1)), ("1o de maio", D(2027, 5, 1)),
                                ("1 de maio", D(2027, 5, 1)), ("3 de março", D(2027, 3, 3)), ("hoje", HOJE), ("amanhã", D(2026, 12, 25)),
                                ("amanha", D(2026, 12, 25)), ("HOJE", HOJE), ("24/12", HOJE), ("23/12", D(2027, 12, 23)),
                                ("24/12/2027", D(2027, 12, 24))):
            self.confere(Pedido("fechar", (esperada,)), f"fechar {texto}")

    def test_sem_ano_no_periodo_o_fim_vem_depois_do_comeco(self):
        self.confere(Pedido("fechar", dias(D(2027, 1, 30), D(2027, 2, 2)), periodo=True), "fechar 30/01 a 02/02")
        self.confere(Pedido("fechar", dias(D(2028, 2, 28), D(2028, 3, 1)), periodo=True), "fechar 28/02 a 01/03", hoje=D(2027, 6, 1))
        self.assertIn(D(2028, 2, 29), entender("fechar 28/02 a 01/03", D(2027, 6, 1)).datas)

    def test_dia_da_semana_certo_passa(self):
        self.confere(Pedido("fechar", (D(2027, 2, 2),)), "fechar terça, 02/02", "fechar terça-feira 02/02", "fechar 02/02 terça",
                     "fechar 02/02 (terça-feira)", "fechar 02/02, terca feira")


class Recusado(unittest.TestCase):
    def recusa(self, texto: str, hoje: date = HOJE) -> Recusa:
        with self.assertRaises(Recusa) as achada:
            entender(texto, hoje)
        return achada.exception

    def test_palavra_desconhecida_recusa_o_pedido_inteiro(self):
        for texto, palavra in (
            ("fechar 31/12 depois do almoço", '"depois" e "almoço"'), ("fechar 02/02 na clínica", '"clínica"'),
            ("fechar 02/02 só no Dr. Roberto", '"só"'), ("não fechar 02/02", '"não"'), ("fechar 02/02 talvez", '"talvez"'),
            ("fechar 02/02 e 09/02 menos 08/02", '"menos"'), ("fechar 26 a 30/12", '"26"'), ("31/12 das 8h às 12 horas", '"horas"'),
            ("31/12 das 8.30 às 12h", '"8.30"'), ("fechar 02.02", '"02.02"'), ("fechar 02/02/202", '"02/02/202"'),
            ("fechar 02/02 às 12h45min", '"12h45min"'), ("fechar meio-dia 02/02", '"meio-dia"'), ("oi, tudo bem?", '"oi"'),
            ("fechar 02/02 🙂", '"🙂"'), ("fechar feriado", '"feriado"'), ("reabertura 02/02", '"reabertura"'), ("fechar02/02", '"fechar02/02"'),
        ):
            with self.subTest(texto=texto):
                erro = self.recusa(texto)
                self.assertTrue(erro.com_exemplos)
                self.assertIn(palavra if palavra not in ('"8.30"', '"02.02"') else "Não entendi", str(erro))

    def test_a_tolerancia_nao_abre_excecao(self):
        for texto, palavra in (
            ("não fechar 02/02", '"não"'), ("não fecha 02/02", '"não"'), ("nao feche 02/02", '"nao"'), ("não abre 02/02", '"não"'),
            ("não reabra 02/02", '"não"'), ("fecha 31/12 depois do almoço", '"depois" e "almoço"'), ("feche 31/12 depois das 12", '"depois"'),
            ("fecha 31/12 às 12 e meia", '"meia"'), ("fecha 31/12 às 12 da tarde", '"da" e "tarde"'), ("fechado 02/02", '"fechado"'),
            ("fecham 02/02", '"fecham"'), ("fechou 02/02", '"fechou"'), ("abrem 02/02", '"abrem"'), ("aberto 02/02", '"aberto"'),
            # Número sem o h só é hora logo depois de "das", "às" ou "até". Solto, podia ser um dia.
            ("fechar 31", '"31"'), ("fechar dia 31", '"31"'), ("fecha 26 e 27/12", '"26"'), ("fechar 26/12 a 30", '"30"'),
            ("fechar 26/12 - 30", '"30"'), ("fechar 31/12 12", '"12"'), ("31/12 8 às 12", '"8"'), ("31/12 de 8 às 12", '"8"'),
            ("31/12 das 8 a 12", '"12"'), ("31/12 das 8-12", '"12"'), ("fechar 31/12 às 12 30", '"30"'), ("fechar 31/12 às 12.30", '"12.30"'),
            ("fechar 31/12 às 1230", '"1230"'), ("31/12 das 8 às 12 e das 14 às 18 horas", '"horas"'),
        ):
            with self.subTest(texto=texto):
                erro = self.recusa(texto)
                self.assertTrue(erro.com_exemplos)
                self.assertIn(palavra if palavra != '"12.30"' else '"30"', str(erro))
        for texto in ("fechar 26/12 até 30", "fechar 31/12 até 12", "31/12 às 12", "fecha às 12", "das 8 às 12", "abre 31/12 às 8", "fecha",
                      "reabre", "fecha 31/12 abre 02/02", "31/12 das 8 às 12 às 14", "31/12 das 8 às 12 e das 14 às 18", "fecha 31/12 às 12 e 02/02"):
            with self.subTest(texto=texto):
                self.assertEqual(str(self.recusa(texto)), "Não entendi o pedido e não fiz nada.")
        self.assertIn("não sei se é para fechar ou para atender das 8h às 12h", str(self.recusa("fecha 31/12 das 8 às 12")))
        self.assertIn('"abrir" só tira a marcação', str(self.recusa("reabre 31/12 das 8 às 12")))
        self.assertEqual(str(self.recusa("fecha 31/12 às 25")), "A hora 25 não existe. Escreva de novo.")
        self.assertEqual(str(self.recusa("31/12 das 12 às 8")), "A hora final, 8h, tem de ser depois da inicial, 12h. Escreva de novo.")

    def test_palavras_conhecidas_que_nao_formam_um_pedido(self):
        for texto in ("fechar", "02/02", "abrir", "", "   ", "fechar 02/02 a", "fechar a 02/02", "fechar 02/02 03/02", "fechar quarta",
                      "fechar fechar 02/02", "abrir 02/02 às 12h", "31/12 às 12h", "31/12 das 8h", "31/12 até 12h", "fechar 31/12 até 12h",
                      "fechar 31/12 12h", "das 8h às 12h", "fechar às 12h", "datas 02/02", "ajuda fechar", "fechar 24/12 e 26/12 a 02/01",
                      "fechar 26/12 a 02/01 e 05/01", "fechar 02/02 datas", "31/12 das 8h às 12h às 14h", ",", "-", "fechar 02/02 e",
                      "31/12 das 8h às 12h e das 14h às 18h"):
            with self.subTest(texto=texto):
                erro = self.recusa(texto)
                self.assertTrue(erro.com_exemplos)
                self.assertEqual(str(erro), "Não entendi o pedido e não fiz nada.")

    def test_fechar_das_tanto_as_tanto_tem_dois_sentidos(self):
        como = "Para atender só nesse horário, escreva a data e as horas, assim: 31/12 das 8h às 12h"
        self.assertEqual(str(self.recusa("fechar 31/12 das 8h às 12h")),
                         f"Não fiz nada: não sei se é para fechar ou para atender das 8h às 12h. {como}")
        self.assertEqual(str(self.recusa("abrir 31/12 das 8h às 12h")),
                         f'Não fiz nada: "abrir" só tira a marcação e volta o horário normal. {como}')

    def test_dia_da_semana_errado(self):
        for texto in ("fechar quarta, 02/02", "fechar 02/02 quarta-feira", "fechar 08/02, quarta 02/02", "fechar 30/01 a quarta, 02/02"):
            with self.subTest(texto=texto):
                self.assertEqual(str(self.recusa(texto)), "02/02/2027 é terça-feira, e você escreveu quarta. Escreva de novo.")
        self.assertIn("é sábado, e você escreveu domingo", str(self.recusa("fechar domingo, 26/12")))

    def test_data_que_ja_passou(self):
        for texto in ("fechar 23/12/2026", "fechar 02/02/2026", "abrir 01/01/26", "fechar 20/12/2026 a 30/12/2026"):
            with self.subTest(texto=texto):
                self.assertIn("já passou", str(self.recusa(texto)))

    def test_mais_de_60_dias(self):
        self.assertEqual(len(entender("fechar 01/02 a 01/04", HOJE).datas), 60)
        self.assertIn("tem 61 dias, e o máximo é 60", str(self.recusa("fechar 01/02 a 02/04")))
        lista = [D(2027, 1, 1) + timedelta(days=2 * n) for n in range(61)]
        self.assertIn("61 dias", str(self.recusa("fechar " + ", ".join(f"{d:%d/%m}" for d in lista))))
        self.assertEqual(len(entender("fechar " + ", ".join(f"{d:%d/%m}" for d in lista[:60]), HOJE).datas), 60)

    def test_mais_de_12_meses(self):
        self.assertIn("25/12/2027 está a mais de 12 meses", str(self.recusa("fechar 25/12/2027")))
        self.assertIn("29/02/2028 está a mais de 12 meses", str(self.recusa("fechar 29/02")))
        self.assertEqual(entender("fechar 28/02/2029", D(2028, 2, 29)).datas, (D(2029, 2, 28),))

    def test_hora_final_antes_da_inicial(self):
        for texto in ("31/12 das 12h às 8h", "31/12 das 8h às 8h"):
            self.assertIn("tem de ser depois da inicial", str(self.recusa(texto)))

    def test_data_ou_hora_que_nao_existe(self):
        for texto in ("fechar 31/02", "fechar 00/01", "fechar 15/13", "fechar 31 de abril", "fechar 29/02/2027"):
            with self.subTest(texto=texto):
                self.assertRegex(str(self.recusa(texto)), "^A data .+ não existe")
        for texto in ("31/12 das 8h às 24h", "31/12 das 8h75 às 12h", "fechar 31/12 às 25:00"):
            with self.subTest(texto=texto):
                self.assertRegex(str(self.recusa(texto)), "^A hora .+ não existe")

    def test_fim_antes_do_comeco(self):
        self.assertIn("vem antes do começo", str(self.recusa("fechar 05/02 a 02/02/2027")))

    def test_nenhum_texto_estranho_derruba_o_leitor(self):
        """Tudo o que se escreve com as palavras conhecidas vira pedido, comando ou recusa."""
        pecas = ["fechar", "abrir", "02/02", "26/12", "a", "e", ",", "das", "às", "8h", "12h", "terça", "hoje", "datas", "de", "12", "reabre"]
        for a in pecas:
            for b in pecas:
                for c in pecas:
                    for d in ("", "03/02", "12h", "a", "quarta"):
                        try:
                            self.assertIsInstance(entender(f"{a} {b} {c} {d}", HOJE), (Pedido, str))
                        except Recusa:
                            pass


class Feriados(unittest.TestCase):
    def test_pascoa(self):
        for ano, dia in {2024: D(2024, 3, 31), 2025: D(2025, 4, 20), 2026: D(2026, 4, 5), 2027: D(2027, 3, 28), 2028: D(2028, 4, 16),
                         2030: D(2030, 4, 21), 2038: D(2038, 4, 25), 2285: D(2285, 3, 22)}.items():
            self.assertEqual(feriados.pascoa(ano), dia)

    def test_2027_inteiro(self):
        self.assertEqual({f"{d:%d/%m}": nome for d, nome in sorted(feriados.do_ano(2027).items())}, {
            "01/01": "Ano-Novo", "02/02": "Navegantes", "08/02": "Carnaval", "09/02": "Carnaval", "26/03": "Sexta-feira Santa",
            "21/04": "Tiradentes", "01/05": "Dia do Trabalho", "27/05": "Corpus Christi", "07/09": "Independência",
            "20/09": "Revolução Farroupilha", "12/10": "Nossa Senhora Aparecida", "02/11": "Finados", "15/11": "Proclamação da República",
            "20/11": "Consciência Negra", "24/12": "véspera de Natal", "25/12": "Natal", "31/12": "véspera de Ano-Novo"})

    def test_dois_no_mesmo_dia(self):
        self.assertEqual(feriados.do_ano(2000)[D(2000, 4, 21)], "Tiradentes e Sexta-feira Santa")

    def test_proximos_na_virada_do_ano(self):
        self.assertEqual(feriados.proximos(HOJE, 10), [HOJE, D(2026, 12, 25), D(2026, 12, 31), D(2027, 1, 1)])
        self.assertEqual(feriados.proximos(D(2027, 1, 22), 10), [])
        self.assertEqual(feriados.proximos(D(2027, 1, 23), 10), [D(2027, 2, 2)])


class NoSite(unittest.TestCase):
    """Dr. Roberto: segunda, terça e quarta, e sexta. Quinta, sábado e domingo sem atendimento."""

    def avisos(self, *entradas: dict, hoje: date = HOJE) -> list[dict]:
        return para_o_site(ler_horarios({"regularHours": DO_PRIMEIRO, "specialHours": {"specialHourPeriods": list(entradas)}}), hoje)

    def test_periodo_da_virada_e_horario_trocado(self):
        periodo = [marcada(d.day, d.month, d.year) for d in dias(D(2026, 12, 25), D(2027, 1, 2))]
        self.assertEqual(self.avisos(marcada(22, 2, 2027, "08:45-12:00"), *periodo),
                         [{"de": "2026-12-25", "ate": "2027-01-02", "fechado": True},
                          {"de": "2027-02-22", "ate": "2027-02-22", "abre": "08:45", "fecha": "12:00"}])

    def test_dia_sem_atendimento_no_meio_nao_quebra(self):
        # Quarta 30/12 e sexta 01/01, com a quinta sem marcação; segunda 04/01, com o fim de semana no meio.
        self.assertEqual(self.avisos(marcada(30, 12, 2026), marcada(1, 1, 2027), marcada(4, 1, 2027)),
                         [{"de": "2026-12-30", "ate": "2027-01-04", "fechado": True}])

    def test_dia_de_atendimento_ou_marcado_no_meio_quebra(self):
        self.assertEqual([a["de"] for a in self.avisos(marcada(28, 12, 2026), marcada(30, 12, 2026))], ["2026-12-28", "2026-12-30"])
        self.assertEqual(self.avisos(marcada(30, 12, 2026), marcada(31, 12, 2026, "08:00-12:00"), marcada(1, 1, 2027)), [
            {"de": "2026-12-30", "ate": "2026-12-30", "fechado": True},
            {"de": "2026-12-31", "ate": "2026-12-31", "abre": "08:00", "fecha": "12:00"},
            {"de": "2027-01-01", "ate": "2027-01-01", "fechado": True}])

    def test_dia_sem_atendimento_sozinho_nao_vira_aviso(self):
        self.assertEqual(self.avisos(marcada(31, 12, 2026)), [])
        self.assertEqual(self.avisos(marcada(26, 12, 2026), marcada(27, 12, 2026)), [])

    def test_periodo_em_curso_mantem_o_comeco_e_o_que_acabou_sai(self):
        periodo = [marcada(28, 12, 2026), marcada(29, 12, 2026), marcada(30, 12, 2026)]
        for hoje, esperado in ((D(2026, 12, 30), ["2026-12-28"]), (D(2026, 12, 31), [])):
            self.assertEqual([a["de"] for a in self.avisos(*periodo, hoje=hoje)], esperado)

    def test_so_o_que_comeca_em_ate_60_dias(self):
        self.assertEqual(HOJE + timedelta(days=60), D(2027, 2, 22))
        self.assertEqual([a["de"] for a in self.avisos(marcada(22, 2, 2027), marcada(24, 2, 2027))], ["2027-02-22"])

    def test_dia_com_mais_de_um_horario_nao_vai(self):
        self.assertEqual(self.avisos(marcada(28, 12, 2026, "08:00-12:00"), marcada(28, 12, 2026, "14:00-18:00")), [])

    def test_meia_noite_chega_vazia(self):
        self.assertEqual(marcada(28, 12, 2026, "00:00-06:00")["openTime"], {})
        self.assertEqual(self.avisos(marcada(28, 12, 2026, "00:00-06:00"))[0]["abre"], "00:00")
        lidos = ler_horarios({"regularHours": semana(monday="00:00-06:00"), "specialHours": {"specialHourPeriods": [
            {"startDate": {"year": 2026, "month": 12, "day": 28}, "openTime": {"hours": 18}, "closeTime": {},
             "endDate": {"year": 2026, "month": 12, "day": 29}}]}})
        self.assertEqual((lidos.semana[0], lidos.marcas[D(2026, 12, 28)]), (((0, 360),), ((1080, 1440),)))
        self.assertEqual(pedidos.hora(1440), "0h")


if __name__ == "__main__":
    unittest.main()
