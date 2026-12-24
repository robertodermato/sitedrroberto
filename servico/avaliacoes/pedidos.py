"""Lê o pedido de horário que Roberto escreve ao bot. Ou entende a mensagem inteira, ou recusa a mensagem inteira."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

MAXIMO_DE_DIAS = 60

FECHAR = "fechar"  # o dia todo
FECHAR_AS = "fechar_as"  # abre no horário normal e fecha na hora pedida
HORARIO = "horario"  # abre e fecha nas horas pedidas
ABRIR = "abrir"  # tira a marcação

DATAS = "datas"
AJUDA = "ajuda"
TUTORIAL = "tutorial"
COMANDOS = {"datas": DATAS, "ajuda": AJUDA, "help": AJUDA, "start": AJUDA, "tutorial": TUTORIAL}

SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
MESES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro",
         "dezembro")


@dataclass(frozen=True)
class Pedido:
    acao: str
    datas: tuple[date, ...]  # em ordem, sem repetir
    periodo: bool = False
    abre: int | None = None  # minutos desde a meia-noite
    fecha: int | None = None


class Recusa(Exception):
    """O pedido não vale, e o motivo vai para Roberto. Sem motivo que baste, a resposta leva os exemplos."""

    def __init__(self, motivo: str, com_exemplos: bool = False):
        super().__init__(motivo)
        self.com_exemplos = com_exemplos


def sem_acento(texto: str) -> str:
    """Minúsculas e sem acento. O º de "1º" vira "o"."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))


# Quem escreve depressa troca a forma do verbo.
TROCAR = ("mudar", "muda", "trocar", "troca")  # sozinhos ou antes de "horário"
VERBOS = {FECHAR: ("fechar", "fecha", "feche"), ABRIR: ("abrir", "abre", "abra", "reabrir", "reabre", "reabra"),
          HORARIO: ("horario", *TROCAR)}
_VERBO_DE = {escrito: verbo for verbo, formas in VERBOS.items() for escrito in formas}

_SEMANA = "|".join(sem_acento(dia) for dia in SEMANA)
# A ordem importa: o que não casar com nada cai em "desconhecida", e o pedido inteiro é recusado.
_PALAVRAS = re.compile("|".join(f"(?P<{tipo}>{padrao})" for tipo, padrao in (
    ("data", r"\d{1,2}/\d{1,2}(?:/(?:\d{4}|\d{2}))?(?![\w/:])"),
    ("extenso", rf"\d{{1,2}}[o°]? de (?:{'|'.join(MESES)})(?: (?:de )?\d{{4}})?(?![\w/:])"),
    ("hora", r"(?:\d{1,2}h(?:\d{2})?|\d{1,2}:\d{2})(?![\w/:])"),
    ("semana", rf"(?:{_SEMANA})(?: ?- ?feira| feira)?(?![\w/:])"),
    ("relativa", r"(?:hoje|amanha)(?![\w/:])"),
    ("verbo", rf"(?:{'|'.join(_VERBO_DE)})(?![\w/:])"),
    ("comando", rf"(?:{'|'.join(COMANDOS)})(?![\w/:])"),
    ("ate", r"(?:ate|ao?)(?![\w/:])|-"),
    ("as", r"as(?![\w/:])"),
    ("das", r"das(?![\w/:])"),
    ("e", r"e(?![\w/:])"),
    ("virgula", r","),
    ("ligacao", r"(?:dias?|os?|de|do|no|na|em|google)(?![\w/:])"),
    ("numero", r"\d{1,2}(?![\w/:])"),  # só vale como hora, e só depois de "das", "às" ou "até"
    ("espaco", r"\s+"),
    ("desconhecida", r"[^\s,]+"),
)))


@dataclass(frozen=True)
class _Palavra:
    tipo: str
    texto: str


def entender(texto: str, hoje: date) -> Pedido | str:
    """O pedido, ou DATAS, AJUDA ou TUTORIAL. Levanta Recusa com o motivo."""
    palavras = _separar(texto)
    estranhas = {p.texto for p in palavras if p.tipo == "desconhecida"}
    if estranhas:
        # Do jeito que ele escreveu, quando dá para achar no texto.
        escritas = [e for e in (escrita.strip(".,!?()\"'") for escrita in texto.split()) if sem_acento(e) in estranhas]
        lista = " e ".join(f'"{e[:40]}"' for e in (escritas or sorted(estranhas))[:3])
        raise Recusa(f"Não entendi {lista} e não fiz nada.", com_exemplos=True)
    if [p.tipo for p in palavras] == ["comando"]:
        return COMANDOS[palavras[0].texto]
    return _Leitor(palavras, hoje).pedido()


def _separar(texto: str) -> list[_Palavra]:
    limpo = re.sub(r"[–—−]", "-", sem_acento(texto).strip())
    limpo = re.sub(r"^/(\w+)(?:@\w+)?", r"\1", limpo)  # /fechar e /fechar@nome_do_bot
    limpo = re.sub(r"[.!?()\"']", " ", limpo)
    limpo = re.sub(r"\s+", " ", limpo)
    palavras = [p for p in (_Palavra(achada.lastgroup, achada.group()) for achada in _PALAVRAS.finditer(limpo)) if p.tipo != "espaco"]
    for n, palavra in enumerate(palavras):
        if palavra.tipo == "numero":
            tipo = "hora" if n and palavras[n - 1].texto in ("das", "as", "ate") else "desconhecida"
            palavras[n] = _Palavra(tipo, palavra.texto)
    return [p for p in palavras if p.tipo != "ligacao"]


class _Leitor:
    """Percorre as palavras na ordem da tabela: verbo, datas e horas. Sobrou alguma, o pedido não vale."""

    def __init__(self, palavras: list[_Palavra], hoje: date):
        self.palavras, self.hoje, self.posicao = palavras, hoje, 0

    def pedido(self) -> Pedido:
        verbo = self._verbo()
        if verbo and not self._ve("data") and not self._ve("semana"):
            raise self._falta_a_data(verbo)
        datas, periodo = self._datas()
        abre, fecha = self._horas()
        if self.posicao < len(self.palavras):
            raise self._nao_entendi()
        if abre is not None and verbo in (FECHAR, ABRIR):
            faixa = f"das {hora(abre)} às {hora(fecha)}"
            motivo = (f"não sei se é para fechar ou para atender {faixa}" if verbo == FECHAR
                      else "/abrir só tira a marcação e volta o horário normal")
            raise Recusa(f"Não fiz nada: {motivo}. Para atender só nesse horário, escreva: "
                         f"/horario {self._escritas(datas, periodo)} {faixa}")
        if abre is not None:
            return Pedido(HORARIO, datas, periodo, abre, fecha)
        if verbo == HORARIO:
            raise self._falta_a_faixa(self._escritas(datas, periodo), fecha)
        if verbo == FECHAR:
            return Pedido(FECHAR, datas, periodo) if fecha is None else Pedido(FECHAR_AS, datas, periodo, None, fecha)
        if verbo == ABRIR and fecha is None:
            return Pedido(ABRIR, datas, periodo)
        raise self._nao_entendi()

    def _verbo(self) -> str | None:
        palavra = self._pegar("verbo")
        if palavra and palavra.texto in TROCAR and self._ve("verbo") and self.palavras[self.posicao].texto == "horario":
            self._pegar("verbo")  # "mudar o horário"
        return _VERBO_DE[palavra.texto] if palavra else None

    # ---------- O que falta no pedido ----------

    def _falta_a_data(self, verbo: str) -> Recusa:
        """O Telegram faz de /fechar um link, e o toque nele manda a palavra sozinha."""
        abre, fecha = self._horas()
        if self.posicao < len(self.palavras) or (verbo == FECHAR and abre is not None) or (verbo == ABRIR and fecha is not None):
            return self._nao_entendi()
        if verbo != HORARIO:
            return Recusa(f"Falta a data. Escreva assim: /{verbo} 02/02" + (f" às {hora(fecha)}" if fecha is not None else ""))
        if abre is None:
            return Recusa("Faltam a data e as horas. Escreva assim: /horario 24/02 das 8h às 12h")
        return Recusa(f"Falta a data. Escreva assim: /horario 24/02 das {hora(abre)} às {hora(fecha)}")

    @staticmethod
    def _falta_a_faixa(datas: str, fecha: int | None) -> Recusa:
        """Com uma hora só, /horario não sabe se ela é a de abrir ou a de fechar."""
        if fecha is None:
            return Recusa(f"Faltam as horas. Escreva assim: /horario {datas} das 8h às 12h")
        de, ate = (8 * 60, fecha) if fecha > 8 * 60 else (fecha, 12 * 60)
        return Recusa("Não fiz nada: falta a hora de abrir ou a de fechar. Escreva de um destes dois jeitos:\n"
                      f"/horario {datas} das {hora(de)} às {hora(ate)} abre às {hora(de)} e fecha às {hora(ate)}.\n"
                      f"/fechar {datas} às {hora(fecha)} abre no horário normal e fecha às {hora(fecha)}.")

    def _escritas(self, datas: tuple[date, ...], periodo: bool) -> str:
        """As datas como Roberto as escreve. Só a que cai daqui a um ano exato precisa do ano: sem ele, seria hoje."""
        escritas = [f"{dia:%d/%m/%Y}" if dia == _um_ano_depois(self.hoje) else f"{dia:%d/%m}" for dia in datas]
        if periodo:
            return f"{escritas[0]} a {escritas[-1]}"
        return ", ".join(escritas[:-1]) + " e " + escritas[-1] if len(escritas) > 1 else escritas[0]

    # ---------- Datas ----------

    def _datas(self) -> tuple[tuple[date, ...], bool]:
        primeira = self._data()
        if self._ve("virgula", "ate"):  # "sábado, 26/12, a sábado, 02/01", como o próprio bot escreve
            self._pegar("virgula")
        if self._ve("ate", "data", pula=("semana", "virgula")):
            self._pegar("ate")
            ultima = self._data(depois_de=primeira)
            if ultima < primeira:
                raise Recusa(f"O fim do período, {ultima:%d/%m/%Y}, vem antes do começo, {primeira:%d/%m/%Y}. Escreva de novo.")
            quantos = (ultima - primeira).days + 1
            self._cabe(quantos)
            return tuple(primeira + timedelta(days=n) for n in range(quantos)), quantos > 1
        datas = {primeira}
        while self._ve("e", "data", pula=("semana", "virgula")) or self._ve("virgula", "data", pula=("semana", "virgula", "e")):
            while self._pegar("virgula") or self._pegar("e"):
                pass
            datas.add(self._data())
        self._cabe(len(datas))
        return tuple(sorted(datas)), False

    @staticmethod
    def _cabe(quantos: int) -> None:
        if quantos > MAXIMO_DE_DIAS:
            raise Recusa(f"O pedido tem {quantos} dias, e o máximo é {MAXIMO_DE_DIAS}. Escreva um período menor.")

    def _data(self, depois_de: date | None = None) -> date:
        """Uma data, com o dia da semana antes ou depois dela, se houver."""
        semana = self._pegar("semana")
        if semana:
            self._pegar("virgula")
        palavra = self._pegar("data") or self._pegar("extenso") or self._pegar("relativa")
        if not palavra:
            raise self._nao_entendi()
        dia = self._resolver(palavra, depois_de)
        if dia < self.hoje:
            raise Recusa(f"{dia:%d/%m/%Y} já passou. Escreva de novo.")
        if dia > _um_ano_depois(self.hoje):
            raise Recusa(f"{dia:%d/%m/%Y} está a mais de 12 meses. Escreva uma data mais próxima.")
        if not semana:
            if self._ve("semana"):
                semana = self._pegar("semana")
            elif self._ve("virgula", "semana") and not self._ve("virgula", "data", pula=("semana", "virgula")):
                self._pegar("virgula")
                semana = self._pegar("semana")
        if semana:
            escrito = [sem_acento(nome) for nome in SEMANA].index(re.match(_SEMANA, semana.texto)[0])
            if escrito != dia.weekday():
                raise Recusa(f"{dia:%d/%m/%Y} é {dia_da_semana(dia)}, e você escreveu {SEMANA[escrito]}. Escreva de novo.")
        return dia

    def _resolver(self, palavra: _Palavra, depois_de: date | None) -> date:
        if palavra.tipo == "relativa":
            return self.hoje + timedelta(days=palavra.texto == "amanha")
        if palavra.tipo == "data":
            dia, mes, ano = [int(n) for n in palavra.texto.split("/")] + [None] * (2 - palavra.texto.count("/"))
        else:
            numeros = [int(n) for n in re.findall(r"\d+", palavra.texto)]
            mes = next(n for n, nome in enumerate(MESES, 1) if nome in palavra.texto)
            dia, ano = numeros[0], numeros[1] if len(numeros) > 1 else None
        if ano is not None:
            anos = [ano + 2000 if ano < 100 else ano]
            partida = date.min
        else:
            # A próxima vez que a data acontece; 29 de fevereiro pode levar 8 anos.
            partida = depois_de + timedelta(days=1) if depois_de else self.hoje
            anos = range(partida.year, partida.year + 9)
        for tentado in anos:
            try:
                achada = date(tentado, mes, dia)
            except ValueError:
                continue
            if achada >= partida:
                return achada
        raise Recusa(f"A data {palavra.texto} não existe. Escreva de novo.")

    # ---------- Horas ----------

    def _horas(self) -> tuple[int | None, int | None]:
        """Abre e fecha. Só a hora de fechar vem de "às 12h"."""
        if self._ve("virgula", "das") or self._ve("virgula", "as") or self._ve("virgula", "hora"):
            self._pegar("virgula")
        if self._ve("as", "hora"):
            self._pegar("as")
            return None, self._hora()
        if self._ve("das", "hora") or self._ve("hora"):
            self._pegar("das")
            abre = self._hora()
            if not (self._pegar("as") or self._pegar("ate")) or not self._ve("hora"):
                raise self._nao_entendi()
            fecha = self._hora()
            if fecha <= abre:
                raise Recusa(f"A hora final, {hora(fecha)}, tem de ser depois da inicial, {hora(abre)}. Escreva de novo.")
            return abre, fecha
        return None, None

    def _hora(self) -> int:
        texto = self._pegar("hora").texto
        horas, minutos = (int(n or 0) for n in (re.split("[h:]", texto) + [""])[:2])
        if horas > 23 or minutos > 59:
            raise Recusa(f"A hora {texto} não existe. Escreva de novo.")
        return horas * 60 + minutos

    # ---------- Palavras ----------

    def _ve(self, *tipos: str, pula: tuple[str, ...] = ()) -> bool:
        """As próximas palavras são destes tipos? "data" vale para os três jeitos de escrever uma data."""
        posicao = self.posicao
        for ordem, tipo in enumerate(tipos):
            while ordem and posicao < len(self.palavras) and self.palavras[posicao].tipo in pula:
                posicao += 1
            aceitos = ("data", "extenso", "relativa") if tipo == "data" else (tipo,)
            if posicao >= len(self.palavras) or self.palavras[posicao].tipo not in aceitos:
                return False
            posicao += 1
        return True

    def _pegar(self, tipo: str) -> _Palavra | None:
        if self.posicao < len(self.palavras) and self.palavras[self.posicao].tipo == tipo:
            self.posicao += 1
            return self.palavras[self.posicao - 1]
        return None

    @staticmethod
    def _nao_entendi() -> Recusa:
        return Recusa("Não entendi o pedido e não fiz nada.", com_exemplos=True)


def _um_ano_depois(hoje: date) -> date:
    try:
        return hoje.replace(year=hoje.year + 1)
    except ValueError:  # 29 de fevereiro
        return hoje.replace(year=hoje.year + 1, day=28)


def dia_da_semana(dia: date) -> str:
    nome = SEMANA[dia.weekday()]
    return nome if dia.weekday() > 4 else f"{nome}-feira"


def hora(minutos: int) -> str:
    """8h, 8h45. Hora depois da meia-noite volta ao zero."""
    horas, resto = divmod(minutos % 1440, 60)
    return f"{horas}h{resto:02d}" if resto else f"{horas}h"
