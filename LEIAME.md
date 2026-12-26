# Vento, praias e trilhas do Rosa · Chalés Caramelo do Rosa

Página para hóspedes, em português e espanhol, que diz quais praias o vento favorece agora,
com o tempo, a maré e as trilhas da região. É um app só: não tem link para nenhum outro.

**Nenhum telefone ou contato da casa entra no site**: ele é público. O `build.py` recusa gerar
a página se achar um.

## Como funciona

1. O GitHub roda o `build.py` várias vezes ao dia (o agendamento pede a cada 3 h; na prática
   roda cerca de 3 vezes por dia) e a cada alteração no repositório.
2. O script junta:
   - vento, temperatura, nuvens e chuva da **MET Norway** (api.met.no, licença CC BY 4.0);
   - rajadas do modelo **GFS da NOAA** (domínio público), lidas do espelho oficial na AWS;
   - maré da **tábua da Marinha do Brasil** para o Porto de Imbituba (`mare-imbituba.json`);
   - avisos da **Defesa Civil** (feed CAP da plataforma IDAP) para Garopaba e Imbituba;
   - nascer e pôr do sol calculados no próprio script.
3. O celular do hóspede escolhe o turno atual pela própria hora, então a página continua certa
   mesmo quando a atualização atrasa. Com mais de 12 h, aparece a data da previsão.
4. O gráfico mostra também os turnos que já passaram, com a previsão guardada em `horas.json`
   da versão anterior do site (é previsão, não medição).
5. A página fica guardada no celular e abre sem internet (os mapas precisam de sinal).

## Editar o conteúdo: `praias.json`

Edite direto no GitHub (ícone do lápis). Ao salvar, a página se atualiza em cerca de 1 minuto.
O campo `_leia`, no começo do arquivo, explica cada campo. O essencial:

- `notas`: 16 notas de vento por praia, na ordem N, NNE, NE, ENE, L, ESE, SE, SSE, S, SSO, SO,
  OSO, O, ONO, NO, NNO. 3 = vento não atrapalha · 2 = atrapalha pouco · 1 = atrapalha ·
  0 = melhor evitar. São estimativas pela orientação da costa e pelo relevo, não medições.
- `resumo`, `fatos`, `melhor`: textos com `pt` e `es`. Só entram fatos confirmados.
- `km`: distância de carro da casa até o acesso da praia, medida com rotas do OSRM sobre dados
  do OpenStreetMap (© colaboradores do OpenStreetMap, ODbL) em 24/12/2026.
- `so_trilha: true`: praia que só se alcança a pé; aparece com as trilhas.
- `vento_fraco_nos` (5), `vento_forte_nos` (20) e `rajada_forte_nos` (27, cerca de 50 km/h):
  limites do resumo e das faixas. Com rajada prevista acima do limite, as praias que não estão
  na melhor faixa descem uma faixa.
- `_fora_do_app`: lugares retirados, com o motivo. O build não os usa.

Se o arquivo quebrar, a página não se atualiza (a versão anterior continua no ar) e o registro
da execução no GitHub diz, em português, qual praia e qual campo corrigir.

## Manutenção

- **Maré**: `mare-imbituba.json` cobre dez/2026 a dez/2027. Renove com a tábua do ano seguinte
  antes de dezembro de 2027.
- **Rajadas**: a previsão do GFS ficou, em média, 8 km/h abaixo do medido no aeroporto de
  Florianópolis (teste com dados de 2025). Se o GFS falhar, a página segue só com o vento médio.
- **Baleias**: a observação embarcada está proibida por decisão judicial desde 2012; confira a
  cada temporada se continua assim.
- **Fonte**: `cormorant-600.woff2` é servida pelo próprio site (SIL Open Font License).
- O GitHub desliga agendamentos de repositórios sem atividade por 60 dias. O workflow tenta se
  reativar sozinho; se chegar um e-mail avisando que foi desativado, entre em **Actions** e
  clique em **Enable workflow**.
- Vigia (opcional): uma verificação gratuita em healthchecks.io com o endereço salvo no segredo
  `HC_URL` manda e-mail se a atualização parar.

## Testar no computador

```
python3 build.py        # gera _site/index.html
```
