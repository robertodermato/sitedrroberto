"""As regras do serviço: quando coletar, o que mandar a Roberto, o que vai para o site e quando apagar."""

import json
import sqlite3
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

from . import arquivos, horarios, mensagens
from .agenda import PREFIXO as DOS_HORARIOS
from .agenda import Agenda
from .banco import Banco, Linha
from .comum import Avaliacao, Coleta, Falha, Perfil, Relogio, para_data, para_texto, resumo
from .registro import registro
from .telegram import FalhaTelegram, Telegram

HORA_DA_COLETA = 7
NA_PRIMEIRA_RODADA = 20
NO_SITE = 6
PRAZO_DO_GOOGLE = timedelta(days=30)
PRAZO_NO_TELEGRAM = timedelta(days=25)
# Texto reenviado vive até 25 dias no Telegram: com coleta de até 4 dias, não passa dos 30 do Google.
COLETA_RECENTE = timedelta(days=4)
VALIDADE_DO_SINAL = timedelta(hours=26)
NOVA_TENTATIVA = timedelta(hours=1)
ESCUTA = 50  # segundos de cada consulta ao Telegram


def proximas_7h(agora: datetime, fuso: tzinfo) -> datetime:
    local = agora.astimezone(fuso)
    alvo = local.replace(hour=HORA_DA_COLETA, minute=0, second=0, microsecond=0)
    if alvo <= local:
        alvo += timedelta(days=1)
    return alvo.astimezone(agora.tzinfo)


def saudavel(dados: Path, agora: datetime) -> bool:
    """Conferência de saúde do contêiner: a última execução boa tem menos de 26 horas?"""
    texto = arquivos.ler(dados / "ultima_execucao")
    return bool(texto) and agora - para_data(texto) <= VALIDADE_DO_SINAL


class Servico:
    def __init__(self, perfis: list[Perfil], google, telegram: Telegram, banco: Banco, dados: Path, saida: Path,
                 relogio: Relogio, fuso: tzinfo, simulado: bool = False):
        self.google, self.telegram, self.banco = google, telegram, banco
        self.dados, self.saida, self.relogio, self.fuso = dados, saida, relogio, fuso
        # O simulado tem as próprias linhas no banco: assim, a primeira rodada de verdade continua sendo a primeira.
        todos = {("simulado-" if simulado else "") + p.chave: p for p in perfis}
        # Perfil sem arquivo não tem avaliação aqui: só os horários.
        self.perfis = {chave: p for chave, p in todos.items() if p.arquivo}
        self.agenda = Agenda(todos, google, telegram, banco, dados, relogio, fuso, simulado, self._horarios_lidos)
        self.horarios: dict[str, list[dict]] = {}  # o que vai para o site, da última leitura
        self.coletas: dict[str, Coleta] = {}
        self.proxima_coleta = relogio.agora()
        self.falta_sinal = False
        self.pausa = 5

    # ---------- Laço ----------

    def rodar(self) -> None:
        registro.info("Serviço no ar.")
        self.agenda.cadastrar_menu()
        while True:
            self.passo()

    def passo(self) -> None:
        try:
            if self.relogio.agora() >= self.proxima_coleta:
                self._rodada()
            self._apagar_vencidas()
            self._acertar_telegram()
            self.agenda.volta()
            self._ouvir()
            if self.falta_sinal:
                arquivos.gravar(self.dados / "ultima_execucao", para_texto(self.relogio.agora()) + "\n")
                self.falta_sinal = False
                registro.info("Execução boa registrada.")
            self.pausa = 5
        except Exception as erro:
            registro.error("Falha: %s.", resumo(erro))
            if not isinstance(erro, FalhaTelegram):
                self._avisar(resumo(erro))
            self.relogio.dormir(self.pausa)
            self.pausa = min(self.pausa * 2, 300)

    # ---------- Coleta ----------

    def _rodada(self) -> None:
        self.agenda.ler_na_proxima_volta()
        falhas = []
        for chave, perfil in self.perfis.items():
            try:
                self._coletar(chave, perfil)
            except Exception as erro:
                falhas.append(resumo(erro))
                registro.error("Coleta falhou: %s.", resumo(erro))
        agora = self.relogio.agora()
        self.proxima_coleta = proximas_7h(agora, self.fuso)
        self.falta_sinal = not falhas
        if falhas:
            self.proxima_coleta = min(self.proxima_coleta, agora + NOVA_TENTATIVA)
            self._apagar_vencidas()
            self._avisar("; ".join(falhas))

    def _coletar(self, chave: str, perfil: Perfil) -> None:
        coleta = self.google.coletar(perfil)
        self._comparar(chave, coleta)
        self.coletas[chave] = coleta
        self._publicar(chave)
        registro.info("Coleta feita: %d avaliações lidas.", len(coleta.avaliacoes))

    def _comparar(self, chave: str, coleta: Coleta) -> None:
        """Anota no banco o que é novo, o que foi editado e o que sumiu. O Telegram é acertado depois."""
        com_texto = sorted((a for a in coleta.avaliacoes.values() if a.texto), key=lambda a: a.editada_em, reverse=True)
        conhecidas = self.banco.do_perfil(chave)
        primeira_rodada = not conhecidas
        with self.banco.tudo_ou_nada():
            for posicao, avaliacao in enumerate(com_texto):
                linha = conhecidas.pop(avaliacao.id, None)
                if linha is None:
                    antiga = primeira_rodada and posicao >= NA_PRIMEIRA_RODADA
                    self.banco.criar(chave, avaliacao.id, "antiga" if antiga else "pendente", avaliacao.editada_em)
                elif avaliacao.editada_em > linha.editada_em or linha.decisao == "apagada":
                    self.banco.mudar(linha.numero, decisao="pendente", editada_em=avaliacao.editada_em,
                                     decidida_em=None, enviada_em=None)
            for linha in conhecidas.values():
                if linha.decisao not in ("antiga", "apagada"):
                    self.banco.mudar(linha.numero, decisao="apagada")

    # ---------- Site ----------

    def _publicar(self, chave: str) -> set[str]:
        """Grava o arquivo do site e devolve os identificadores das avaliações que ficaram nele."""
        coleta = self.coletas[chave]
        perfil = self.perfis[chave]
        aprovadas = [coleta.avaliacoes[linha.id_google] for linha in self.banco.do_perfil(chave).values()
                     if linha.decisao == "publicada" and linha.id_google in coleta.avaliacoes]
        aprovadas.sort(key=lambda a: a.editada_em, reverse=True)
        no_site = aprovadas[:NO_SITE]
        dados = {
            # Data da coleta, e não da gravação: é dela que contam os 30 dias do Google.
            "gerado_em": para_texto(coleta.quando),
            "media": coleta.media,
            "total": coleta.total,
            "avaliacoes": [
                {
                    "autor": a.autor,
                    "nota": a.nota,
                    "texto": a.texto,
                    "data": a.editada_em.astimezone(self.fuso).date().isoformat(),
                    "link": perfil.link,
                }
                for a in no_site
            ],
        }
        self._gravar_site(chave, dados)
        return {a.id for a in no_site}

    def _gravar_site(self, chave: str, avaliacoes: dict) -> None:
        """As avaliações e os horários vão no mesmo arquivo, e uma parte não depende da outra."""
        avisos = self.horarios.get(chave)
        if avisos is None:  # ainda sem leitura desde que o serviço subiu: valem os que já estão no site
            avisos = self._arquivo_do_site(chave).get("horarios")
        dados = avaliacoes | ({} if avisos is None else {"horarios": avisos})
        arquivo = self.saida / self.perfis[chave].arquivo
        try:
            if avaliacoes or avisos:
                arquivos.gravar(arquivo, json.dumps(dados, ensure_ascii=False, indent=2) + "\n")
            else:
                arquivo.unlink(missing_ok=True)
        except OSError as erro:
            raise Falha(f"não consegui gravar o arquivo do site ({type(erro).__name__})") from None

    def _arquivo_do_site(self, chave: str) -> dict:
        try:
            dados = json.loads(arquivos.ler(self.saida / self.perfis[chave].arquivo) or "{}")
        except ValueError:
            dados = {}
        return dados if isinstance(dados, dict) else {}

    def _horarios_lidos(self, chave: str, lidos: horarios.Horarios) -> None:
        """A cada leitura no Google, o arquivo é refeito com as avaliações que já estavam nele."""
        if chave not in self.perfis:
            return
        self.horarios[chave] = horarios.para_o_site(lidos, self.relogio.agora().astimezone(self.fuso).date())
        try:
            if chave in self.coletas:
                self._publicar(chave)
            else:
                self._gravar_site(chave, {n: v for n, v in self._arquivo_do_site(chave).items() if n != "horarios"})
        except Falha as falha:
            # O pedido de horário segue: o arquivo se refaz na leitura seguinte.
            registro.error("Horários fora do site: %s.", falha)
            self._avisar(str(falha))

    def _apagar_vencidas(self) -> None:
        for chave in self.perfis:
            quando = self._ultima(chave)
            if quando and self.relogio.agora() - quando >= PRAZO_DO_GOOGLE:
                self.coletas.pop(chave, None)
                self._gravar_site(chave, {})
                registro.warning("30 dias sem coleta: o conteúdo saiu do site.")

    def _ultima(self, chave: str) -> datetime | None:
        """Data da coleta que está no site, mesmo depois de reiniciar sem o Google."""
        if chave in self.coletas:
            return self.coletas[chave].quando
        return arquivos.data_do_site(self.saida / self.perfis[chave].arquivo)

    # ---------- Telegram ----------

    def _acertar_telegram(self) -> None:
        """Faz o que o banco diz que falta. Se cair no meio, a volta seguinte continua daqui."""
        vencidas = self.relogio.agora() - PRAZO_NO_TELEGRAM
        for chave in self.perfis:
            linhas = sorted(self.banco.do_perfil(chave).values(), key=lambda li: li.editada_em)
            for linha in linhas:
                if linha.decisao == "apagada" and linha.mensagens:
                    self._esvaziar(linha, mensagens.saiu_do_google(linha.editada_em, self.fuso))
                    self.banco.mudar(linha.numero, mensagens=(), enviada_em=None)
                elif linha.decisao == "pendente" and not linha.enviada_em:
                    avaliacao = self._recente(linha)
                    if avaliacao:
                        self._enviar(linha, avaliacao)
                elif linha.enviada_em and linha.enviada_em <= vencidas:
                    self._limpar_no_prazo(linha)

    def _enviar(self, linha: Linha, avaliacao: Avaliacao) -> None:
        self._esvaziar(linha, mensagens.SUBSTITUIDA)
        self.banco.mudar(linha.numero, mensagens=())
        partes = mensagens.avaliacao(avaliacao, self.fuso, self.telegram.limite)
        botoes = [(mensagens.PUBLICAR, f"publicar:{linha.numero}"), (mensagens.NAO_PUBLICAR, f"recusar:{linha.numero}")]
        numeros = []
        for parte in partes:
            numeros.append(self.telegram.enviar(parte, botoes if parte is partes[-1] else ()))
            self.banco.mudar(linha.numero, mensagens=numeros)
        self.banco.mudar(linha.numero, enviada_em=self.relogio.agora())
        registro.info("Avaliação %d enviada para aprovação.", linha.numero)

    def _limpar_no_prazo(self, linha: Linha) -> None:
        if linha.decisao == "pendente":
            self._esvaziar(linha, mensagens.sem_decisao(linha.editada_em, self.fuso),
                           [(mensagens.VER, f"ver:{linha.numero}")])
            self.banco.mudar(linha.numero, decisao="sem_resposta", enviada_em=None)
        else:
            self._mostrar_decisao(linha, None)
            self.banco.mudar(linha.numero, enviada_em=None)
        registro.info("Avaliação %d: 25 dias, conteúdo tirado do Telegram.", linha.numero)

    def _mostrar_decisao(self, linha: Linha, avaliacao: Avaliacao | None) -> None:
        publicada = linha.decisao == "publicada"
        quem = avaliacao.autor if avaliacao else mensagens.sem_nome(linha.editada_em, self.fuso)
        botao = (mensagens.TIRAR, f"recusar:{linha.numero}") if publicada else (mensagens.PUBLICAR, f"publicar:{linha.numero}")
        self._esvaziar(linha, mensagens.decidida(quem, publicada), [botao])

    def _esvaziar(self, linha: Linha, texto: str, botoes: list[tuple[str, str]] = ()) -> None:
        """Troca o texto da última mensagem e apaga as outras; a que o Telegram não apagar perde o texto."""
        if not linha.mensagens:
            return
        *outras, ultima = linha.mensagens
        for numero in outras:
            if not self.telegram.apagar(numero):
                self.telegram.editar(numero, mensagens.TEXTO_APAGADO)
        self.telegram.editar(ultima, texto, botoes)

    def _recente(self, linha: Linha) -> Avaliacao | None:
        coleta = self.coletas.get(linha.perfil)
        if coleta is None or self.relogio.agora() - coleta.quando > COLETA_RECENTE:
            return None
        return coleta.avaliacoes.get(linha.id_google)

    def _ouvir(self) -> None:
        falta = (self.proxima_coleta - self.relogio.agora()).total_seconds()
        espera = 0 if self.falta_sinal else int(max(1, min(ESCUTA, falta)))
        for novidade in self.telegram.novidades(espera):
            try:
                self._atender(novidade)
            except (Falha, OSError, sqlite3.Error):
                raise  # sem confirmar: o Telegram repete o toque, e o serviço tenta de novo
            except Exception as erro:
                registro.error("Toque ignorado: %s.", resumo(erro))
            self.telegram.confirmar(novidade)

    def _atender(self, novidade: dict) -> None:
        clique = novidade.get("callback_query")
        mensagem = clique.get("message") if clique else novidade.get("message")
        de_quem, onde = ((clique or mensagem or {}).get("from") or {}).get("id"), ((mensagem or {}).get("chat") or {}).get("id")
        # Toda mensagem escrita é dos horários: as avaliações só têm botões.
        dos_horarios = not clique or (clique.get("data") or "").startswith(DOS_HORARIOS)
        if not (self.agenda.pode_mudar_horario if dos_horarios else self._pode_aprovar)(de_quem, onde):
            registro.warning("Contato de outra pessoa ignorado.")
            return
        if dos_horarios:
            if clique:
                self.agenda.toque(clique["data"], mensagem["message_id"], clique["id"])
            else:
                self.agenda.mensagem(mensagem.get("text") or "")
            return
        acao, _, numero = (clique.get("data") or "").partition(":")
        linha = self.banco.por_numero(int(numero)) if numero.isdecimal() else None
        if not linha or not self._vale(linha, mensagem["message_id"]):
            self.telegram.editar(mensagem["message_id"], mensagens.VELHA)
            self.telegram.responder_clique(clique["id"], mensagens.VELHA)
        elif acao == "ver":
            self._ver_de_novo(linha, clique["id"])
        elif acao in ("publicar", "recusar"):
            self._decidir(linha, "publicada" if acao == "publicar" else "recusada", clique["id"])

    def _pode_aprovar(self, de_quem, onde) -> bool:
        return de_quem == onde == self.telegram.chat

    def _vale(self, linha: Linha, mensagem: int) -> bool:
        """Botão de mensagem trocada não vale: seria decidir sobre um texto que mudou ou que não existe mais."""
        por_enviar = linha.decisao == "pendente" and not linha.enviada_em
        return (linha.perfil in self.perfis and mensagem in linha.mensagens
                and linha.decisao not in ("antiga", "apagada") and not por_enviar)

    def _ver_de_novo(self, linha: Linha, clique: str) -> None:
        avaliacao = self._recente(linha)
        if not avaliacao:
            self.telegram.responder_clique(clique, mensagens.AVISO_SEM_TEXTO)
            return
        self.telegram.responder_clique(clique, mensagens.VER)
        self.banco.mudar(linha.numero, decisao="pendente", enviada_em=None)
        self._enviar(linha, avaliacao)

    def _decidir(self, linha: Linha, decisao: str, clique: str) -> None:
        self.banco.mudar(linha.numero, decisao=decisao, decidida_em=self.relogio.agora())
        linha = self.banco.por_numero(linha.numero)
        if linha.perfil in self.coletas:
            no_site = self._publicar(linha.perfil)
            if decisao == "recusada":
                aviso = mensagens.AVISO_FORA
            else:
                aviso = mensagens.AVISO_PUBLICADA if linha.id_google in no_site else mensagens.AVISO_SO_SEIS
        elif decisao == "publicada":
            aviso = mensagens.AVISO_DEPOIS
        else:
            # Reiniciou e o Google não respondeu: sem saber qual cartão é qual, saem todas as avaliações.
            self._gravar_site(linha.perfil, {})
            aviso = mensagens.AVISO_FORA
        # Depois do 25º dia, o nome não volta.
        coleta = self.coletas.get(linha.perfil)
        avaliacao = coleta.avaliacoes.get(linha.id_google) if coleta and linha.enviada_em else None
        self._mostrar_decisao(linha, avaliacao)
        if not avaliacao:
            self.banco.mudar(linha.numero, enviada_em=None)
        self.telegram.responder_clique(clique, aviso)
        registro.info("Avaliação %d: decisão guardada (%s).", linha.numero, decisao)

    def _avisar(self, motivo: str) -> None:
        """Avisa Roberto da falha, uma vez por dia, mesmo que o contêiner reinicie."""
        hoje = self.relogio.agora().astimezone(self.fuso).date().isoformat()
        anotacao = self.dados / "ultimo_aviso"
        try:
            if arquivos.ler(anotacao) == hoje:
                return
            datas = [d for d in map(self._ultima, self.perfis) if d]
            ultima = min(datas) if datas else None
            self.telegram.enviar(mensagens.falha(motivo, ultima, ultima and ultima + PRAZO_DO_GOOGLE, self.fuso))
            arquivos.gravar(anotacao, hoje + "\n")
        except (Falha, OSError) as erro:
            registro.error("Não consegui avisar no Telegram: %s.", resumo(erro))
