"""O texto de cada mensagem que Roberto recebe no Telegram."""

from datetime import datetime, tzinfo

from .comum import Avaliacao
from .telegram import tamanho

PUBLICAR = "Publicar"
NAO_PUBLICAR = "Não publicar"
TIRAR = "Tirar do site"
VER = "Ver de novo"

CONTINUA = "\n\n(continua na próxima mensagem)"
CONTINUACAO = "(continuação)\n\n"

TEXTO_APAGADO = "Texto apagado."
SUBSTITUIDA = "Esta mensagem não vale mais. A avaliação está em outra, mais abaixo."
VELHA = "Esta mensagem não vale mais."

# Avisos curtos que aparecem no alto da tela depois do toque num botão.
AVISO_PUBLICADA = "Aprovada e já no site."
AVISO_SO_SEIS = "Aprovada, mas o site mostra só as seis mais recentes."
AVISO_FORA = "Não está no site."
AVISO_DEPOIS = "Decisão guardada. O site será refeito quando o Google voltar a responder."
AVISO_SEM_TEXTO = "O Google não está respondendo. Tente de novo mais tarde."


def dia(quando: datetime, fuso: tzinfo) -> str:
    return quando.astimezone(fuso).strftime("%d/%m/%Y")


def hora(quando: datetime, fuso: tzinfo) -> str:
    return quando.astimezone(fuso).strftime("%d/%m/%Y às %Hh%M")


def avaliacao(a: Avaliacao, fuso: tzinfo, limite: int) -> list[str]:
    """A avaliação inteira, em uma mensagem ou em quantas o limite do Telegram exigir."""
    titulo = "Avaliação editada pelo autor no Google" if a.foi_editada else "Avaliação no Google"
    estrelas = "★" * a.nota + "☆" * (5 - a.nota)
    cabeca = f"{titulo}\n{estrelas}\n{a.autor}\n{dia(a.editada_em, fuso)}\n\n"
    if tamanho(cabeca + a.texto) <= limite:
        return [cabeca + a.texto]
    partes, resto, comeco = [], a.texto, cabeca
    while tamanho(comeco + resto) > limite:
        corte = _corte(resto, limite - tamanho(comeco + CONTINUA))
        partes.append(comeco + resto[:corte].rstrip() + CONTINUA)
        resto, comeco = resto[corte:].lstrip(), CONTINUACAO
    return partes + [comeco + resto]


def _corte(texto: str, cabem: int) -> int:
    """Onde cortar: no último espaço que couber; sem espaço, no limite."""
    fim = usado = 0
    while fim < len(texto) and usado + tamanho(texto[fim]) <= cabem:
        usado += tamanho(texto[fim])
        fim += 1
    espaco = max(texto.rfind(" ", 0, fim), texto.rfind("\n", 0, fim))
    return espaco if espaco > fim // 2 else fim


def decidida(quem: str, publicada: bool) -> str:
    return f"{quem}\nDecisão: {'aprovada para o site' if publicada else 'não publicada'}"


def sem_nome(quando: datetime, fuso: tzinfo) -> str:
    return f"Avaliação de {dia(quando, fuso)}"


def sem_decisao(quando: datetime, fuso: tzinfo) -> str:
    return f"{sem_nome(quando, fuso)}\nAinda sem decisão"


def saiu_do_google(quando: datetime, fuso: tzinfo) -> str:
    return f"{sem_nome(quando, fuso)}\nFoi apagada no Google ou ficou sem texto. Não está no site."


def falha(motivo: str, ultima: datetime | None, sai_em: datetime | None, fuso: tzinfo) -> str:
    texto = f"Não consegui atualizar as avaliações do site.\nMotivo: {motivo}.\n"
    if ultima:
        texto += (f"O site continua com as avaliações de {hora(ultima, fuso)}. "
                  f"Se nada mudar, elas saem em {dia(sai_em, fuso)}.\n")
    else:
        texto += "O site está sem avaliações, só com os botões do Google.\n"
    return texto + "Tento de novo a cada hora."
