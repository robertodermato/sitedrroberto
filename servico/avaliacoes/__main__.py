"""Comandos: rodar, quem-sou, autorizar, conferir, horarios e saude."""

import argparse
import os
import signal
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from . import autorizacao, config, pedidos
from . import mensagens_horarios as textos
from .banco import Banco
from .comum import Falha, Relogio, resumo
from .google import Contagem, Google, lista_inteira
from .horarios import planejar
from .registro import ligar, registro
from .servico import Servico, saudavel
from .telegram import Telegram


def rodar(opcoes, relogio: Relogio) -> int:
    c = config.carregar(opcoes.env)
    perfis = config.ler_perfis(config.PERFIS)
    ligar(relogio, c.fuso, c.segredos)
    if c.simulado:
        from simulado.google_falso import GoogleFalso

        google = Google("", "", "", relogio, pedir=GoogleFalso.da_rodada(opcoes.rodada).com_todos_os_perfis().pedir)
        registro.info("Modo simulado: Google falso, rodada %d.", opcoes.rodada)
    else:
        google = Google(*(c.valores[nome] for nome in config.DO_GOOGLE), relogio)
    telegram = Telegram(c.valores["TELEGRAM_BOT_TOKEN"], c.chat, relogio, c.simulado)
    opcoes.dados.mkdir(parents=True, exist_ok=True)
    opcoes.saida.mkdir(parents=True, exist_ok=True)
    banco = Banco(opcoes.dados / "decisoes.sqlite")
    Servico(perfis, google, telegram, banco, opcoes.dados, opcoes.saida, relogio, c.fuso, c.simulado).rodar()
    return 0


def quem_sou(opcoes, relogio: Relogio) -> int:
    valores = config.valores_de(opcoes.env)
    config.exigir(valores, ("TELEGRAM_BOT_TOKEN",))
    telegram = Telegram(valores["TELEGRAM_BOT_TOKEN"], None, relogio)
    print("Mande /start para @rezende_avaliacoes_bot no Telegram. Esperando...", flush=True)
    achados = {}
    while not achados:
        # Sem confirmar nada: quem mandou /start antes também aparece.
        for novidade in telegram.novidades(5):
            mensagem = novidade.get("message") or {}
            chat = mensagem.get("chat") or {}
            if chat.get("type") == "private" and (mensagem.get("text") or "").startswith("/start"):
                achados[chat["id"]] = chat.get("first_name", "")
        relogio.dormir(1)
    for numero, nome in achados.items():
        print(f"TELEGRAM_CHAT_ID={numero}   ({nome})")
    if len(achados) > 1:
        print("Mais de uma pessoa mandou /start: use só o número que está ao lado do seu nome.")
    return 0


def autorizar(opcoes, relogio: Relogio) -> int:
    if not opcoes.env.is_file():
        raise Falha("não achei o arquivo .env")
    valores = config.valores_de(opcoes.env)
    config.exigir(valores, ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"))
    print("Abrindo o navegador. Entre com a conta do Google que administra o perfil e permita o acesso.")
    print("Espero a resposta por até 5 minutos...", flush=True)
    try:
        google = Google(valores["GOOGLE_CLIENT_ID"], valores["GOOGLE_CLIENT_SECRET"], "", relogio)
        autorizacao.autorizar(google, opcoes.env)
    except Falha as falha:
        raise Falha(f"{falha}. O .env ficou como estava") from None
    print("Acesso autorizado. A chave está gravada no .env.\n", flush=True)
    return conferir(opcoes, relogio)


def conferir(opcoes, relogio: Relogio) -> int:
    """Sempre com o Google de verdade, qualquer que seja o MODO. Só lê, e só mostra números."""
    valores = config.valores_de(opcoes.env)
    config.exigir(valores, config.DO_GOOGLE)
    google = Google(*(valores[nome] for nome in config.DO_GOOGLE), relogio)
    codigo = 0
    for perfil in config.ler_perfis(config.PERFIS):
        if not perfil.arquivo:
            continue  # deste, só os horários
        print(f"Perfil {perfil.chave}: lendo as avaliações no Google...", flush=True)
        try:
            mostrar(google.contar(perfil))
        except Falha as falha:
            print(f"  Não consegui conferir: {falha}.")
            codigo = 2
    return codigo


def mostrar(c: Contagem) -> None:
    for rotulo, numero in (
        ("Média", str(c.media).replace(".", ",")),
        ("Total no Google", c.total),
        ("Lidas agora", c.lidas),
        ("Com texto", c.com_texto),
        ("Só com estrelas", c.so_estrelas),
        ("Anônimas", c.anonimas),
        ('Com "(Translated by Google)"', c.com_traducao),
        ('Com "(Original)"', c.com_original),
        ("Com resposta do dono", c.respondidas),
        ("  data de edição igual à da criação", c.editada_na_criacao),
        ("  data de edição igual à da resposta", c.editada_na_resposta),
        ("  outra data de edição", c.editada_em_outra_data),
    ):
        print(f"  {rotulo}: {numero}")


def horarios(opcoes, relogio: Relogio) -> int:
    """Sempre com o Google de verdade, como o conferir. Lê e, com --ensaio, só pede a conferência: nada daqui grava."""
    valores = config.valores_de(opcoes.env)
    config.exigir(valores, config.DO_GOOGLE)
    google = Google(*(valores[nome] for nome in config.DO_GOOGLE), relogio)
    hoje = relogio.agora().astimezone(ZoneInfo(config.FUSO)).date()
    perfis = {perfil.chave: perfil for perfil in config.ler_perfis(config.PERFIS) if perfil.nome}
    lidos, falhas = {}, {}
    for chave, perfil in perfis.items():
        print(f"{perfil.nome}: lendo os horários no Google...", flush=True)
        try:
            lidos[chave] = google.horarios(perfil)
        except Falha as falha:
            falhas[chave] = str(falha)
            print(f"  Não consegui ler: {falha}.")
            continue
        print("\n".join(f"  {linha}" for linha in textos.resumo_do_perfil(lidos[chave], hoje)))
    if opcoes.ensaio is None:
        return 2 if falhas else 0
    print("\nMensagem que o bot mandaria:\n")
    nomes = {chave: perfil.nome for chave, perfil in perfis.items()}
    try:
        pedido = pedidos.entender(opcoes.ensaio, hoje)
    except pedidos.Recusa as recusa:
        print(textos.recusa(recusa))
        return 2 if falhas else 0
    if not isinstance(pedido, pedidos.Pedido):
        prontos = {pedidos.AJUDA: textos.AJUDA, pedidos.TUTORIAL: textos.TUTORIAL}
        print(prontos.get(pedido) or textos.datas(nomes, lidos, falhas, hoje))
        return 2 if falhas else 0
    texto, botoes = textos.pergunta(pedido, nomes, lidos, falhas)
    print("\n".join([texto, *(f"[{rotulo}]" for rotulo, _, _ in botoes)]))
    if not lidos:
        return 2
    print("\nEnsaio no Google, que confere o pedido e não muda nada:")
    for chave, antes in lidos.items():
        muda, motivo = planejar(pedido, antes)
        if not muda:
            print(f"  {nomes[chave]}: nada a mudar, {motivo}.")
            continue
        try:
            google.mudar_datas(perfis[chave], lista_inteira(antes, muda), ensaio=True)
            iguais = google.horarios(perfis[chave]).entradas == antes.entradas
        except Falha as falha:
            falhas[chave] = str(falha)
            print(f"  {nomes[chave]}: {falha}.")
            continue
        datas = len(set(antes.marcas) - set(muda)) + sum(marca is not None for marca in muda.values())
        print(f"  {nomes[chave]}: o Google aceitaria a lista, com {datas} data{'s' if datas != 1 else ''} marcada{'s' if datas != 1 else ''}. "
              + ("Conferi depois: o perfil continua como estava." if iguais else "Atenção: as datas do perfil mudaram durante o ensaio."))
    return 2 if falhas else 0


def saude(opcoes, relogio: Relogio) -> int:
    boa = saudavel(opcoes.dados, relogio.agora())
    print("saudável" if boa else "sem execução boa nas últimas 26 horas")
    return 0 if boa else 1


def principal(argumentos: list[str] | None = None, relogio: Relogio | None = None) -> int:
    leitor = argparse.ArgumentParser(prog="python -m avaliacoes", description=__doc__)
    comandos = leitor.add_subparsers(required=True, metavar="comando")
    for nome, funcao, ajuda in (
        ("rodar", rodar, "sobe o serviço e fica no ar"),
        ("quem-sou", quem_sou, "mostra o número do chat de quem mandou /start ao bot"),
        ("autorizar", autorizar, "pede no navegador o acesso ao Google e grava a chave no .env; só no PC"),
        ("conferir", conferir, "lê as avaliações no Google e mostra só os números, sem gravar nada"),
        ("horarios", horarios, "lê os horários dos perfis no Google; com --ensaio, testa um pedido sem mudar nada"),
        ("saude", saude, "confere se houve execução boa nas últimas 26 horas"),
    ):
        comando = comandos.add_parser(nome, help=ajuda)
        comando.set_defaults(funcao=funcao)
        if nome != "saude":
            comando.add_argument("--env", type=Path, default=config.ENV_DO_PC, help="arquivo .env")
        if nome == "horarios":
            comando.add_argument("--ensaio", metavar="PEDIDO", help='um pedido como o do Telegram, entre aspas: "fechar 02/02"')
        if nome in ("rodar", "saude"):
            comando.add_argument("--dados", type=Path, default=Path("/dados"), help="pasta do banco")
        if nome == "rodar":
            comando.add_argument("--saida", type=Path, default=Path("/saida"), help="pasta do arquivo do site")
            comando.add_argument("--rodada", type=int, choices=(1, 2), default=1,
                                 help="só no simulado: 2 traz uma avaliação nova, uma editada e uma apagada")
    opcoes = leitor.parse_args(argumentos)
    try:
        return opcoes.funcao(opcoes, relogio or Relogio())
    except Exception as erro:
        # Sem o rastro do erro na tela: ele pode trazer o endereço com o token.
        print(f"Erro: {resumo(erro)}.", file=sys.stderr)
        return 2 if isinstance(erro, Falha) else 1


if __name__ == "__main__":
    for tela in (sys.stdout, sys.stderr):
        tela.reconfigure(errors="replace")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker stop
    if os.name == "nt":
        signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C encerra na hora, sem esperar a consulta ao Telegram
    sys.exit(principal())
