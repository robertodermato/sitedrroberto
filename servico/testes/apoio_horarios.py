"""O serviço com os dois perfis do perfis.json e os horários do Google falso."""

import json
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlsplit

from avaliacoes import config
from simulado.google_falso import GoogleFalso, hora

from .apoio import SP, Caso, crua, paginas

PERFIS = config.ler_perfis(config.PERFIS)
ROBERTO, CLINICA = (perfil.place_id for perfil in PERFIS)
FORA_DO_AR = OSError("fora do ar")
ERRO_500 = (500, {"error": {"status": "INTERNAL"}})
OS_DOIS, SO_ROBERTO, SO_CLINICA = "Nos dois perfis", "Só no Dr. Roberto", "Só na clínica"
OS_QUATRO = [OS_DOIS, SO_ROBERTO, SO_CLINICA, "Cancelar"]


def em(dia: int, mes: int, ano: int, horas: int = 12, minutos: int = 0) -> datetime:
    return datetime(ano, mes, dia, horas, minutos, tzinfo=SP).astimezone(timezone.utc)


def marcada(dia: int, mes: int, ano: int, horas: str = "", **outros) -> dict:
    """Uma data como o Google a guarda: fechada, ou com horas="08:00-12:00"."""
    entrada = {"startDate": {"year": ano, "month": mes, "day": dia}}
    if not horas:
        return entrada | {"closed": True} | outros
    abre, fecha = horas.split("-")
    return entrada | {"openTime": hora(abre), "closeTime": hora(fecha)} | outros


class ComHorarios(Caso):
    AGORA = em(4, 1, 2027)

    def setUp(self):
        super().setUp()
        self.relogio.instante = self.AGORA
        self.google = GoogleFalso(paginas([crua(1), crua(2)])).com_todos_os_perfis()

    def subir(self):
        """Sobe com os dois perfis e dá uma volta: coleta, leitura dos horários e lembretes."""
        self.ligar(PERFIS)
        self.passar()

    # ---------- Google ----------

    def marcar(self, place_id: str, *entradas: dict) -> None:
        """Roberto marca à mão no Google: a lista passa a ser esta."""
        self.google.horarios[place_id]["specialHours"] = {"specialHourPeriods": list(entradas)}

    def no_google(self, place_id: str) -> list[dict]:
        return self.google.horarios[place_id].get("specialHours", {}).get("specialHourPeriods", [])

    def datas(self, place_id: str) -> dict[date, str]:
        """O que está no Google, resumido: a data e "fechado" ou "8:0-12:0"."""
        resumo = {}
        for e in self.no_google(place_id):
            horas = "-".join(f"{(e.get(c) or {}).get('hours', 0)}:{(e.get(c) or {}).get('minutes', 0)}" for c in ("openTime", "closeTime"))
            resumo[date(*e["startDate"].values())] = "fechado" if e.get("closed") else horas
        return resumo

    def gravacoes(self, ensaio: bool = False) -> list[str]:
        """O endereço de cada PATCH: só os que gravam, ou só os de ensaio."""
        return [url for metodo, url in self.google.pedidos
                if metodo == "PATCH" and ("validateOnly" in parse_qs(urlsplit(url).query)) == ensaio]

    # ---------- Telegram ----------

    @property
    def numero(self) -> int:
        """A última mensagem que o bot mandou."""
        return next(n for acao, n, _, _ in reversed(self.tg.historico) if acao == "enviou")

    @property
    def texto(self) -> str:
        return self.tg.mensagens[self.numero]["texto"]

    @property
    def botoes(self) -> list[str]:
        return [rotulo for rotulo, _ in self.tg.mensagens[self.numero]["botoes"]]

    def dizer(self, texto: str) -> str:
        self.tg.escrever(texto)
        self.passar()
        return self.texto

    def apertar(self, rotulo: str, numero: int | None = None) -> str:
        numero = numero or self.numero
        self.tg.tocar(numero, rotulo)
        self.passar()
        return self.tg.mensagens[numero]["texto"]

    def lembretes(self) -> list[str]:
        return [texto for texto in self.enviadas() if "O Google mostra aberto" in texto]

    def do_site(self) -> list[dict]:
        return json.loads((self.saida / "avaliacoes.json").read_text(encoding="utf-8"))["horarios"]
