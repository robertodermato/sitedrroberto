# Site do Dr. Roberto Luís Rezende

Código do site robertodermatologista.com.br. São arquivos prontos, em HTML, CSS e JavaScript puros: não há nada para instalar nem compilar.

## Pastas

- `site/`: tudo o que é público, e só isto é publicado.
  - `index.html`: a página, com todos os textos.
  - `css/site.css`: cores, letra e composição. As cores ficam no começo do arquivo.
  - `js/site.js`: menu do celular, tema claro e escuro, avaliações e mapa.
  - `dados/avaliacoes.json`: as avaliações que aparecem na página. Hoje são de demonstração.
  - `fontes/`: a fonte Literata, de licença aberta (SIL OFL), com o texto da licença.
  - `img/`: as fotos já cortadas e reduzidas.
- `originais/`: as fotos no tamanho original. Não são publicadas.

## Ver o site no computador

No PowerShell:

```powershell
python -m http.server 8000 --bind 127.0.0.1 --directory E:\antigravity\sitedrroberto\site
```

Depois, abra http://127.0.0.1:8000 no navegador. Para encerrar, Ctrl+C.

## Avaliações

A página lê `site/dados/avaliacoes.json`. Se o arquivo não existir, tiver erro ou estiver com mais de 30 dias em `gerado_em`, a seção mostra só o texto e os dois botões do Google.
