# Site do Dr. Roberto Luís Rezende

Código do site robertodermatologista.com.br. São arquivos prontos, em HTML, CSS e JavaScript puros: não há nada para instalar nem compilar.

## Pastas

- `site/`: tudo o que é público, e só isto é publicado.
  - `index.html`: a página, com todos os textos.
  - `privacidade.html`: a política de privacidade. Se mudar o que o site ou o programa das avaliações guardam, mude o texto dela junto.
  - `en/index.html` e `en/privacy.html`: as mesmas duas páginas em inglês, com o mesmo CSS, script e fotos. Mudança no texto de uma língua entra na outra na mesma versão. Em inglês, a seção de avaliações mostra só a média, o total e os botões.
  - `css/site.css`: cores, letra e composição. As cores ficam no começo do arquivo.
  - `js/site.js`: menu do celular, tema claro e escuro, mapa, avisos de data especial e avaliações.
  - `fontes/`: a fonte Literata, de licença aberta (SIL OFL), com o texto da licença.
  - `img/`: as fotos já cortadas e reduzidas.
- `originais/`: as fotos no tamanho original. Não são publicadas.
- `servico/`: o programa que busca as avaliações no Google, pergunta no Telegram quais publicar e grava o arquivo que a página lê. Não é publicado.

## Ver o site no computador

No PowerShell:

```powershell
python -m http.server 8000 --bind 127.0.0.1 --directory E:\antigravity\sitedrroberto\site
```

Depois, abra http://127.0.0.1:8000 no navegador. Para encerrar, Ctrl+C. Assim, a seção de avaliações mostra só o texto e os dois botões do Google. Para ver os cartões, use o `servidor_de_teste.py`, explicado em "Serviço de avaliações".

## Versão no rodapé

A última linha do rodapé diz qual versão está no ar. Todo envio que muda `site/` sobe o número e põe a data do dia, iguais nas quatro páginas: "Versão 2.0, de 26/12/2026" em português e "Version 2.0, December 26, 2026" em inglês. Envio que só muda o resto não mexe nela.
Antes de cada `git push`, o gancho `.githooks/pre-push` roda o `ferramentas/confere_versao.py`, que compara `site/` com a `origin/main` e recusa o envio se a linha estiver errada. No envio à `redesenho`, ele compara também com a `origin/redesenho`: se `site/` mudou, o número tem de ser maior do que o que já está lá. No envio à `main`, a data pode ser de outro dia se o commit já está na `origin/redesenho`. Se uma página em português mudou e a par em inglês não, ele só avisa.
O gancho se liga uma vez em cada cópia do repositório, na raiz da pasta: `git config core.hooksPath .githooks`

## Avaliações

A página lê `/dados/avaliacoes.json`, no próprio endereço. Esse arquivo não fica no repositório: quem o grava é o serviço de avaliações. Na VPS, o servidor do site o entrega nesse endereço; no computador, quem faz isso é o `servidor_de_teste.py`. Se o arquivo não existir, tiver erro ou estiver com mais de 30 dias em `gerado_em`, a seção mostra só o texto e os dois botões do Google.

## Aviso de data especial

Vem do mesmo arquivo, na chave `horarios`, e aparece acima da tabela de horário nas duas páginas principais: "Fechado em 02/02.", por exemplo. Entra 15 dias antes, sai depois do último dia, pela data de Porto Alegre, e são no máximo três. As frases ficam no HTML de cada página, em `data-dia`, `data-periodo` e `data-horario`; o script só põe as datas e as horas. Para marcar uma data, use o bot, explicado em "Horários no Google": o site muda sozinho.

## Serviço de avaliações

Python 3.12 ou mais novo. Os comandos rodam dentro de `servico/`. Na primeira vez:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

- Testes, sem internet: `.venv\Scripts\python -m unittest`
- Ver o resultado no site com Google e Telegram falsos: `.venv\Scripts\python -m simulado.demonstracao` e, depois, `.venv\Scripts\python servidor_de_teste.py --saida .local\demonstracao\saida`
- Rodar: `.venv\Scripts\python -m avaliacoes rodar --dados .local\dados --saida .local\saida`, com o `.env` preenchido na raiz da pasta. Os nomes estão em `servico/.env.exemplo`.

### Autorizar o acesso ao Google

Feito uma vez, no computador, e de novo só se o Google recusar a chave. Antes, preencha `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET` no `.env`, salve e feche o arquivo.

```powershell
.venv\Scripts\python -m avaliacoes autorizar
```

O navegador abre na página do Google. Entre com a conta que administra o perfil e permita o acesso, em até 5 minutos. O programa grava a linha `GOOGLE_REFRESH_TOKEN` do `.env`, sem mexer nas outras, e mostra a conferência. Se algo der errado, o `.env` fica como estava, e a tela diz o motivo.

### Conferir as avaliações

```powershell
.venv\Scripts\python -m avaliacoes conferir
```

Lê todas as avaliações no Google e mostra só números: média, total, quantas têm texto, quantas têm resposta e outros. Não usa o Telegram e não grava nada.

### Horários no Google

O mesmo bot do Telegram fecha datas, encurta o horário e reabre, nos dois perfis. Roberto escreve o pedido, o bot mostra o que o Google tem hoje e só grava depois do toque no botão.

| Mensagem | O que faz |
|---|---|
| `/fechar 02/02` | fecha o dia |
| `/fechar 26/12 a 02/01` | fecha todos os dias do período |
| `/fechar 08/02 e 09/02` | fecha as datas da lista |
| `/fechar 31/12 às 12h` | abre no horário normal e fecha às 12h |
| `/horario 31/12 das 8h às 12h`, ou só `31/12 das 8h às 12h` | troca o horário do dia |
| `/abrir 02/02` | tira a marcação |
| `/datas` | mostra as datas marcadas no Google |
| `/ajuda` ou `/help` | mostra os exemplos |
| `/tutorial` | explica cada comando |

A barra é opcional. Também servem `fecha` e `feche`; `abre`, `abra`, `reabrir`, `reabre` e `reabra`; `mudar`, `muda`, `trocar` e `troca`, sozinhos ou antes de `horario`; e a hora sem o `h`, como `das 8 às 12`. Comando sem data recebe só o que falta. Palavra que o programa não conhece faz o pedido inteiro ser recusado. "Desfazer" vale por 7 dias. O bot também lembra os feriados de Porto Alegre, com até 10 dias de antecedência. As datas do perfil do Dr. Roberto vão para o site na chave `horarios` do `avaliacoes.json`.

O menu que aparece ao digitar a barra tem só `/ajuda`, `/tutorial` e `/datas`. O serviço o cadastra ao subir, só para a conversa de Roberto. Se o cadastro falhar, fica no registro, e o serviço sobe do mesmo jeito.

Para ver no computador o que o Google tem, sem o Telegram e sem gravar nada:

```powershell
.venv\Scripts\python -m avaliacoes horarios
.venv\Scripts\python -m avaliacoes horarios --ensaio "fechar 02/02"
```

Com `--ensaio`, o comando mostra a mensagem que o bot mandaria e pede ao Google que só confira o pedido. O perfil não muda.

O `autorizar`, o `conferir` e o `horarios` falam sempre com o Google de verdade, mesmo com `MODO=simulado`.

### Perfis

A lista fica em `servico/perfis.json`. O programa acha cada perfil pelo `place_id`, entre os que a conta autorizada administra. Os números da conta e do local não são escritos em lugar nenhum.

O `nome` é como o perfil aparece nas mensagens dos horários. Perfil sem `arquivo` fica fora das avaliações e do site: dele, só os horários.
