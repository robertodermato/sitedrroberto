"""Telegram falso, com os limites do verdadeiro: 4.096 caracteres, 64 bytes no botão, 48 horas para apagar e os do menu."""

import json
import re
from datetime import timedelta


class TelegramFalso:
    def __init__(self, relogio, token: str, chat: int):
        self.relogio, self.chat = relogio, chat
        self.endereco = f"https://api.telegram.org/bot{token}/"
        self.mensagens: dict[int, dict] = {}
        self.historico: list[tuple[str, int, str, list[str]]] = []
        self.avisos: list[str] = []
        self.menus: dict[str, list[tuple[str, str]]] = {}  # por escopo
        self.fila: list[dict] = []
        self.pedidos: list[tuple[str, dict]] = []
        self.fora_do_ar = False
        self.respostas_forcadas: list[tuple[int, dict]] = []
        self._numero = 100
        self._novidade = 1

    # ---------- O que Roberto faz ----------

    def tocar(self, numero: int, rotulo: str, de: int | None = None) -> None:
        dado = dict(self.mensagens[numero]["botoes"])[rotulo]
        self.tocar_dado(numero, dado, de)

    def tocar_dado(self, numero: int, dado: str, de: int | None = None) -> None:
        de = de or self.chat
        self._entra({"callback_query": {"id": f"c{self._novidade}", "from": {"id": de}, "data": dado,
                                        "message": {"message_id": numero, "chat": {"id": de}}}})

    def escrever(self, texto: str, de: int | None = None, nome: str = "Teste") -> None:
        de = de or self.chat
        self._entra({"message": {"message_id": 1, "text": texto, "from": {"id": de},
                                 "chat": {"id": de, "type": "private", "first_name": nome}}})

    def _entra(self, novidade: dict) -> None:
        self.fila.append({"update_id": self._novidade, **novidade})
        self._novidade += 1

    # ---------- O que o Telegram responde ----------

    def pedir(self, metodo, url, corpo=None, cabecalhos=None, espera=30):
        if self.fora_do_ar:
            raise OSError(f"não abriu {url}")  # como o erro de verdade, que traz o endereço com o token
        if self.respostas_forcadas:
            return self.respostas_forcadas.pop(0)
        if not url.startswith(self.endereco):
            return 404, {"ok": False, "description": "Not Found"}
        acao, dados = url.removeprefix(self.endereco), json.loads(corpo)
        self.pedidos.append((acao, dados))
        erro, resultado = getattr(self, f"_{acao}")(dados)
        if erro:
            return 400, {"ok": False, "error_code": 400, "description": f"Bad Request: {erro}"}
        return 200, {"ok": True, "result": resultado}

    def _confere(self, dados: dict):
        botoes = [(b["text"], b["callback_data"]) for fila in dados["reply_markup"]["inline_keyboard"] for b in fila]
        if not 1 <= len(dados["text"].encode("utf-16-le")) // 2 <= 4096:
            return "message is too long", botoes
        if any(not 1 <= len(dado.encode()) <= 64 for _, dado in botoes):
            return "BUTTON_DATA_INVALID", botoes
        return None, botoes

    def _sendMessage(self, dados):
        erro, botoes = self._confere(dados)
        if erro or dados["chat_id"] != self.chat:
            return erro or "chat not found", None
        self._numero += 1
        self.mensagens[self._numero] = {"texto": dados["text"], "botoes": botoes, "quando": self.relogio.agora()}
        self.historico.append(("enviou", self._numero, dados["text"], [b for b, _ in botoes]))
        return None, {"message_id": self._numero}

    def _editMessageText(self, dados):
        erro, botoes = self._confere(dados)
        mensagem = self.mensagens.get(dados["message_id"])
        if erro or not mensagem:
            return erro or "message to edit not found", None
        if (mensagem["texto"], mensagem["botoes"]) == (dados["text"], botoes):
            return "message is not modified", None
        mensagem.update(texto=dados["text"], botoes=botoes)
        self.historico.append(("editou", dados["message_id"], dados["text"], [b for b, _ in botoes]))
        return None, {"message_id": dados["message_id"]}

    def _deleteMessage(self, dados):
        mensagem = self.mensagens.get(dados["message_id"])
        if not mensagem or self.relogio.agora() - mensagem["quando"] > timedelta(hours=48):
            return "message can't be deleted", None
        del self.mensagens[dados["message_id"]]
        self.historico.append(("apagou", dados["message_id"], "", []))
        return None, True

    def _answerCallbackQuery(self, dados):
        self.avisos.append(dados["text"])
        return None, True

    def _setMyCommands(self, dados):
        comandos = [(c["command"], c["description"]) for c in dados["commands"]]
        if len(comandos) > 100 or not all(re.fullmatch("[a-z0-9_]{1,32}", nome) and 1 <= len(texto) <= 256 for nome, texto in comandos):
            return "BOT_COMMAND_INVALID", None
        escopo = dados.get("scope") or {"type": "default"}
        if escopo["type"] == "chat" and escopo["chat_id"] != self.chat:
            return "chat not found", None
        self.menus[escopo["type"]] = comandos
        return None, True

    def _getUpdates(self, dados):
        self.fila = [n for n in self.fila if n["update_id"] >= dados.get("offset", 0)]
        if not self.fila:
            self.relogio.dormir(dados["timeout"])
        return None, list(self.fila)
