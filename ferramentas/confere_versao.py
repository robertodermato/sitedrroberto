"""Confere a linha da versão no rodapé antes de cada envio ao GitHub.

Quem chama é o gancho .githooks/pre-push, que o git liga com:

    git config core.hooksPath .githooks

Compara a pasta site/ de cada commit enviado com a da origin/main. Se ela mudou, as duas
páginas têm de trazer a mesma versão, maior que a da origin/main, com a data de hoje.
Lê os commits, e não os arquivos abertos na pasta: o que vale é o que vai ser enviado.
"""

import re
import subprocess
import sys
from datetime import date

BASE = "refs/remotes/origin/main"
PAGINAS = ("site/index.html", "site/privacidade.html")
LINHA = re.compile(r'<p class="versao">Versão (\d+)\.(\d+), de (\d{2}/\d{2}/\d{4})</p>\s*</footer>')
SEM_LINHA = (1, 0)  # a versão 1.0 foi ao ar sem a linha


def git(*argumentos):
    return subprocess.run(["git", *argumentos], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def ler_linha(commit, pagina):
    """Devolve ((número, número), data), ou None se a página não existe ou não tem a linha."""
    arquivo = git("show", f"{commit}:{pagina}")
    achada = LINHA.search(arquivo.stdout.decode("utf-8", "replace")) if arquivo.returncode == 0 else None
    return ((int(achada[1]), int(achada[2])), achada[3]) if achada else None


def escrita(versao):
    return f"{versao[0]}.{versao[1]}"


def conferir(commit, hoje):
    """Devolve a lista do que está errado no commit. Lista vazia: pode enviar."""
    if git("rev-parse", "--verify", "--quiet", BASE).returncode != 0:
        return ["Não achei a origin/main nesta pasta. Rode git fetch origin e envie de novo."]
    mudou = git("diff", "--quiet", BASE, commit, "--", "site/").returncode
    if mudou == 0:
        return []
    if mudou != 1:
        return ["O git não conseguiu comparar site/ com a origin/main."]

    linhas = {pagina: ler_linha(commit, pagina) for pagina in PAGINAS}
    erros = [
        f'{pagina}: falta a linha "Versão X.Y, de DD/MM/AAAA" no fim do rodapé.'
        for pagina, linha in linhas.items() if linha is None
    ]
    if erros:
        return erros

    if len(set(linhas.values())) > 1:
        erros.append("As duas páginas têm linhas diferentes: " + "; ".join(
            f"{pagina} diz {escrita(versao)}, de {data}" for pagina, (versao, data) in linhas.items()) + ".")
    no_ar = max((linha[0] for linha in (ler_linha(BASE, p) for p in PAGINAS) if linha), default=SEM_LINHA)
    for pagina, (versao, data) in linhas.items():
        if versao <= no_ar:
            erros.append(f"{pagina}: site/ mudou, e a versão {escrita(versao)} não subiu. A da origin/main é a {escrita(no_ar)}.")
        if data != hoje:
            erros.append(f"{pagina}: a data é {data}, e hoje é {hoje}.")
    return erros


def main():
    sys.stderr.reconfigure(encoding="utf-8")
    hoje = date.today().strftime("%d/%m/%Y")
    # O git manda uma linha por branch: nome local, commit local, nome no GitHub, commit no GitHub.
    # Commit local só com zeros é branch apagada: não há página para conferir.
    commits = {campos[1] for campos in map(str.split, sys.stdin) if campos and campos[1].strip("0")}
    recusado = False
    for commit in sorted(commits):
        erros = conferir(commit, hoje)
        if erros:
            recusado = True
            print(f"Envio recusado, no commit {commit[:7]}:", *erros, sep="\n  - ", file=sys.stderr)
    return 1 if recusado else 0


if __name__ == "__main__":
    sys.exit(main())
