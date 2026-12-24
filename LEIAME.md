# Guia do Rosa · Chalés Caramelo do Rosa

Página para hóspedes, em português e espanhol, com cinco abas:

- **Hoje:** as melhores praias para o vento do turno atual (até 3), com distância e acesso, a
  linha "Amanhã cedo", o tempo do dia e o quadro de vento de todas as praias. Em dia ruim para
  praia, sugere trilhas fáceis; com chuva, avisa para evitá-las. De julho a novembro aparece a
  linha das baleias; a época do ano (ex.: safra da tainha) aparece no mês certo.
- **Praias:** lista fixa de norte a sul (ou mapa esquemático), filtros (Sossegada, Com trilha,
  Vista para fotos, Com agito) e a ficha de cada praia.
- **Trilhas:** dificuldade, extensão e melhor horário; ficha com o começo da trilha no mapa.
- **Comer:** restaurantes, bares e cafés em 8 grupos, com preço em reais por pessoa.
- **Casa:** números de emergência e informações sobre o guia. **Nenhum telefone ou contato
  da casa entra no site**: ele é público. O `build.py` recusa gerar a página se achar um.

## Como funciona

1. O GitHub roda o `build.py` várias vezes ao dia (o agendamento pede a cada 3 h; na prática o
   GitHub roda cerca de 3 vezes por dia).
2. O script busca a previsão completa da MET Norway (com rajadas), avalia manhã e tarde de hoje
   até depois de amanhã e grava tudo na página.
3. O celular do hóspede escolhe o turno atual e escreve "hoje"/"amanhã" pela própria data, então
   a página continua certa mesmo quando a atualização atrasa. Com mais de 12 h aparece "Previsão
   das HH:MM"; com mais de 24 h as recomendações somem e a tela aponta para a lista de praias.
4. A página fica guardada no celular e abre sem internet (os mapas precisam de sinal).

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
- `rajada_forte_nos` (30): com rajadas acima disso, as praias que não são ótimas perdem um nível.
- `grupos`: os filtros do Comer; cada grupo junta seções de `secoes`.
- Praias aparecem na ordem do arquivo (de norte a sul). `dif`: 1 fácil, 2 médio, 3 só a pé.
  `tipo: "lagoa"` mostra o selo Lagoa e tira a lagoa das recomendações de praia.
- Trilhas: `nivel` 1 fácil, 2 média, 3 difícil.
- `vento_fraco_nos` (5): abaixo disso, a direção é ignorada e toda praia fica no mínimo "bom".

Dica: depois de editar, cole o conteúdo em https://jsonlint.com para conferir se não faltou
vírgula ou aspas. Se o arquivo quebrar, a página não se atualiza (a versão anterior continua no ar).

## Trocar o logo

Substitua o arquivo `logo.webp` por outro com o mesmo nome. O fundo creme da página é
`#f5eedd`; um logo com esse fundo ou com fundo transparente se encaixa sem emenda.

## Se algo parar

- A página avisa o hóspede quando a previsão tem mais de 12 horas e esconde as recomendações
  depois de 24 horas.
- Vigia (opcional): crie uma verificação gratuita em healthchecks.io (período 3 h, tolerância
  12 h), copie o endereço de ping e salve-o em **Settings → Secrets and variables → Actions**
  com o nome `HC_URL`. Se a atualização parar, chega um e-mail.
- O GitHub desliga agendamentos de repositórios sem atividade por 60 dias. O workflow tenta
  se reativar sozinho, mas, se chegar um e-mail do GitHub avisando que ele foi desativado,
  basta entrar em **Actions** e clicar em **Enable workflow**.

## Testar no computador (opcional)

```
python3 build.py        # gera _site/index.html
```

## Manutenção
- **Onde comer**: revise a lista a cada temporada (restaurantes fecham e mudam de horário) e atualize `comer_revisado` em `praias.json` com o mês da revisão.
- **Praias só a pé**: `"so_trilha": true` tira a praia das recomendações quando a previsão é de chuva.
- **Imagens**: `icone-192.png`, `icone-512.png` (ícone da tela inicial) e `previa.png` (imagem do link no WhatsApp) saem do logo.
- **Baleias**: a observação embarcada está proibida por decisão judicial desde 2012; confira a cada temporada se continua assim.
- **Fonte**: `cormorant-600.woff2` é servida pelo próprio site (nenhum dado do hóspede vai para o Google Fonts). Licença SIL Open Font License.
- Notas internas (checagem de fontes, guia gastronômico original) ficam fora deste repositório.
- **Erros no praias.json**: antes de gerar a página, o build confere o arquivo. Se houver erro, a execução no GitHub fica vermelha, a página anterior continua no ar e o registro da execução diz em português qual praia e qual campo corrigir.
