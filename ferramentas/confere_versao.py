"""Confere a linha da versão no rodapé antes de cada envio ao GitHub.

Quem chama é o gancho .githooks/pre-push, que o git liga com:

    git config core.hooksPath .githooks

Compara a pasta site/ de cada commit enviado com a da origin/main. Se ela mudou, as quatro
páginas têm de trazer a mesma versão, maior que a da origin/main, com a data de hoje.

No envio à redesenho, compara também com a da origin/redesenho: se site/ mudou, a versão tem de ser
maior do que a que já está lá, para Roberto ver na prévia que ela mudou.

A data de hoje só não é exigida em duas situações, em que ela já foi conferida antes:
- no envio à main de um commit que já está na origin/redesenho, porque Roberto o aprovou na prévia;
- no envio à redesenho que deixa site/ igual ao da origin/redesenho.

Se uma página em português mudou e a par dela em inglês não, avisa, sem recusar.
Lê os commits, e não os arquivos abertos na pasta: o que vale é o que vai ser enviado.
"""

import re
import subprocess
import sys
from datetime import date

MAIN = "refs/remotes/origin/main"
REDESENHO = "refs/remotes/origin/redesenho"
PARES = {  # português: inglês
    "site/index.html": "site/en/index.html",
    "site/privacidade.html": "site/en/privacy.html",
}
PAGINAS = (*PARES, *PARES.values())
MESES = ("January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December")
FIM = r"</p>\s*</footer>"  # a versão é a última linha do rodapé
PORTUGUES = re.compile(r'<p class="versao">Versão (\d+)\.(\d+), de (\d{2})/(\d{2})/(\d{4})' + FIM)
INGLES = re.compile(r'<p class="versao">Version (\d+)\.(\d+), (' + "|".join(MESES) + r") ([1-9]\d?), (\d{4})" + FIM)
SEM_LINHA = (1, 0)  # a versão 1.0 foi ao ar sem a linha


def git(*argumentos):
    return subprocess.run(["git", *argumentos], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def existe(ref):
    return git("rev-parse", "--verify", "--quiet", ref).returncode == 0


def ler(commit, pagina):
    """Devolve o texto da página no commit, ou "" se ela não existe nele."""
    arquivo = git("show", f"{commit}:{pagina}")
    return arquivo.stdout.decode("utf-8", "replace") if arquivo.returncode == 0 else ""


def linha_da_versao(texto, pagina):
    """Devolve ((número, número), data), ou None se a linha falta, está em outra língua ou tem data que não existe."""
    ingles = pagina in PARES.values()
    achada = (INGLES if ingles else PORTUGUES).search(texto)
    if not achada:
        return None
    if ingles:
        mes, dia, ano = MESES.index(achada[3]) + 1, int(achada[4]), int(achada[5])
    else:
        dia, mes, ano = int(achada[3]), int(achada[4]), int(achada[5])
    try:
        return (int(achada[1]), int(achada[2])), date(ano, mes, dia)
    except ValueError:
        return None


def maior_versao(textos):
    """A maior versão escrita nas páginas de um commit, dadas como {página: texto}."""
    linhas = filter(None, (linha_da_versao(texto, pagina) for pagina, texto in textos.items()))
    return max((versao for versao, _ in linhas), default=SEM_LINHA)


def sem_a_versao(texto):
    return re.sub(r'<p class="versao">.*?</p>', "", texto)


def escrita(versao):
    return f"{versao[0]}.{versao[1]}"


def por_extenso(dia):
    return dia.strftime("%d/%m/%Y")


def conferir(commit, destino, hoje):
    """Devolve (erros, avisos). Sem erros, pode enviar."""
    if not existe(MAIN):
        return ["Não achei a origin/main nesta pasta. Rode git fetch origin e envie de novo."], []
    mudou = git("diff", "--quiet", MAIN, commit, "--", "site/").returncode
    if mudou == 0:
        return [], []
    if mudou != 1:
        return ["O git não conseguiu comparar site/ com a origin/main."], []

    data_livre = False
    textos = {pagina: ler(commit, pagina) for pagina in PAGINAS}
    no_ar = {pagina: ler(MAIN, pagina) for pagina in PAGINAS}
    ja_enviadas = {"origin/main": no_ar}
    if existe(REDESENHO):
        if destino == "refs/heads/main":
            data_livre = git("merge-base", "--is-ancestor", commit, REDESENHO).returncode == 0
        elif destino == "refs/heads/redesenho":
            data_livre = git("diff", "--quiet", REDESENHO, commit, "--", "site/").returncode == 0
            if not data_livre:
                ja_enviadas["origin/redesenho"] = {pagina: ler(REDESENHO, pagina) for pagina in PAGINAS}

    def mudou_o_texto(pagina):
        return sem_a_versao(textos[pagina]) != sem_a_versao(no_ar[pagina])

    avisos = [
        f"{portugues} mudou, e {ingles} não. Veja se a mudança também vale em inglês."
        for portugues, ingles in PARES.items() if mudou_o_texto(portugues) and not mudou_o_texto(ingles)
    ]

    linhas = {pagina: linha_da_versao(texto, pagina) for pagina, texto in textos.items()}
    erros = [
        f'{pagina}: falta a linha "' + ("Version X.Y, December 26, 2026" if pagina in PARES.values() else "Versão X.Y, de DD/MM/AAAA")
        + '" no fim do rodapé, ou a data dela não existe.'
        for pagina, linha in linhas.items() if linha is None
    ]
    if erros:
        return erros, avisos

    if len(set(linhas.values())) > 1:
        erros.append("As páginas não têm a mesma versão e a mesma data: " + "; ".join(
            f"{pagina} diz {escrita(versao)}, de {por_extenso(data)}" for pagina, (versao, data) in linhas.items()) + ".")
    maior, onde = max((maior_versao(paginas), ramo) for ramo, paginas in ja_enviadas.items())
    for pagina, (versao, data) in linhas.items():
        if versao <= maior:
            erros.append(f"{pagina}: site/ mudou, e a versão {escrita(versao)} não subiu. A da {onde} é a {escrita(maior)}.")
        if data != hoje and not data_livre:
            erros.append(f"{pagina}: a data é {por_extenso(data)}, e hoje é {por_extenso(hoje)}.")
    return erros, avisos


def main():
    sys.stderr.reconfigure(encoding="utf-8")
    recusado = False
    # O git manda uma linha por branch: nome local, commit local, nome no GitHub, commit no GitHub.
    for _, commit, destino, _ in filter(None, map(str.split, sys.stdin)):
        if not commit.strip("0"):  # só zeros: branch apagada, sem página para conferir
            continue
        erros, avisos = conferir(commit, destino, date.today())
        nome = f"{commit[:7]} para {destino.replace('refs/heads/', '')}"
        if avisos:
            print(f"Aviso, no envio do {nome}:", *avisos, sep="\n  - ", file=sys.stderr)
        if erros:
            recusado = True
            print(f"Envio recusado, do {nome}:", *erros, sep="\n  - ", file=sys.stderr)
    return 1 if recusado else 0


if __name__ == "__main__":
    sys.exit(main())
