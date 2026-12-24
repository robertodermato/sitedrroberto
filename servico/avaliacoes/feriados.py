"""Os feriados de Porto Alegre e as duas vésperas que costumam mudar o horário. Tudo calculado, sem buscar nada fora."""

from datetime import date, timedelta

FIXOS = {
    (1, 1): "Ano-Novo",
    (2, 2): "Navegantes",
    (21, 4): "Tiradentes",
    (1, 5): "Dia do Trabalho",
    (7, 9): "Independência",
    (20, 9): "Revolução Farroupilha",
    (12, 10): "Nossa Senhora Aparecida",
    (2, 11): "Finados",
    (15, 11): "Proclamação da República",
    (20, 11): "Consciência Negra",
    (24, 12): "véspera de Natal",
    (25, 12): "Natal",
    (31, 12): "véspera de Ano-Novo",
}
# Dias contados a partir do domingo de Páscoa.
PELA_PASCOA = {-48: "Carnaval", -47: "Carnaval", -2: "Sexta-feira Santa", 60: "Corpus Christi"}


def pascoa(ano: int) -> date:
    """O domingo de Páscoa, pela regra do calendário gregoriano."""
    a, (b, c) = ano % 19, divmod(ano, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mes, dia = divmod(h + m - 7 * n + 114, 31)
    return date(ano, mes, dia + 1)


def do_ano(ano: int) -> dict[date, str]:
    nomes = {date(ano, mes, dia): nome for (dia, mes), nome in FIXOS.items()}
    for distancia, nome in PELA_PASCOA.items():
        dia = pascoa(ano) + timedelta(days=distancia)
        nomes[dia] = f"{nomes[dia]} e {nome}" if dia in nomes else nome
    return nomes


def nome(dia: date) -> str:
    return do_ano(dia.year).get(dia, "feriado")


def proximos(hoje: date, dias: int) -> list[date]:
    """Do mais próximo ao mais distante, contando hoje."""
    fim = hoje + timedelta(days=dias)
    return sorted(dia for ano in {hoje.year, fim.year} for dia in do_ano(ano) if hoje <= dia <= fim)
