"""Tudo o que fala com o Telegram. Limites conferidos na documentação da Bot API 10.5, em 22/12/2026."""

import json
from collections.abc import Iterable
from http.client import HTTPException

from . import rede
from .comum import Falha, Relogio

LIMITE_DO_TEXTO = 4096
LIMITE_DO_BOTAO = 64  # em bytes
MARCA_DO_SIMULADO = "SIMULADO"


class FalhaTelegram(Falha):
    def __init__(self, motivo: str, codigo: int = 0):
        super().__init__(motivo)
        self.codigo = codigo


def tamanho(texto: str) -> int:
    """Conta como o Telegram no pior caso: emoji vale 2."""
    return len(texto.encode("utf-16-le")) // 2


class Telegram:
    def __init__(self, token: str, chat: int | None, relogio: Relogio, simulado: bool = False, pedir=rede.pedir):
        self._endereco = f"https://api.telegram.org/bot{token}/"
        self.chat, self.relogio, self._pedir = chat, relogio, pedir
        self._marca = f"{MARCA_DO_SIMULADO}\n" if simulado else ""
        self._proxima = None
        self.limite = LIMITE_DO_TEXTO - tamanho(self._marca)

    def enviar(self, texto: str, botoes: list[tuple[str, str]] = (), um_por_linha: bool = False) -> int:
        resposta = self._chamar("sendMessage", self._mensagem(texto, botoes, um_por_linha))
        self.relogio.dormir(1)  # o Telegram pede no máximo uma mensagem por segundo na mesma conversa
        return resposta["message_id"]

    def editar(self, numero: int, texto: str, botoes: list[tuple[str, str]] = (), um_por_linha: bool = False) -> None:
        """Troca o texto e os botões. Mensagem que Roberto apagou, ou que já está assim, conta como feita."""
        self._chamar("editMessageText", {"message_id": numero, **self._mensagem(texto, botoes, um_por_linha)}, aceita_400=True)

    def apagar(self, numero: int) -> bool:
        """O Telegram só deixa apagar nas primeiras 48 horas."""
        return self._chamar("deleteMessage", {"chat_id": self.chat, "message_id": numero}, aceita_400=True) is True

    def responder_clique(self, clique: str, texto: str) -> None:
        aviso = self._marca.replace("\n", ": ") + texto
        self._chamar("answerCallbackQuery", {"callback_query_id": clique, "text": aviso}, aceita_400=True)

    def cadastrar_menu(self, comandos: Iterable[tuple[str, str]]) -> None:
        """O menu da barra, com o nome sem ela. Só na conversa de Roberto: quem mais abrir o bot não o vê."""
        self._chamar("setMyCommands", {"commands": [{"command": nome, "description": texto} for nome, texto in comandos],
                                       "scope": {"type": "chat", "chat_id": self.chat}})

    def novidades(self, espera: int) -> list[dict]:
        pedido = {"timeout": espera, "allowed_updates": ["message", "callback_query"]}
        if self._proxima is not None:
            pedido["offset"] = self._proxima
        return self._chamar("getUpdates", pedido, espera=espera + 15)

    def confirmar(self, novidade: dict) -> None:
        """Só depois disto o Telegram deixa de repetir a novidade."""
        self._proxima = novidade["update_id"] + 1

    def _mensagem(self, texto: str, botoes, um_por_linha: bool) -> dict:
        teclas = [{"text": t, "callback_data": d} for t, d in botoes]
        return {
            "chat_id": self.chat,
            "text": self._marca + texto,  # sem parse_mode: sinais de HTML chegam como texto
            "link_preview_options": {"is_disabled": True},
            "reply_markup": {"inline_keyboard": [[tecla] for tecla in teclas] if um_por_linha else [teclas] if teclas else []},
        }

    def _chamar(self, metodo: str, dados: dict, espera: float = 30, aceita_400: bool = False):
        corpo = json.dumps(dados).encode()
        for tentativa in range(3):
            try:
                codigo, resposta = self._pedir(
                    "POST", self._endereco + metodo, corpo, {"Content-Type": "application/json"}, espera
                )
            except (OSError, HTTPException):
                raise FalhaTelegram(f"o Telegram não respondeu ({metodo})") from None
            if resposta.get("ok"):
                return resposta["result"]
            pausa = (resposta.get("parameters") or {}).get("retry_after")
            if codigo == 429 and pausa and tentativa < 2:
                self.relogio.dormir(min(pausa, 120))
                continue
            break
        if codigo == 400 and aceita_400:
            return None
        if codigo == 401 or codigo == 404:
            raise FalhaTelegram("o Telegram recusou o TELEGRAM_BOT_TOKEN", codigo)
        if codigo == 409:
            raise FalhaTelegram("há outra cópia do serviço usando o mesmo bot", codigo)
        if metodo == "sendMessage" and codigo in (400, 403):
            raise FalhaTelegram("o Telegram não entregou a mensagem: confira o TELEGRAM_CHAT_ID e mande /start ao bot", codigo)
        raise FalhaTelegram(f"o Telegram recusou {metodo} (código {codigo})", codigo)
