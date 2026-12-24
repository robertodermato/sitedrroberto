"""Os horários no Google pelo Telegram: pedido, confirmação, gravação, desfazer e lembrete de feriado.

Nada muda no Google antes do toque de Roberto, e a falha do Google vira mensagem: nunca trava o bot nem as avaliações.
"""

import sqlite3
from collections.abc import Callable
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from . import arquivos, feriados, mensagens, pedidos
from . import mensagens_horarios as textos
from .banco import Banco
from .banco_horarios import BancoHorarios, Linha, Mudanca
from .comum import Falha, Perfil, Relogio, resumo
from .google import FalhaGoogle, ler_entrada, lista_inteira
from .horarios import Horarios, Marca, marcas_de, planejar
from .registro import registro
from .telegram import FalhaTelegram, Telegram

PREFIXO = "horario:"  # começo do dado de todo botão daqui
VALIDADE_DO_PEDIDO = timedelta(hours=24)
VALIDADE_DO_DESFAZER = timedelta(days=7)
NOVA_TENTATIVA = timedelta(hours=1)
ESPERA_DO_GOOGLE = timedelta(hours=1)
LEITURAS = 3
ENTRE_LEITURAS = 5  # segundos
AVISAR_ANTES = 10  # dias
REPETIR_ANTES = 2
HORA_DO_LEMBRETE = 7  # quem reinicia de madrugada não acorda Roberto: a rodada das 7h manda


class Agenda:
    def __init__(self, perfis: dict[str, Perfil], google, telegram: Telegram, banco: Banco, dados: Path, relogio: Relogio,
                 fuso: tzinfo, simulado: bool, ao_ler: Callable[[str, Horarios], None]):
        self.perfis = {chave: perfil for chave, perfil in perfis.items() if perfil.nome}
        self.nomes = {chave: perfil.nome for chave, perfil in self.perfis.items()}
        self.google, self.telegram, self.banco = google, telegram, BancoHorarios(banco.conexao, simulado)
        self.dados, self.relogio, self.fuso, self.ao_ler = dados, relogio, fuso, ao_ler
        self.proxima_leitura: datetime | None = None
        self.para_lembrar: dict[str, Horarios] | None = None  # a leitura da rodada, até os lembretes saírem

    def pode_mudar_horario(self, de_quem, onde) -> bool:
        """Separada da conferência de quem aprova avaliação: um grupo pode entrar aqui sem ganhar a outra."""
        return de_quem == onde == self.telegram.chat

    @property
    def hoje(self) -> date:
        return self.relogio.agora().astimezone(self.fuso).date()

    def cadastrar_menu(self) -> None:
        """Uma vez, ao subir. O menu é um atalho: sem ele, tudo continua valendo, e a falha só vai para o registro."""
        try:
            self.telegram.cadastrar_menu(textos.MENU)
            registro.info("Menu do Telegram cadastrado.")
        except Exception as erro:
            registro.warning("Menu do Telegram não cadastrado: %s.", resumo(erro))

    # ---------- A cada volta do serviço ----------

    def ler_na_proxima_volta(self) -> None:
        if self.perfis:
            self.proxima_leitura = self.relogio.agora()

    def volta(self) -> None:
        self._protegido(self._volta, lambda motivo: self._avisar([motivo]))

    def _volta(self) -> None:
        self._vencer_prazos()
        if self.proxima_leitura and self.relogio.agora() >= self.proxima_leitura:
            # Marcada antes de ler: um defeito no meio não vira leitura sem parar.
            self.proxima_leitura = self.relogio.agora() + NOVA_TENTATIVA
            lidos, falhas = self._ler_todos()
            if falhas:
                self._avisar(falhas.values())
            else:
                self.proxima_leitura = None
                self.para_lembrar = lidos
                registro.info("Horários lidos: %d perfis.", len(lidos))
        if self.para_lembrar is not None:
            self._lembrar(self.para_lembrar)
            self.para_lembrar = None

    def _protegido(self, fazer: Callable[[], None], ao_falhar: Callable[[str], None]) -> None:
        """Defeito nos horários não para as avaliações. Telegram fora do ar e banco preso sobem: o serviço tenta de novo."""
        try:
            fazer()
        except sqlite3.OperationalError:
            raise
        except Exception as erro:
            if isinstance(erro, FalhaTelegram) and erro.codigo != 400:
                raise
            registro.error("Horários: %s.", resumo(erro))
            ao_falhar(resumo(erro))

    # ---------- Leitura ----------

    def _ler(self, chave: str) -> Horarios:
        lidos = self.google.horarios(self.perfis[chave])
        self.ao_ler(chave, lidos)
        return lidos

    def _ler_todos(self) -> tuple[dict[str, Horarios], dict[str, str]]:
        """O que cada perfil mostra e o motivo dos que não responderam."""
        lidos, falhas = {}, {}
        for chave in self.perfis:
            try:
                lidos[chave] = self._ler(chave)
            except Falha as falha:
                falhas[chave] = str(falha)
                registro.error("Leitura dos horários falhou: %s.", falha)
        return lidos, falhas

    # ---------- Mensagem de Roberto ----------

    def mensagem(self, texto: str) -> None:
        self._protegido(lambda: self._mensagem(texto), self._dizer_o_erro)

    def _mensagem(self, texto: str) -> None:
        try:
            pedido = pedidos.entender(texto, self.hoje)
        except pedidos.Recusa as recusa:
            self.telegram.enviar(textos.recusa(recusa))
            return
        if pedido == pedidos.AJUDA:
            self.telegram.enviar(textos.AJUDA)
        elif pedido == pedidos.TUTORIAL:
            self.telegram.enviar(textos.TUTORIAL)
        elif pedido == pedidos.DATAS:
            texto = textos.datas(self.nomes, *self._ler_todos(), self.hoje)
            self.telegram.enviar(textos.caber(texto, self.telegram.limite))
        else:
            self._perguntar(self.banco.pedido(self.banco.criar(pedido, self.relogio.agora())))

    def _perguntar(self, linha: Linha) -> None:
        texto, botoes = textos.pergunta(linha.pedido, self.nomes, *self._ler_todos())
        self._mostrar_texto(linha, texto, botoes)
        if not botoes:
            self.banco.mudar(linha.numero, situacao="sem_efeito")
        registro.info("Pedido de horário %d: %s.", linha.numero, "espera a confirmação" if botoes else "nada a mudar")

    def _mostrar_texto(self, linha: Linha, texto: str, botoes: list[textos.Botao] = ()) -> None:
        texto = textos.caber(texto, self.telegram.limite)
        teclas = [(rotulo, f"{PREFIXO}{acao}:{linha.numero}:{perfil}") for rotulo, acao, perfil in botoes]
        if linha.mensagem:
            self.telegram.editar(linha.mensagem, texto, teclas, um_por_linha=True)
        else:
            self.banco.mudar(linha.numero, mensagem=self.telegram.enviar(texto, teclas, um_por_linha=True))

    def _mostrar_resultado(self, numero: int) -> None:
        linha, mudancas = self.banco.pedido(numero), self.banco.mudancas(numero)
        self._mostrar_texto(linha, textos.resultado(linha, mudancas, self.nomes), textos.botoes_do_resultado(linha, mudancas))

    def _dizer_o_erro(self, motivo: str) -> None:
        self.telegram.enviar(textos.erro_no_programa(motivo))

    # ---------- Toque num botão ----------

    def toque(self, dado: str, mensagem: int, clique: str) -> None:
        self._protegido(lambda: self._toque(dado, mensagem, clique), self._dizer_o_erro)

    def _toque(self, dado: str, mensagem: int, clique: str) -> None:
        """O Telegram repete o toque se o serviço cair antes de o confirmar: cada ação continua de onde parou."""
        _, acao, numero, perfil = dado.split(":")
        linha = self.banco.pedido(int(numero))
        if not linha or linha.mensagem != mensagem or (perfil and perfil not in self.perfis):
            self.telegram.editar(mensagem, mensagens.VELHA)
            self.telegram.responder_clique(clique, mensagens.VELHA)
            return
        if self._venceu(linha):
            self.telegram.responder_clique(clique, textos.AVISO_VENCEU)
            self._vencer(linha)
            return
        if acao == "ler" and linha.situacao == "pergunta":
            self.telegram.responder_clique(clique, textos.AVISO_LENDO)
            self._perguntar(linha)
            return
        # O aviso vai antes de falar com o Google: o Telegram só o aceita nos primeiros segundos.
        self.telegram.responder_clique(clique, textos.AVISO_CANCELADO if acao == "cancelar" else textos.AVISO_MUDANDO)
        if acao == "cancelar" and linha.situacao == "pergunta":
            self.banco.mudar(linha.numero, situacao="cancelado")
            if linha.lembrete:
                self.banco.encerrar_lembretes(linha.pedido.datas)
        elif acao == "mudar" and linha.situacao in ("pergunta", "mudando"):
            self.banco.escolher(linha.numero, [perfil] if perfil else list(self.perfis))
            self.banco.mudar(linha.numero, situacao="mudando")
            self._mudar(linha)
        elif acao == "tentar" and linha.situacao == "feito":
            for m in self.banco.mudancas(linha.numero):
                if m.situacao == "falhou":
                    self.banco.mudar_perfil(linha.numero, m.perfil, "falta")
            self._mudar(linha)
        elif acao == "desfazer" and linha.situacao == "feito":
            self._desfazer(linha)
        if self.banco.pedido(linha.numero).situacao != "pergunta":
            self._mostrar_resultado(linha.numero)

    # ---------- Gravação ----------

    def _mudar(self, linha: Linha) -> None:
        for m in self.banco.mudancas(linha.numero):
            if m.situacao == "falta":
                self._em_cada_perfil(linha, m, "falhou", self._mudar_no_perfil)
        self.banco.mudar(linha.numero, situacao="feito", mudado_em=self.relogio.agora())
        if any(m.situacao in ("feito", "aceito") for m in self.banco.mudancas(linha.numero)):
            self.banco.encerrar_lembretes(linha.pedido.datas)

    def _em_cada_perfil(self, linha: Linha, m: Mudanca, se_falhar: str, fazer: Callable[[Linha, Mudanca], None]) -> None:
        """Um perfil que falha não impede o outro, e o motivo fica no banco para a mensagem."""
        try:
            fazer(linha, m)
        except sqlite3.Error:
            raise
        except Exception as erro:
            self.banco.mudar_perfil(linha.numero, m.perfil, se_falhar, resumo(erro))
            registro.error("Pedido de horário %d: %s.", linha.numero, resumo(erro))

    def _mudar_no_perfil(self, linha: Linha, m: Mudanca) -> None:
        datas = linha.pedido.datas
        lidos = self._ler(m.perfil)
        muda, _ = planejar(linha.pedido, lidos)
        antes = [entrada.crua for entrada in lidos.entradas if entrada.dia in datas]
        depois = m.depois or lidos.nas_datas(datas) | muda
        self._gravar(linha, m, lidos, lista_inteira(lidos, muda) if muda else None, depois, "feito", "aceito",
                     lambda: self.banco.guardar_antes(linha.numero, m.perfil, antes, depois))

    def _gravar(self, linha: Linha, m: Mudanca, lidos: Horarios, lista: list[dict] | None, esperado: dict[date, Marca | None],
                conferido: str, aceito: str, antes_de_gravar: Callable[[], None]) -> None:
        """Ensaia, guarda, grava a lista inteira e lê de novo. Sem lista, o Google já mostra o esperado."""
        perfil = self.perfis[m.perfil]
        if lista is not None:
            self._esperar_a_anterior(linha, m.perfil, lidos)
            self.google.mudar_datas(perfil, lista, ensaio=True)
        antes_de_gravar()
        novos, mostra = lidos, lista is None
        if lista is not None:
            falha = None
            try:
                self.google.mudar_datas(perfil, lista, ensaio=False)
            except Falha as erro:
                if isinstance(erro, FalhaGoogle) and erro.codigo < 500:
                    raise  # recusou: nada mudou
                falha = erro  # sem resposta, a mudança pode ter entrado: quem diz é a leitura
            novos, mostra = self._conferir(m.perfil, esperado)
            if falha and not mostra:
                raise falha
        if not mostra:
            self.banco.esperar(linha.numero, m.perfil, esperado)
        self.banco.mudar_perfil(linha.numero, m.perfil, conferido if mostra else aceito,
                                em_analise=bool(novos and novos.em_analise),
                                outras_mudaram=bool(novos and self._outras(novos, esperado) != self._outras(lidos, esperado)))
        registro.info("Pedido de horário %d: %s (%s).", linha.numero, conferido if mostra else aceito, m.perfil)

    def _esperar_a_anterior(self, linha: Linha, chave: str, lidos: Horarios) -> None:
        """A lista vai inteira: gravar enquanto o Google não mostra a mudança anterior apagaria a data dela."""
        for numero, m in self.banco.ainda_sem_aparecer(chave, self.relogio.agora() - ESPERA_DO_GOOGLE, linha.numero):
            if lidos.nas_datas(m.depois) != m.depois:
                raise Falha("o Google ainda não mostra a mudança anterior, e gravar agora poderia apagá-la")
            self.banco.mudar_perfil(numero, chave, "feito" if m.situacao == "aceito" else "desfeito")

    def _conferir(self, chave: str, esperado: dict[date, Marca | None]) -> tuple[Horarios | None, bool]:
        """Até três leituras, com 5 segundos entre elas, até o Google mostrar o esperado nas datas do pedido."""
        lidos = None
        for leitura in range(LEITURAS):
            if leitura:
                self.relogio.dormir(ENTRE_LEITURAS)
            try:
                lidos = self._ler(chave)
            except Falha:
                continue
            if lidos.nas_datas(esperado) == esperado:
                return lidos, True
        return lidos, False

    def _outras(self, lidos: Horarios, datas) -> dict[date, Marca]:
        """As datas que o pedido não toca. As que já passaram não contam: o Google pode tirá-las sozinho."""
        return {dia: marca for dia, marca in lidos.marcas.items() if dia not in datas and dia >= self.hoje}

    # ---------- Desfazer ----------

    def _desfazer(self, linha: Linha) -> None:
        por_desfazer, lidos = [m for m in self.banco.mudancas(linha.numero) if m.situacao in ("feito", "aceito", "desfazendo")], {}
        for m in por_desfazer:
            motivo = ""
            try:
                lidos[m.perfil] = self._ler(m.perfil)
            except Falha as falha:
                motivo = str(falha)
            self.banco.mudar_perfil(linha.numero, m.perfil, m.situacao, motivo)
        for m in por_desfazer:
            if m.perfil not in lidos:
                continue
            mostra, antes = lidos[m.perfil].nas_datas(m.depois), self._antes(m)
            if mostra == m.depois or (mostra == antes and m.situacao == "desfazendo"):
                continue
            if mostra == antes and m.situacao == "aceito":
                self.banco.mudar_perfil(linha.numero, m.perfil, "aceito", "o Google ainda não mostra a mudança")
                del lidos[m.perfil]
                continue
            # Uma data que mudou por outro caminho: não mexe em nenhuma, nem no outro perfil.
            self.banco.mudar(linha.numero, situacao="mudou")
            self.banco.esquecer_antes(linha.numero)
            return
        for m in por_desfazer:
            if m.perfil in lidos:
                self._em_cada_perfil(linha, m, "desfazendo", lambda li, mu: self._desfazer_no_perfil(li, mu, lidos[mu.perfil]))
        situacoes = {m.situacao for m in self.banco.mudancas(linha.numero)}
        if not situacoes & {"feito", "aceito", "desfazendo"}:
            self.banco.mudar(linha.numero, situacao="desfeito", mudado_em=self.relogio.agora())
            if "desfeito_aceito" not in situacoes:
                self.banco.esquecer_antes(linha.numero)

    @staticmethod
    def _antes(m: Mudanca) -> dict[date, Marca | None]:
        marcas = marcas_de(ler_entrada(crua) for crua in m.antes)
        return {dia: marcas.get(dia) for dia in m.depois}

    def _desfazer_no_perfil(self, linha: Linha, m: Mudanca, lidos: Horarios) -> None:
        antes = self._antes(m)
        ficam = [entrada.crua for entrada in lidos.entradas if entrada.dia not in antes]
        lista = None if lidos.nas_datas(antes) == antes else ficam + m.antes
        self._gravar(linha, m, lidos, lista, antes, "desfeito", "desfeito_aceito",
                     lambda: self.banco.mudar_perfil(linha.numero, m.perfil, "desfazendo"))

    # ---------- Prazos ----------

    def _vencer_prazos(self) -> None:
        self.banco.esquecer_antigos(self.relogio.agora() - VALIDADE_DO_DESFAZER)
        for linha in self.banco.abertos():
            if self._venceu(linha):
                self._vencer(linha)
            elif linha.situacao == "feito" and self._passou(linha.mudado_em, VALIDADE_DO_PEDIDO):
                falhou = [m for m in self.banco.mudancas(linha.numero) if m.situacao == "falhou"]
                for m in falhou:
                    self.banco.mudar_perfil(linha.numero, m.perfil, "desistiu", m.motivo)
                if falhou:
                    self._mostrar_resultado(linha.numero)

    def _passou(self, desde: datetime, prazo: timedelta) -> bool:
        return self.relogio.agora() - desde >= prazo

    def _venceu(self, linha: Linha) -> bool:
        if linha.situacao == "feito":
            return self._passou(linha.mudado_em, VALIDADE_DO_DESFAZER)
        if linha.lembrete:  # vale até o feriado passar, ou até o segundo aviso tomar o lugar dele
            return linha.situacao == "pergunta" and linha.pedido.datas[0] < self.hoje
        return linha.situacao == "pergunta" and self._passou(linha.criado_em, VALIDADE_DO_PEDIDO)

    def _vencer(self, linha: Linha) -> None:
        self.banco.mudar(linha.numero, situacao="antigo" if linha.situacao == "feito" else "vencido")
        self.banco.esquecer_antes(linha.numero)
        if linha.mensagem:
            self._mostrar_resultado(linha.numero)

    # ---------- Lembrete de feriado ----------

    def _lembrar(self, lidos: dict[str, Horarios]) -> None:
        agora = self.relogio.agora()
        if agora.astimezone(self.fuso).hour < HORA_DO_LEMBRETE:
            return
        for dia in feriados.proximos(self.hoje, AVISAR_ANTES):
            lembrete = self.banco.lembrete(dia)
            if lembrete and (lembrete.encerrado or lembrete.vezes > 1 or (dia - self.hoje).days > REPETIR_ANTES
                             or lembrete.enviado_em.astimezone(self.fuso).date() == self.hoje):
                continue
            abertos = {chave: self.nomes[chave] for chave, lido in lidos.items()
                       if lido.funcionando and lido.atende(dia) and dia not in lido.marcas}
            if not abertos:
                self.banco.encerrar_lembretes((dia,))
                continue
            for velha in self.banco.abertos():
                if velha.lembrete and velha.pedido.datas == (dia,) and velha.situacao == "pergunta":
                    self._mostrar_texto(velha, textos.LEMBRETE_TROCADO)
                    self.banco.mudar(velha.numero, situacao="trocado")
            numero = self.banco.criar(pedidos.Pedido(pedidos.FECHAR, (dia,)), agora, lembrete=True)
            self._mostrar_texto(self.banco.pedido(numero), *textos.lembrete(dia, abertos, lidos))
            self.banco.anotar_lembrete(dia, agora)
            registro.info("Lembrete de feriado enviado: %s.", dia.isoformat())

    # ---------- Aviso de falha ----------

    def _avisar(self, motivos) -> None:
        """Uma vez por dia, com texto próprio, mesmo que o contêiner reinicie."""
        anotacao = self.dados / "ultimo_aviso_horarios"
        try:
            if arquivos.ler(anotacao) == self.hoje.isoformat():
                return
            self.telegram.enviar(textos.falha_na_rodada(motivos))
            arquivos.gravar(anotacao, self.hoje.isoformat() + "\n")
        except (Falha, OSError) as erro:
            registro.error("Não consegui avisar no Telegram: %s.", resumo(erro))
