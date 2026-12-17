# Guia do Rosa · Chalés Caramelo do Rosa

Página para hóspedes, em português e espanhol, com três telas:

- **Hoje:** para onde ir com o vento previsto (manhã e tarde de hoje e amanhã). Em dia ruim
  para praia, sugere trilhas; com previsão de chuva, avisa para evitá-las. De julho a novembro
  aparece o aviso da temporada de baleias.
- **Praias:** todas as praias, ordenadas pela nota do vento de agora, com filtros
  (Sossegada, Com trilha, Vista para fotos, Com agito) e a ficha de cada uma.
- **Trilhas:** as trilhas com extensão, dificuldade e melhor horário.
- **Onde comer:** restaurantes, bares e cafés por região, com botão de mapa (lista `comer` no fim de `praias.json`).

Ela é gerada a cada 3 horas, sozinha e sem custo. Substitui o antigo "Guia de vento".

## Como funciona

1. A cada 3 horas, o GitHub roda o `build.py`.
2. O script busca a previsão da MET Norway para um ponto no Rosa, calcula a direção e a
   velocidade médias de cada período e aplica as notas de `praias.json`.
3. O resultado vai para uma página estática no GitHub Pages. O hóspede só abre a página.

## Instalação (uma vez, cerca de 10 minutos)

1. No GitHub, crie um repositório **público** (ex.: `rosa`). O Pages gratuito exige
   repositório público, e não há nada sigiloso nele.
2. Envie os arquivos desta pasta pela tela do repositório: **Add file → Upload files**.
   A pasta `.github` também precisa ir. Se o upload pelo navegador não pegar a pasta
   oculta, crie pelo botão **Add file → Create new file** um arquivo com o nome
   `.github/workflows/atualizar.yml` e cole o conteúdo dele.
3. Vá em **Settings → Pages → Build and deployment → Source** e escolha **GitHub Actions**.
4. Vá em **Actions → Atualizar guia do Rosa → Run workflow** para gerar a primeira versão.
5. O endereço fica assim: `https://SEU-USUARIO.github.io/rosa/`. Esse é o link do QR code.

Se o guia de vento já estiver publicado num repositório, basta trocar os arquivos dele por
estes (e apagar a `tabela.json`): o link e o QR code continuam os mesmos.

## Editar o conteúdo: `praias.json`

Edite direto no GitHub (ícone do lápis). Ao salvar, a página se atualiza em cerca de 1 minuto.

Cada praia tem:
- `notas`: 16 notas de vento, na ordem N, NNE, NE, ENE, L, ESE, SE, SSE, S, SSO, SO, OSO, O,
  ONO, NO, NNO. 3 = ótimo · 2 = bom · 1 = regular · 0 = ruim. `null` = ainda sem nota (a praia
  aparece na lista, mas não no quadro de vento). Vigia, Amores e Praia da Vila estão assim.
- `perfis`: uso interno, nunca aparece. S = sossegada, T = com trilha, F = vista para fotos,
  A = com agito. Liga a praia aos filtros.
- `resumo`, `fatos`, `melhor`, `dist`, `agua`: textos com `pt` e `es`. Só entram fatos
  confirmados. Praia sem `resumo` aparece como "Ficha em conferência".
- `trilhas`: ids das trilhas que saem dali. `mapa`: o texto buscado no botão "Como chegar".

As trilhas ficam no fim do arquivo, no mesmo formato.

Também ficam no arquivo:
- `vento_forte_nos` (20): acima disso, só as praias ótimas aparecem como opção.
- `vento_fraco_nos` (5): abaixo disso, a direção é ignorada e toda praia fica no mínimo "bom".

Dica: depois de editar, cole o conteúdo em https://jsonlint.com para conferir se não faltou
vírgula ou aspas. Se o arquivo quebrar, a página não se atualiza (a versão anterior continua no ar).

## Trocar o logo

Substitua o arquivo `logo.webp` por outro com o mesmo nome. O fundo creme da página é
`#f5eedd`; um logo com esse fundo ou com fundo transparente se encaixa sem emenda.

## Se algo parar

- A página avisa o hóspede quando a previsão tem mais de 8 horas.
- O GitHub desliga agendamentos de repositórios sem atividade por 60 dias. O workflow tenta
  se reativar sozinho, mas, se chegar um e-mail do GitHub avisando que ele foi desativado,
  basta entrar em **Actions** e clicar em **Enable workflow**.

## Testar no computador (opcional)

```
python3 build.py        # gera _site/index.html
```

## Manutenção
- **Onde comer**: revise a lista a cada temporada (restaurantes fecham e mudam de horário) e atualize `comer_revisado` em `praias.json` com o mês da revisão.
- **Praias só a pé**: `"so_trilha": true` tira a praia do "Vá para" quando a previsão é de chuva.
- **Baleias**: a observação embarcada está proibida por decisão judicial desde 2012; confira a cada temporada se continua assim.
- **Fonte**: `cormorant-600.woff2` é servida pelo próprio site (nenhum dado do hóspede vai para o Google Fonts). Licença SIL Open Font License.
- Notas internas (checagem de fontes, guia gastronômico original) ficam fora deste repositório.
- **WhatsApp** (opcional): para mostrar o link "Algo errado? Avise a casa", acrescente `"whatsapp": "55DDDNÚMERO"` em `praias.json`. Sem esse campo, o link não aparece. Atenção: o repositório é público e o número fica visível para qualquer pessoa.
- **Erros no praias.json**: antes de gerar a página, o build confere o arquivo. Se houver erro, a execução no GitHub fica vermelha, a página anterior continua no ar e o registro da execução diz em português qual praia e qual campo corrigir.
