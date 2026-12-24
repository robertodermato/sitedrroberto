"""O texto das mensagens dos horários e os botões de cada uma."""

from collections.abc import Iterable
from datetime import date

from . import feriados, pedidos
from .banco_horarios import Linha, Mudanca
from .horarios import FECHADO, Horarios, Marca, agrupar, planejar
from .pedidos import Pedido, dia_da_semana, hora

NOS_DOIS = "Nos dois perfis"
CANCELAR = "Cancelar"
VAMOS_ABRIR = "Vamos abrir"
DESFAZER = "Desfazer"
TENTAR = "Tentar de novo"

# Numa lista de até tantas datas, a pergunta mostra o horário de cada uma; no período e na lista maior, só as marcadas.
LISTA_CURTA = 7

AJUDA = """Mande o pedido assim:

/fechar 02/02
/fechar 26/12 a 02/01
/fechar 08/02 e 09/02
/fechar 31/12 às 12h
/horario 31/12 das 8h às 12h
/abrir 02/02
/datas

Nada muda antes de você confirmar no botão. Para ver cada um explicado, mande /tutorial."""

TUTORIAL = """Como mudar o horário no Google

Eu mudo o horário de uma data nos dois perfis do Google: o do Dr. Roberto e o da clínica. O horário normal da semana eu não mudo.

1. Fechar um dia
/fechar 02/02
Eu respondo com o dia da semana e com o que o Google mostra hoje. Confira e toque no botão: nos dois perfis ou só em um. Sem o toque, nada muda.

2. Fechar vários dias
/fechar 26/12 a 02/01 fecha o período inteiro.
/fechar 08/02 e 09/02 fecha só esses dias.

3. Mudar o horário de um dia
/horario 24/02 das 8h às 12h abre às 8h e fecha às 12h.
/fechar 24/02 às 12h abre no horário normal e fecha às 12h.

4. Voltar ao horário normal
/abrir 02/02 tira a marcação do dia.

5. Ver o que está marcado
/datas mostra as datas dos dois perfis.

Errou? Toque em Desfazer, na mensagem do resultado. Vale por 7 dias.
Antes de cada feriado eu aviso, se a data ainda não estiver marcada.
No site do Dr. Roberto, o aviso aparece sozinho 15 dias antes."""

# O que aparece ao digitar a barra. Não cresce sem Roberto pedir.
MENU = (("ajuda", "Exemplos de pedido"), ("tutorial", "Cada comando explicado"), ("datas", "Datas marcadas no Google"))

VENCEU = "Este pedido venceu. Escreva de novo."
MUDOU_DEPOIS = "Essa data mudou depois. Escreva /datas para ver como está."
AINDA_NAO_MOSTRA = "o Google aceitou, mas ainda não mostra a mudança. Escreva /datas daqui a alguns minutos."
EM_ANALISE = "O Google ainda está analisando a mudança."
OUTRAS_MUDARAM = "Atenção: outra data marcada também mudou no Google. Escreva /datas para conferir."
LEMBRETE_TROCADO = "Esta mensagem não vale mais. O lembrete está em outra, mais abaixo."
NAO_LI = "Não consegui ler os horários no Google."

# Avisos curtos que aparecem no alto da tela depois do toque num botão.
AVISO_MUDANDO = "Gravando no Google. O resultado aparece na mensagem."
AVISO_LENDO = "Lendo o Google de novo."
AVISO_CANCELADO = "Cancelado."
AVISO_VENCEU = "Este pedido venceu."

Botao = tuple[str, str, str]  # rótulo, ação e perfil


# ---------- Pedaços de frase ----------


def maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]


def extenso(dia: date) -> str:
    return f"{dia_da_semana(dia)}, {dia:%d/%m/%Y}"


def quando(pedido: Pedido) -> str:
    dias = [extenso(dia) for dia in pedido.datas]
    if pedido.periodo:
        return f"de {dias[0]}, a {dias[-1]} ({len(dias)} dias)"
    if len(dias) < 3:
        return ", e ".join(dias)
    return f"{'; '.join(dias[:-1])}; e {dias[-1]}"


def o_pedido(pedido: Pedido) -> str:
    """O começo da pergunta, que serve também para dizer qual pedido venceu ou foi cancelado."""
    dias = quando(pedido)
    if pedido.acao == pedidos.FECHAR:
        return f"Fechar {dias}"
    if pedido.acao == pedidos.FECHAR_AS:
        return f"Fechar {dias}, às {hora(pedido.fecha)}"
    if pedido.acao == pedidos.ABRIR:
        return f"Tirar a marcação {'' if pedido.periodo else 'de '}{dias}, e voltar ao horário normal"
    return f"Trocar o horário {'' if pedido.periodo else 'de '}{dias}, para {faixa((pedido.abre, pedido.fecha))}"


def como_fica(pedido: Pedido) -> str:
    if pedido.acao == pedidos.FECHAR:
        return "fechado"
    if pedido.acao == pedidos.FECHAR_AS:
        return f"fechando às {hora(pedido.fecha)}"
    if pedido.acao == pedidos.ABRIR:
        return "no horário normal"
    return f"das {faixa((pedido.abre, pedido.fecha))}"


def faixa(horas: tuple[int, int]) -> str:
    return f"{hora(horas[0])} às {hora(horas[1])}"


def marca(horas: Marca) -> str:
    return " e ".join(map(faixa, horas)) or "fechado"


def no_dia(lidos: Horarios, dia: date) -> str:
    return "sem atendimento" if dia not in lidos.marcas and not lidos.atende(dia) else marca(lidos.no_dia(dia))


def marcadas(marcas: dict[date, Marca]) -> list[str]:
    return [f"{extenso(de)}: {marca(horas)}" if de == ate else f"de {extenso(de)}, a {extenso(ate)}: {marca(horas)}"
            for de, ate, horas in agrupar(marcas)]


def no_perfil(nome: str) -> str:
    """no perfil do Dr. Roberto, no perfil da clínica."""
    return f"no perfil da {nome.lower()}" if nome.endswith("a") else f"no perfil do {nome}"


def so_no(nome: str) -> str:
    """O rótulo do botão, mais curto: Só no Dr. Roberto, Só na clínica."""
    return f"Só na {nome.lower()}" if nome.endswith("a") else f"Só no {nome}"


def nos_perfis(nomes: list[str]) -> str:
    return "nos dois perfis" if len(nomes) == 2 else " e ".join(map(no_perfil, nomes))


def caber(texto: str, limite: int) -> str:
    """Pedido com muitas datas pode passar do limite do Telegram, que conta em UTF-16; aqui não há emoji."""
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


# ---------- Pergunta ----------


def escolhas(nomes: dict[str, str], ultimo: str) -> list[Botao]:
    """Um botão para cada escolha possível. nomes: só os perfis em que o pedido muda alguma coisa."""
    botoes = [(NOS_DOIS, "mudar", "")] if len(nomes) == 2 else []
    botoes += [(so_no(nome), "mudar", chave) for chave, nome in nomes.items()]
    return botoes + [(ultimo, "cancelar", "")]


def pergunta(pedido: Pedido, nomes: dict[str, str], lidos: dict[str, Horarios], falhas: dict[str, str]) -> tuple[str, list[Botao]]:
    """A confirmação, com o que o Google mostra hoje. Sem botão, não há nada a mudar."""
    if not lidos:
        return f"{o_pedido(pedido)}\n{nao_li(falhas)}\nNada mudou.", [(TENTAR, "ler", ""), (CANCELAR, "cancelar", "")]
    mudam, linhas = {}, []
    em_cada_dia = not pedido.periodo and len(pedido.datas) <= LISTA_CURTA
    alguma_marcada = False
    for chave, nome in nomes.items():
        if chave in falhas:
            linhas.append(f"{nome}: não consegui ler ({falhas[chave]})")
            continue
        muda, motivo = planejar(pedido, lidos[chave])
        if muda:
            mudam[chave] = nome
            marcas = {dia: horas for dia, horas in lidos[chave].marcas.items() if dia in pedido.datas}
            alguma_marcada = alguma_marcada or bool(marcas)
            motivo = _hoje(pedido, lidos[chave]) if em_cada_dia else "; ".join(marcadas(marcas)) or "nenhuma"
        linhas.append(f"{nome}: {motivo}")
    if not mudam and not falhas:
        return "\n".join([f"Nada a mudar: {quando(pedido)}.", *linhas]), []
    texto = [f"{o_pedido(pedido)}?"]
    if pedido.periodo and pedido.acao in (pedidos.HORARIO, pedidos.FECHAR_AS):
        texto.append("Vale só nos dias em que cada perfil atende. Dia já fechado continua fechado.")
    if em_cada_dia:
        texto += ["Hoje no Google:", *linhas]
    elif alguma_marcada or len(mudam) < len(nomes):
        texto += ["Já marcadas no Google:", *linhas]
    botoes = escolhas(mudam, CANCELAR)
    return "\n".join(texto), [(TENTAR, "ler", "")] + botoes if falhas else botoes


def _hoje(pedido: Pedido, lidos: Horarios) -> str:
    if len(pedido.datas) == 1:
        return no_dia(lidos, pedido.datas[0])
    return "; ".join(f"{dia:%d/%m}, {no_dia(lidos, dia)}" for dia in pedido.datas)


def lembrete(dia: date, nomes: dict[str, str], lidos: dict[str, Horarios]) -> tuple[str, list[Botao]]:
    """nomes: só os perfis que o Google mostra abertos no feriado."""
    return "\n".join([
        f"{maiuscula(extenso(dia))}, é {feriados.nome(dia)}. O Google mostra aberto:",
        *(f"{nome}: {no_dia(lidos[chave], dia)}" for chave, nome in nomes.items()),
        f"Para encurtar o horário, escreva: /horario {dia:%d/%m} das 8h às 12h",
    ]), escolhas(nomes, VAMOS_ABRIR)


# ---------- Resultado ----------


def resultado(linha: Linha, mudancas: list[Mudanca], nomes: dict[str, str]) -> str:
    """O texto de um pedido que já teve resposta, refeito só com o que está no banco."""
    pedido = linha.pedido
    if linha.situacao == "cancelado":
        if linha.lembrete:
            dia = pedido.datas[0]
            return f"{maiuscula(extenso(dia))}, {feriados.nome(dia)}: vamos abrir. Não lembro mais dessa data."
        return f"Cancelado: {o_pedido(pedido)[0].lower()}{o_pedido(pedido)[1:]}. Nada mudou no Google."
    if linha.situacao == "vencido":
        if linha.lembrete:
            return f"{maiuscula(extenso(pedido.datas[0]))}, foi {feriados.nome(pedido.datas[0])}. Este lembrete venceu."
        return f"{o_pedido(pedido)}.\n{VENCEU}"

    def perfis(*situacoes: str) -> list[str]:
        return [nomes.get(m.perfil, m.perfil) for m in mudancas if m.situacao in situacoes]

    fica, linhas = f"{quando(pedido)}, {como_fica(pedido)}", []
    if feitos := perfis("feito", "desfazendo"):
        linhas.append(f"Feito e conferido no Google: {fica} {nos_perfis(feitos)}.")
    if aceitos := perfis("aceito"):
        linhas.append(f"{maiuscula(fica)} {nos_perfis(aceitos)}: {AINDA_NAO_MOSTRA}")
    if desfeitos := perfis("desfeito"):
        linhas.append(f"Desfeito e conferido no Google: {quando(pedido)}, como estava antes {nos_perfis(desfeitos)}.")
    if desfeitos := perfis("desfeito_aceito"):
        linhas.append(f"Desfeito, {quando(pedido)}, {nos_perfis(desfeitos)}: {AINDA_NAO_MOSTRA}")
    if not linhas:
        linhas.append(f"{o_pedido(pedido)}: não deu certo.")
    for m in mudancas:
        if m.motivo:
            onde = no_perfil(nomes.get(m.perfil, m.perfil))
            linhas.append(f"{'Não deu certo' if m.situacao in ('falhou', 'desistiu') else 'Não consegui desfazer'} {onde}: {m.motivo}.")
    if any(m.em_analise for m in mudancas):
        linhas.append(EM_ANALISE)
    if any(m.outras_mudaram for m in mudancas):
        linhas.append(OUTRAS_MUDARAM)
    if linha.situacao == "mudou":
        linhas.append(MUDOU_DEPOIS)
    elif perfis("desistiu"):
        linhas.append(VENCEU)
    return "\n".join(linhas)


def botoes_do_resultado(linha: Linha, mudancas: list[Mudanca]) -> list[Botao]:
    if linha.situacao != "feito":
        return []
    situacoes = {m.situacao for m in mudancas}
    botoes = [(TENTAR, "tentar", "")] if "falhou" in situacoes else []
    if situacoes & {"feito", "aceito", "desfazendo"}:
        travou = any(m.motivo for m in mudancas if m.situacao in ("feito", "aceito", "desfazendo"))
        botoes.append((TENTAR if travou and not botoes else DESFAZER, "desfazer", ""))
    return botoes


# ---------- Datas, falhas e recusas ----------


def datas(nomes: dict[str, str], lidos: dict[str, Horarios], falhas: dict[str, str], hoje: date) -> str:
    if not lidos:
        return f"{nao_li(falhas)}\nEscreva /datas de novo daqui a alguns minutos."
    linhas = ["Datas marcadas no Google, de hoje em diante:"]
    for chave, nome in nomes.items():
        linhas += ["", f"{nome}:"]
        if chave in falhas:
            linhas.append(f"não consegui ler ({falhas[chave]})")
            continue
        linhas += marcadas({dia: horas for dia, horas in lidos[chave].marcas.items() if dia >= hoje}) or ["nenhuma"]
        if lidos[chave].em_analise:
            linhas.append(EM_ANALISE)
    return "\n".join(linhas)


def resumo_do_perfil(lidos: Horarios, hoje: date) -> list[str]:
    """O horário da semana e as datas marcadas, para o comando horarios."""
    linhas = ["Horário da semana:"]
    for dia, nome in enumerate(pedidos.SEMANA):
        linhas.append(f"  {nome}: {marca(lidos.semana[dia]) if dia in lidos.semana else 'sem atendimento'}")
    linhas.append("Datas marcadas, de hoje em diante:")
    linhas += [f"  {linha}" for linha in marcadas({d: horas for d, horas in lidos.marcas.items() if d >= hoje}) or ["nenhuma"]]
    if passadas := sum(dia < hoje for dia in lidos.marcas):
        linhas.append(f"Datas marcadas que já passaram: {passadas}")
    if not lidos.funcionando:
        linhas.append("O Google mostra este perfil como fechado, de vez ou temporariamente.")
    if lidos.em_analise:
        linhas.append(EM_ANALISE)
    return linhas


def nao_li(falhas: dict[str, str]) -> str:
    return f"{NAO_LI}\nMotivo: {'; '.join(_sem_repetir(falhas.values()))}."


def falha_na_rodada(motivos: Iterable[str]) -> str:
    return f"{NAO_LI}\nMotivo: {'; '.join(_sem_repetir(motivos))}.\nTento de novo a cada hora."


def recusa(recusado: pedidos.Recusa) -> str:
    return f"{recusado}\n\n{AJUDA}" if recusado.com_exemplos else str(recusado)


def erro_no_programa(motivo: str) -> str:
    return f"Deu erro no programa dos horários: {motivo}.\nEscreva /datas para ver como está no Google."


def _sem_repetir(motivos: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(motivos))
