"""As regras dos horários, sem rede: o que o Google mostra em cada dia, o que um pedido muda e o que vai para o site."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property

from . import pedidos
from .pedidos import Pedido

Faixa = tuple[int, int]  # abre e fecha, em minutos desde a meia-noite
Marca = tuple[Faixa, ...]  # o que está marcado numa data; sem nenhuma faixa, fechado
FECHADO: Marca = ()

NO_SITE_ANTES = timedelta(days=60)


@dataclass(frozen=True)
class Entrada:
    """Uma data marcada, lida, com o que o Google mandou ao lado: é o que volta para ele sem mudança."""

    dia: date
    faixa: Faixa | None  # None: fechado
    crua: dict


@dataclass(frozen=True)
class Horarios:
    """O que o Google respondeu sobre um perfil. Vive só na memória."""

    semana: dict[int, Marca]  # 0 é segunda-feira; dia sem atendimento não está aqui
    entradas: tuple[Entrada, ...]
    em_analise: bool = False
    funcionando: bool = True  # falso: o perfil está como fechado de vez ou temporariamente

    @cached_property
    def marcas(self) -> dict[date, Marca]:
        return marcas_de(self.entradas)

    def atende(self, dia: date) -> bool:
        """Pelo horário da semana, sem olhar as datas marcadas."""
        return dia.weekday() in self.semana

    def no_dia(self, dia: date) -> Marca:
        return self.marcas.get(dia, self.semana.get(dia.weekday(), FECHADO))

    def nas_datas(self, datas: Iterable[date]) -> dict[date, Marca | None]:
        """A marcação de cada data; None é sem marcação."""
        return {dia: self.marcas.get(dia) for dia in datas}


def marcas_de(entradas: Iterable[Entrada]) -> dict[date, Marca]:
    por_dia: dict[date, list[Faixa | None]] = {}
    for entrada in entradas:
        por_dia.setdefault(entrada.dia, []).append(entrada.faixa)
    return {dia: FECHADO if None in faixas else tuple(sorted(faixas)) for dia, faixas in sorted(por_dia.items())}


def planejar(pedido: Pedido, lidos: Horarios) -> tuple[dict[date, Marca | None], str]:
    """O que muda em cada data deste perfil. Se nada muda, a segunda parte diz por quê."""
    muda: dict[date, Marca | None] = {}
    puladas = []
    for dia in pedido.datas:
        nova, motivo = _nova_marca(pedido, lidos, dia)
        if motivo:
            puladas.append(motivo)
        elif nova != lidos.marcas.get(dia):
            muda[dia] = nova
    if muda:
        return muda, ""
    nesse = "nesse dia" if len(pedido.datas) == 1 else "nesses dias"
    if len(puladas) == len(pedido.datas):
        return {}, f"{' ou '.join(sorted(set(puladas)))} {nesse}"
    ja = {pedidos.FECHAR: "já está fechado", pedidos.ABRIR: "não tem marcação"}
    return {}, f"{ja.get(pedido.acao, 'já está com esse horário')} {nesse}"


def _nova_marca(pedido: Pedido, lidos: Horarios, dia: date) -> tuple[Marca | None, str]:
    """A marca que o pedido põe na data, ou o motivo de não mexer nela."""
    if pedido.acao == pedidos.FECHAR:
        return FECHADO, ""
    if pedido.acao == pedidos.ABRIR:
        return None, ""
    if pedido.periodo and lidos.marcas.get(dia) == FECHADO:
        return None, "já está fechado"
    if not lidos.atende(dia) and (pedido.periodo or pedido.acao == pedidos.FECHAR_AS):
        return None, "não atende"
    abre = pedido.abre if pedido.acao == pedidos.HORARIO else lidos.semana[dia.weekday()][0][0]
    if abre >= pedido.fecha:
        return None, f"só abre às {pedidos.hora(abre)}"
    return ((abre, pedido.fecha),), ""


def agrupar(marcas: dict[date, Marca]) -> list[tuple[date, date, Marca]]:
    """Dias seguidos com a mesma marcação viram um trecho só."""
    trechos: list[tuple[date, date, Marca]] = []
    for dia, marca in sorted(marcas.items()):
        if trechos and trechos[-1][1] + timedelta(days=1) == dia and trechos[-1][2] == marca:
            trechos[-1] = (trechos[-1][0], dia, marca)
        else:
            trechos.append((dia, dia, marca))
    return trechos


def para_o_site(lidos: Horarios, hoje: date) -> list[dict]:
    """A chave horarios do arquivo do site: períodos fechados e dias com o horário trocado."""
    periodos: list[list[date]] = []
    for dia in (dia for dia, marca in lidos.marcas.items() if marca == FECHADO):
        if periodos and _so_sem_atendimento(lidos, periodos[-1][-1], dia):
            periodos[-1].append(dia)
        else:
            periodos.append([dia])
    avisos = [{"de": dias[0], "ate": dias[-1], "fechado": True} for dias in periodos
              if any(lidos.atende(dia) for dia in dias)]  # quinta-feira fechada sozinha não é novidade
    avisos += [{"de": dia, "ate": dia, "abre": _relogio(marca[0][0]), "fecha": _relogio(marca[0][1])}
               for dia, marca in lidos.marcas.items() if len(marca) == 1]
    return [aviso | {"de": aviso["de"].isoformat(), "ate": aviso["ate"].isoformat()}
            for aviso in sorted(avisos, key=lambda a: a["de"]) if aviso["ate"] >= hoje and aviso["de"] <= hoje + NO_SITE_ANTES]


def _so_sem_atendimento(lidos: Horarios, de: date, ate: date) -> bool:
    """Entre um dia fechado e outro só há dias sem atendimento e sem marcação? Dias seguidos também contam."""
    dia = de + timedelta(days=1)
    while dia < ate:
        if lidos.atende(dia) or dia in lidos.marcas:
            return False
        dia += timedelta(days=1)
    return True


def _relogio(minutos: int) -> str:
    return f"{minutos % 1440 // 60:02d}:{minutos % 60:02d}"
