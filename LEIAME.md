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
   - rajadas e risco de raios do modelo **GFS da NOAA** (domínio público), lidos do espelho oficial na AWS;
   - maré da **tábua da Marinha do Brasil** para o Porto de Imbituba (`mare-imbituba.json`);
   - avisos da **Defesa Civil** (feed CAP da plataforma IDAP) para Garopaba e Imbituba;
   - nascer e pôr do sol e da lua, e as fases da lua, calculados no próprio script (a lua confere
     com a biblioteca de astronomia PyEphem com diferença máxima de 1 minuto em um ano de datas).
3. O celular do hóspede escolhe o turno atual pela própria hora, então a página continua certa
   mesmo quando a atualização atrasa. Com mais de 12 h, aparece a data da previsão. Se o app ficou
   aberto, ao voltar a ele a tela é refeita com a hora certa e a previsão nova é buscada.
4. "Vento e tempo" mostra também o turno que já passou, com a previsão guardada em `horas.json`
   da versão anterior do site (é previsão, não medição).
5. A página fica guardada no celular e abre sem internet (os mapas precisam de sinal). Só o próprio
   guia é guardado: tela de login de Wi-Fi e página de erro não tomam o lugar dele. Com sinal fraco,
   o guia salvo abre depois de 3 s e se atualiza sozinho quando a previsão nova chegar.
6. O vento é avaliado hora a hora: vale o pior trecho de 2 horas seguidas do período, não a média.
7. Aviso da Defesa Civil de nível Severe ou Extreme tira o verde das praias nos períodos que ele alcança.
8. Um alerta com defeito é ignorado sem derrubar os outros. Previsão com menos de 18 das próximas 24
   horas não é publicada: a página anterior continua no ar.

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
- Limites do vento, em nós (1 nó = 1,85 km/h), sempre em ordem crescente:
  - `vento_fraco_nos` (5): abaixo disso, todas as praias servem.
  - `vento_brisa_nos` (10,5, cerca de 19 km/h): até aí, nenhuma praia vai para "Melhor evitar".
  - `vento_forte_nos` (20) e `rajada_forte_nos` (27, cerca de 50 km/h): acima de um dos dois é vento
    forte. Só as praias de nota 3 escapam de "Melhor evitar", na faixa "Mais abrigadas".
  - `vendaval_nos` (34, cerca de 63 km/h, força 8 na escala Beaufort): com média ou rajada acima
    disso, todas vão para "Melhor evitar".
- `elevacao` (nas trilhas): altura em metros ao longo do caminho, do começo (`de`) ao fim (`ate`),
  e `topo`, o ponto mais alto arredondado para a dezena. Traçado do OpenStreetMap (© colaboradores
  do OpenStreetMap, ODbL) sobre o relevo SRTM da NASA, conferido com o Copernicus GLO-30 em
  27/12/2026 (diferença média de 2 a 5 m). É aproximada. Todas usam a mesma escala vertical.
  Guardião do Sol e Farol estão como `_elevacao`, sem aparecer, até o caminho ser confirmado no local.
- `_fora_do_app`: lugares retirados, com o motivo. O build não os usa.

Se o arquivo quebrar, a página não se atualiza (a versão anterior continua no ar) e o registro
da execução no GitHub diz, em português, qual praia e qual campo corrigir.

## Manutenção

- **Maré**: `mare-imbituba.json` cobre dez/2026 a dez/2027. Renove com a tábua do ano seguinte
  antes de dezembro de 2027.
- **Rajadas**: a previsão do GFS ficou, em média, 8 km/h abaixo do medido no aeroporto de
  Florianópolis (teste com dados de 2025). Se o GFS falhar, a página segue só com o vento médio.
- **Raios**: a MET Norway não prevê raios aqui. O aviso usa a energia para tempestade (CAPE) do GFS,
  a partir de 700 J/kg entre 12h e 21h (`CAPE_RAIOS` no `build.py`). Teste com 167 dias de 2025 no
  aeroporto de Florianópolis: pegou 22 dos 23 dias com trovoada nesse horário, e cerca de metade dos
  avisos não teve trovoada lá. Não cobre a madrugada nem a manhã.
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
