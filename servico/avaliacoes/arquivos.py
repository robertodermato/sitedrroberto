"""Gravação que nunca deixa arquivo pela metade: grava ao lado e renomeia."""

import json
import os
from datetime import datetime
from pathlib import Path

from .comum import para_data


def gravar(caminho: Path, texto: str, provisorio: Path | None = None) -> None:
    provisorio = provisorio or caminho.with_name(f".{caminho.name}.novo")
    with open(provisorio, "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(texto)
        arquivo.flush()
        os.fsync(arquivo.fileno())
    os.replace(provisorio, caminho)


def ler(caminho: Path) -> str | None:
    try:
        return caminho.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


def data_do_site(caminho: Path) -> datetime | None:
    """O gerado_em do arquivo do site. None sem arquivo ou só com os horários; a data mais antiga se ele não serve."""
    texto = ler(caminho)
    if texto is None:
        return None
    try:
        dados = json.loads(texto)
        if "horarios" in dados and "gerado_em" not in dados:
            return None
        return para_data(dados["gerado_em"])
    except (ValueError, KeyError, TypeError):
        return para_data("1970-01-01T00:00:00Z")
