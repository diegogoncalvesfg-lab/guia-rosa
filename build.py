#!/usr/bin/env python3
"""Guia do Rosa: busca a previsão (MET Norway), aplica as notas de vento de praias.json
e gera _site/index.html com as telas Hoje, Praias, Trilhas e as fichas.

Uso:
  python3 build.py                    # busca a previsão online
  python3 build.py --input met.json   # usa uma previsão salva (teste)
Só usa a biblioteca padrão do Python.
"""
import argparse, html, json, math, os, re, shutil, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
FUSO = timezone(timedelta(hours=-3))  # Brasília, sem horário de verão
PERIODOS = [("manha", 6, 12), ("tarde", 12, 18)]
KN = 1.94384  # m/s -> nós

ROTULO = {  # nota -> (classe, pt, es)
    3: ("otimo", "Ótimo", "Excelente"),
    2: ("bom", "Bom", "Bueno"),
    1: ("regular", "Regular", "Regular"),
    0: ("ruim", "Evite", "Evitar"),
}
# direção simplificada (8 pontos) em linguagem leiga, por setor de 16
NOME_DIR = [  # (pt, es)
    ("norte", "norte"), ("norte", "norte"), ("nordeste", "noreste"), ("leste", "este"),
    ("leste", "este"), ("leste", "este"), ("sudeste", "sureste"), ("sul", "sur"),
    ("sul", "sur"), ("sul", "sur"), ("sudoeste", "suroeste"), ("oeste", "oeste"),
    ("oeste", "oeste"), ("oeste", "oeste"), ("noroeste", "noroeste"), ("norte", "norte"),
]
DIAS_PT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
DIAS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def t(pt, es):
    return f'<span data-l="pt">{pt}</span><span data-l="es">{es}</span>'


# ---------------------------------------------------------------- dados

def validar(tab):
    """Confere o praias.json antes de gerar a página e explica, em português, o que corrigir."""
    erros = []
    n_dir = len(tab.get("direcoes", [])) or 16
    ids = set()
    for i, p in enumerate(tab.get("praias", [])):
        nome = p.get("nome") or p.get("id") or f"praia nº {i + 1}"
        if not p.get("id"):
            erros.append(f"{nome}: falta o campo 'id'.")
        elif p["id"] in ids:
            erros.append(f"{nome}: o id '{p['id']}' está repetido.")
        ids.add(p.get("id"))
        if not p.get("nome"):
            erros.append(f"{nome}: falta o campo 'nome'.")
        notas = p.get("notas")
        if notas is not None:
            if not isinstance(notas, list) or len(notas) != n_dir:
                qtd = len(notas) if isinstance(notas, list) else "nenhuma lista"
                erros.append(f"{nome}: 'notas' precisa de {n_dir} números (um por direção), e tem {qtd}.")
            else:
                for j, n in enumerate(notas):
                    if type(n) is not int or not 0 <= n <= 3:
                        erros.append(f"{nome}: a nota da direção {tab['direcoes'][j] if 'direcoes' in tab else j + 1} "
                                     f"é {json.dumps(n, ensure_ascii=False)}; use um número de 0 a 3, sem aspas.")
        km = p.get("km")
        if km is not None and (isinstance(km, bool) or not isinstance(km, (int, float))):
            erros.append(f"{nome}: 'km' precisa ser um número, sem aspas (ex.: 3.8).")
        for tr in p.get("trilhas", []) or []:
            if tr not in {t_["id"] for t_ in tab.get("trilhas", [])}:
                erros.append(f"{nome}: a trilha '{tr}' não existe na lista de trilhas.")
    if not any(p.get("notas") for p in tab.get("praias", [])):
        erros.append("Nenhuma praia tem 'notas' de vento.")
    secoes = {s[0] for s in tab.get("secoes", [])}
    for c in tab.get("comer", []):
        nome = c.get("nome") or c.get("id") or "?"
        if c.get("preco") not in (None, 1, 2, 3):
            erros.append(f"Onde comer, {nome}: 'preco' precisa ser 1, 2, 3 ou null (sem preço).")
        if secoes and c.get("secao") not in secoes:
            erros.append(f"Onde comer, {nome}: a seção '{c.get('secao')}' não existe em 'secoes'.")
    if erros:
        sys.exit("praias.json tem erros; a página NÃO foi atualizada:\n- " + "\n- ".join(erros))


def buscar_previsao(lat, lon, tentativas=3):
    repo = os.environ.get("GITHUB_REPOSITORY", "local")
    ua = f"guia-rosa/1.0 github.com/{repo}"
    url = ("https://api.met.no/weatherapi/locationforecast/2.0/compact?"
           + urllib.parse.urlencode({"lat": lat, "lon": lon}))
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    for i in range(tentativas):  # falhas passageiras da MET Norway: tenta de novo antes de desistir
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            if i == tentativas - 1:
                raise
            print(f"previsão falhou ({e}); nova tentativa em {60 * (i + 1)} s", file=sys.stderr)
            time.sleep(60 * (i + 1))


def resumir_periodos(met, agora):
    """Manhã/tarde de hoje e amanhã (só os que ainda não acabaram)."""
    horas = []
    for p in met["properties"]["timeseries"]:
        tm = datetime.fromisoformat(p["time"].replace("Z", "+00:00")).astimezone(FUSO)
        det = p["data"]["instant"]["details"]
        if "wind_speed" not in det or "wind_from_direction" not in det:
            continue
        chuva = p["data"].get("next_1_hours", {}).get("details", {}).get("precipitation_amount")
        horas.append({"tm": tm, "v": det["wind_speed"], "g": det["wind_from_direction"],
                      "temp": det.get("air_temperature"), "nuvem": det.get("cloud_area_fraction"),
                      "chuva": chuva})

    blocos = []
    for d in range(2):
        dia = (agora + timedelta(days=d)).date()
        for nome, h0, h1 in PERIODOS:
            ini = datetime(dia.year, dia.month, dia.day, h0, tzinfo=FUSO)
            fim = datetime(dia.year, dia.month, dia.day, h1, tzinfo=FUSO)
            if fim <= agora:
                continue
            sel = [h for h in horas if h["tm"].date() == dia and h0 <= h["tm"].hour < h1]
            if not sel:
                continue
            u = sum(h["v"] * math.sin(math.radians(h["g"])) for h in sel)
            w = sum(h["v"] * math.cos(math.radians(h["g"])) for h in sel)
            temps = [h["temp"] for h in sel if h["temp"] is not None]
            nuvens = [h["nuvem"] for h in sel if h["nuvem"] is not None]
            chuvas = [h["chuva"] for h in sel if h["chuva"] is not None]
            blocos.append({
                "dia": d, "data": dia, "periodo": nome, "agora": ini <= agora < fim, "ini": ini, "fim": fim,
                "graus": (math.degrees(math.atan2(u, w)) + 360) % 360,
                "nos": sum(h["v"] for h in sel) / len(sel) * KN,
                "temp": max(temps) if temps else None,
                "nuvem": sum(nuvens) / len(nuvens) if nuvens else None,
                "chuva": sum(chuvas) if chuvas else 0.0,
            })
    return blocos


def avaliar(b, tab):
    """Devolve setor (0-15) e a nota de cada praia, com as regras de vento fraco/forte."""
    setor = int((b["graus"] + 11.25) // 22.5) % 16
    notas = []
    for p in tab["praias"]:
        if not p.get("notas"):
            notas.append(None)
            continue
        n = p["notas"][setor]
        if b["nos"] < tab["vento_fraco_nos"]:
            n = max(n, 2)               # vento fraco: direção pouco importa
        elif b["nos"] > tab["vento_forte_nos"] and n < 3:
            n = 0                       # vento forte: só as ótimas
        notas.append(n)
    return setor, notas


# ---------------------------------------------------------------- ícones

GUARDA_SOL = {  # em pé (ótimo/bom), inclinado (regular), virado pelo vento (evite)
    "em_pe": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11a9 7 0 0 1 18 0z" fill="currentColor"/><path d="M12 11v10M9 21h6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "inclinado": '<svg viewBox="0 0 24 24" aria-hidden="true"><g transform="rotate(-38 12 14)"><path d="M3 11a9 7 0 0 1 18 0z" fill="currentColor"/><path d="M12 11v10" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></g><path d="M7 21h10" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "virado": '<svg viewBox="0 0 24 24" aria-hidden="true"><g transform="translate(6 0) rotate(-30 12 21)"><path d="M2 4Q4.5 6.5 7 4.5Q9.5 6.8 12 4.5Q14.5 6.8 17 4.5Q19.5 6.5 22 4L12 12Z" fill="currentColor"/><path d="M12 12v9" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></g><path d="M13.5 21h9" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
}
_S = 'stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"'
TEMPO = {
    "sol": f'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="#f2a900"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1" stroke="#f2a900" stroke-width="2" stroke-linecap="round"/></svg>',
    "parcial": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="9" r="4" fill="#f2a900"/><path d="M8 20h9a4 4 0 0 0 0-8 5 5 0 0 0-9.6 1.5A3.3 3.3 0 0 0 8 20z" fill="#9aa7b4"/></svg>',
    "nublado": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 19h10a4.5 4.5 0 0 0 .3-9A6 6 0 0 0 5.8 12 3.5 3.5 0 0 0 7 19z" fill="#8a97a5"/></svg>',
    "chuva": f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 14h10a4 4 0 0 0 .3-8A5.5 5.5 0 0 0 6 8 3 3 0 0 0 7 14z" fill="#7d8a98"/><path d="M8 17l-1 3M12 17l-1 3M16 17l-1 3" stroke="#2f7fd1" stroke-width="2" stroke-linecap="round"/></svg>',
}


def por_do_sol(dia, lat, lon):
    """Hora local do pôr do sol (algoritmo da NOAA, precisão de ~1 min)."""
    n = dia.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1 + 0.5)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(dec))
                                - math.tan(la) * math.tan(dec)))
    minutos_utc = 720 - 4 * (lon - ha) - eqt
    utc = datetime(dia.year, dia.month, dia.day, tzinfo=timezone.utc) + timedelta(minutes=minutos_utc)
    return utc.astimezone(FUSO)


def icone_tempo(b):
    if b["chuva"] >= 1.0:
        return TEMPO["chuva"], t("chuva", "lluvia")
    nuvem = b["nuvem"] if b["nuvem"] is not None else 50
    if nuvem < 30:
        return TEMPO["sol"], t("sol", "sol")
    if nuvem < 75:
        return TEMPO["parcial"], t("sol e nuvens", "sol y nubes")
    return TEMPO["nublado"], t("nublado", "nublado")


DIAS_SEMANA = [("seg", "lun"), ("ter", "mar"), ("qua", "mié"), ("qui", "jue"), ("sex", "vie"), ("sáb", "sáb"), ("dom", "dom")]
TURNOS = [("Manhã", "Mañana", 6, 12), ("Tarde", "Tarde", 12, 18), ("Noite", "Noche", 18, 24)]


def horas_tempo(met):
    """Temperatura, nuvens e chuva de cada horário da previsão (de hora em hora e, mais adiante, de 6 em 6 h)."""
    horas = []
    for p in met["properties"]["timeseries"]:
        det = p["data"]["instant"]["details"]
        if det.get("air_temperature") is None:
            continue
        prox1 = p["data"].get("next_1_hours", {}).get("details", {})
        prox6 = p["data"].get("next_6_hours", {}).get("details", {})
        chuva = prox1.get("precipitation_amount")
        passo = 1
        if chuva is None:
            chuva, passo = prox6.get("precipitation_amount"), 6
        horas.append({"tm": datetime.fromisoformat(p["time"].replace("Z", "+00:00")).astimezone(FUSO),
                      "temp": det["air_temperature"], "nuvem": det.get("cloud_area_fraction"),
                      "chuva": chuva or 0.0, "passo": passo})
    return horas


def juntar(sel):
    """Resumo de um conjunto de horários: mín, máx, nuvens médias e chuva total (mm)."""
    temps = [h["temp"] for h in sel]
    nuvens = [h["nuvem"] for h in sel if h["nuvem"] is not None]
    chuva, fim = 0.0, None
    for h in sorted(sel, key=lambda h: h["tm"]):
        if fim is None or h["tm"] >= fim:  # não conta duas vezes um bloco de 6 h
            chuva += h["chuva"]
            fim = h["tm"] + timedelta(hours=h["passo"])
    return {"min": min(temps), "max": max(temps), "chuva": chuva,
            "nuvem": sum(nuvens) / len(nuvens) if nuvens else None}


def texto_chuva(mm, curto=False):
    if mm < 0.5:
        return t("sem chuva", "sin lluvia")
    rot = t("chuva fraca", "lluvia débil") if mm < 5 else t("chuva", "lluvia")
    return rot if curto else f"{rot} ({mm:.0f} mm)"


def render_tempo(horas, dia_base, agora, tab):
    """Linha discreta do tempo no topo da tela Hoje; tocando, abre turnos e próximos dias."""
    sol = por_do_sol(dia_base, tab["ponto"]["lat"], tab["ponto"]["lon"])
    do_dia = [h for h in horas if h["tm"].date() == dia_base and h["tm"] >= agora - timedelta(minutes=59)]
    if not do_dia:
        return ""
    r = juntar(do_dia)
    icone = icone_tempo(r)[0]
    if dia_base == agora.date():
        atual = min(do_dia, key=lambda h: abs(h["tm"] - agora))
        abre = f'<b>{atual["temp"]:.0f}°</b> · ' + t("máx", "máx") + f' {r["max"]:.0f}°'
    else:
        abre = t("Amanhã", "Mañana") + f' <b>{r["min"]:.0f}°–{r["max"]:.0f}°</b>'
    linha = (f'{icone}<span>{abre} · {texto_chuva(r["chuva"], curto=True)} · '
             + '<i class="nw">' + t("pôr do sol", "puesta de sol") + f' <b>{sol:%H:%M}</b></i></span>')

    turnos = []
    for pt, es, h0, h1 in TURNOS:
        sel = [h for h in do_dia if h0 <= h["tm"].hour < h1]
        if sel:
            x = juntar(sel)
            turnos.append(f'<li>{icone_tempo(x)[0]}<span>{t(pt, es)}</span><b>{x["max"]:.0f}°</b><small>{texto_chuva(x["chuva"])}</small></li>')
    dias = []
    for d in range(1, 4):
        dia = dia_base + timedelta(days=d)
        sel = [h for h in horas if h["tm"].date() == dia]
        if len(sel) >= 3:
            x = juntar(sel)
            ds = DIAS_SEMANA[dia.weekday()]
            dias.append(f'<li>{icone_tempo(x)[0]}<span>{t(*ds)} {dia.day:02d}/{dia.month:02d}</span>'
                        f'<b>{x["min"]:.0f}°–{x["max"]:.0f}°</b><small>{texto_chuva(x["chuva"])}</small></li>')
    detalhe = ""
    if turnos:
        detalhe += '<ul class="turnos">' + "".join(turnos) + '</ul>'
    if dias:
        detalhe += '<p class="clima-tit">' + t("Próximos dias", "Próximos días") + '</p><ul class="turnos">' + "".join(dias) + '</ul>'
    return f'<details class="clima"><summary>{linha}</summary>{detalhe}</details>'


def icone_nota(n):
    return GUARDA_SOL["em_pe" if n >= 2 else ("inclinado" if n == 1 else "virado")]


def intensidade(nos, tab):
    if nos < tab["vento_fraco_nos"] + 5:
        return t("fraco", "suave")
    if nos <= tab["vento_forte_nos"]:
        return t("moderado", "moderado")
    return t("forte", "fuerte")


def url_mapa(p):
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote_plus(p["mapa"])


def nome_periodo(b, curto=False):
    dia_pt, dia_es = (("Hoje", "Hoy"), ("Amanhã", "Mañana"))[b["dia"]]
    if b["periodo"] == "manha":
        per_pt, per_es = ("manhã", "mañana") if curto else ("de manhã", "a la mañana")
    else:
        per_pt, per_es = ("tarde", "tarde") if curto else ("à tarde", "a la tarde")
    return dia_pt, dia_es, per_pt, per_es


# ---------------------------------------------------------------- página

def render_destaque(b, tab, notas, setor, tempo="", extra=""):
    dia_pt, dia_es, per_pt, per_es = nome_periodo(b)
    if b["agora"]:
        quando = t(f"Agora · {dia_pt.lower()} {per_pt}", f"Ahora · {dia_es.lower()} {per_es}")
    else:
        quando = t(f"Próximo: {dia_pt.lower()} {per_pt}", f"Próximo: {dia_es.lower()} {per_es}")
    dpt, des = NOME_DIR[setor]
    kmh = b["nos"] * 1.852
    vento = (t("Vento", "Viento") + f' <b>{t(dpt, des)}</b>, '
             f'{intensidade(b["nos"], tab)} ({kmh:.0f} km/h)')

    chove = b["chuva"] >= 1.0
    # com chuva, praias que só se alcançam por trilha saem da recomendação
    cand = [(n, p) for n, p in zip(notas, tab["praias"])
            if n is not None and not (chove and p.get("so_trilha"))]
    if not cand:  # com chuva, se só sobrarem praias de trilha, mostra a melhor mesmo assim
        cand = [(n, p) for n, p in zip(notas, tab["praias"]) if n is not None]
    melhor = max(n for n, _ in cand)
    escolhidas = sorted((p for n, p in cand if n == melhor),
                        key=lambda p: p.get("km") if p.get("km") is not None else 99)  # mais perto primeiro
    if melhor >= 2:
        chamada = t("Vá para:", "Andá a:")
    else:
        chamada = t("Dia difícil com esse vento. As menos ruins:",
                    "Día difícil con este viento. Las menos malas:")
    def resumo(p):
        r = p.get("resumo")
        return f'<small>{t(html.escape(r["pt"]), html.escape(r["es"]))}</small>' if r else ""
    botoes = "".join(
        f'<a class="destino {ROTULO[melhor][0]}" href="#{html.escape(p["id"])}">'
        f'{icone_nota(melhor)}<span>{html.escape(p["nome"])}{resumo(p)}</span><i>›</i></a>' for p in escolhidas)
    if melhor < 2 and b["chuva"] < 1.0:
        botoes += ('<p class="chamada outra">' + t("Ou troque a praia por uma trilha:", "O cambiá la playa por un sendero:")
                   + '</p><div class="trilhas-mini">' + "".join(
                       f'<a href="#trilha-{html.escape(tr["id"])}">{html.escape(tr["nome"])}</a>' for tr in tab["trilhas"][:3])
                   + '</div>')

    avisos = []
    if b["nos"] < tab["vento_fraco_nos"]:
        avisos.append(t("Vento fraco: quase todas as praias ficam boas.",
                        "Viento suave: casi todas las playas están bien."))
    elif b["nos"] > tab["vento_forte_nos"]:
        avisos.append(t("Vento forte: só valem as praias ótimas.",
                        "Viento fuerte: solo valen las playas excelentes."))
    if setor in (14, 15, 0, 1, 2):
        avisos.append(t("Prefira o canto norte das praias.", "Preferí el rincón norte de las playas."))
    elif setor in (6, 7, 8, 9, 10):
        avisos.append(t("Prefira o canto sul das praias.", "Preferí el rincón sur de las playas."))
    if b["chuva"] >= 1.0:
        avisos.append(t("Previsão de chuva: evite as trilhas.", "Pronóstico de lluvia: evitá los senderos."))
    a_pe = [p["nome"] for p in escolhidas if p.get("so_trilha")]
    if b["periodo"] == "tarde" and a_pe:
        sol = por_do_sol(b["data"], tab["ponto"]["lat"], tab["ponto"]["lon"])
        nomes = " / ".join(html.escape(n) for n in a_pe)
        avisos.append(t(f"{nomes}: só se chega a pé. Planeje voltar da trilha antes do pôr do sol ({sol:%H:%M}).",
                        f"{nomes}: solo se llega a pie. Planeá volver del sendero antes de la puesta de sol ({sol:%H:%M})."))
    avisos_html = "".join(f'<p class="aviso">{a}</p>' for a in avisos)

    return f"""
<section class="destaque"{extra}>
  {tempo}
  <p class="quando">{quando}</p>
  <p class="vento">{vento}</p>
  <p class="chamada">{chamada}</p>
  <div class="destinos">{botoes}</div>
  <p class="nota-mar">{t("A cor indica só o vento. Para nadar, prefira trechos com guarda-vidas e respeite as bandeiras.", "El color indica solo el viento. Para nadar, preferí zonas con guardavidas y respetá las banderas.")}</p>
  {avisos_html}
</section>"""


def render_grade(blocos, avals, tab):
    n_col = len(blocos)
    hoje = [bl["dia"] == 0 for bl in blocos]

    # linha 1: o dia, cobrindo as colunas daquele dia
    dias = ""
    for d in (0, 1):
        k = sum(1 for bl in blocos if bl["dia"] == d)
        if not k:
            continue
        rot = t("Hoje", "Hoy") if d == 0 else t("Amanhã", "Mañana")
        cls = "dia hoje" if d == 0 else "dia"
        dias += f'<div class="{cls}" style="grid-column:span {k}"><span>{rot}</span></div>'

    # linha 2: período, tempo e vento de cada coluna
    cols = ""
    for bl, (setor, _), h in zip(blocos, avals, hoje):
        per = t("manhã", "mañana") if bl["periodo"] == "manha" else t("tarde", "tarde")
        icone, desc = icone_tempo(bl)
        temp = f'{bl["temp"]:.0f}°' if bl["temp"] is not None else ""
        dpt, des = NOME_DIR[setor]
        cols += (f'<div class="cel col{" faixa" if h else ""}">'
                 f'<b>{per}</b>'
                 f'<span class="tempo">{icone}{temp}</span><span class="sr">{desc}</span>'
                 f'<span class="vdir">{t(dpt, des)}</span>'
                 f'<span class="vkm">{bl["nos"] * 1.852:.0f} km/h</span></div>')

    # praias ordenadas pela nota do primeiro período; empate mantém ordem geográfica
    ordem = sorted((i for i, p in enumerate(tab["praias"]) if p.get("notas")), key=lambda i: -avals[0][1][i])
    linhas = ""
    for i in ordem:
        p = tab["praias"][i]
        celulas = ""
        for a, h in zip(avals, hoje):
            n = a[1][i]
            cel = (f'<span class="cel nota {ROTULO[n][0]}" title="{ROTULO[n][1]}">'
                   f'{icone_nota(n)}</span>')
            celulas += f'<span class="faixa">{cel}</span>' if h else cel
        linhas += (f'<a class="linha" href="#{html.escape(p["id"])}">'
                   f'<span class="cel praia">{html.escape(p["nome"])}</span>{celulas}</a>')

    legenda = "".join(
        f'<span class="leg"><span class="mini {ROTULO[n][0]}">{icone_nota(n)}</span>'
        f'{t(ROTULO[n][1], ROTULO[n][2])}</span>' for n in (3, 2, 1, 0))
    return f"""
<section class="grade" style="--n:{n_col}">
  <div class="cab"><div class="canto"></div>{dias}<div class="canto"></div>{cols}</div>
  {linhas}
  <p class="dica">{t("Toque numa praia para ver a ficha.", "Tocá una playa para ver la ficha.")}</p>
  <div class="legenda">{legenda}</div>
</section>"""


def render_baleias(agora):
    """Só de julho a novembro, temporada das baleias-francas."""
    if not 7 <= agora.month <= 11:
        return ""
    return ('<section class="baleias"><b>' + t("Temporada de baleias-francas", "Temporada de ballenas francas")
            + '</b><p>' + t("De julho a novembro, com pico em setembro. A observação de barco está proibida: "
                            "procure-as do alto dos costões: trilha da Praia Vermelha, costões do Rosa, Luz, Ponta da Vigia e Trilha do Farol.",
                            "De julio a noviembre, con pico en septiembre. Está prohibido verlas en barco: "
                            "buscalas desde lo alto de las costas rocosas: sendero a la Praia Vermelha, costas del Rosa, Luz, Ponta da Vigia y Sendero del Faro.")
            + ' <a href="#trilha-vermelha">' + t("Ver a trilha", "Ver el sendero") + ' ›</a></p></section>')


def dados_cliente(tab, blocos, avals):
    """Conteúdo das fichas e a nota de agora, para as telas montadas no navegador."""
    agora_nota, agora_rot = {}, None
    if blocos:
        dia_pt, dia_es, per_pt, per_es = nome_periodo(blocos[0], curto=True)
        agora_rot = {"pt": f"{dia_pt.lower()} · {per_pt}", "es": f"{dia_es.lower()} · {per_es}"}
        agora_nota = {p["id"]: n for p, n in zip(tab["praias"], avals[0][1])}
    depois = None
    if len(blocos) > 1:
        dia_pt, dia_es, per_pt, per_es = nome_periodo(blocos[1], curto=True)
        depois = {"nota": {p["id"]: n for p, n in zip(tab["praias"], avals[1][1])},
                  "quando": {"pt": f"{dia_pt.lower()} · {per_pt}", "es": f"{dia_es.lower()} · {per_es}"}}
    d = {"fim": blocos[0]["fim"].isoformat() if blocos else None, "depois": depois, "praias": tab["praias"], "trilhas": tab["trilhas"], "comer": tab.get("comer", []), "regioes": tab.get("regioes", []), "secoes": tab.get("secoes", []), "epocas": tab.get("epocas", []), "mes": blocos[0]["data"].month if blocos else None, "nota": agora_nota, "quando": agora_rot}
    return json.dumps(d, ensure_ascii=False).replace("</", "<\\/")


def render(tab, blocos, agora, horas=()):
    avals = [avaliar(b, tab) for b in blocos]
    if blocos:
        setor0, notas0 = avals[0]
        b0 = blocos[0]
        destaque = render_destaque(b0, tab, notas0, setor0, render_tempo(list(horas), b0["data"], agora, tab))
        if len(blocos) > 1:
            # versão do turno seguinte, que o celular mostra se a página atrasar e o turno já tiver virado
            b1 = dict(blocos[1], agora=blocos[1]["ini"] <= b0["fim"])
            setor1, notas1 = avals[1]
            destaque += render_destaque(b1, tab, notas1, setor1, render_tempo(list(horas), b1["data"], b0["fim"], tab), " hidden")
        corpo = render_baleias(agora) + destaque + render_grade(blocos, avals, tab)
    else:
        corpo = render_baleias(agora) + "<p>" + t("Previsão indisponível no momento.", "Pronóstico no disponible.") + "</p>"
    with open(os.path.join(AQUI, "modelo.html"), encoding="utf-8") as f:
        modelo = f.read()
    zap = str(tab.get("whatsapp", "")).strip()
    if zap:
        modelo = modelo.replace("{{WHATSAPP}}", html.escape(zap))
    else:  # sem número: o link "Avise a casa" não aparece
        modelo = re.sub(r'\n  <p class="linha sos"><a href="https://wa\.me/\{\{WHATSAPP\}\}.*?</p>', "", modelo)
    return (modelo.replace("{{CORPO}}", corpo)
                  .replace("{{DADOS}}", dados_cliente(tab, blocos, avals))
                  .replace("{{COMER_REVISADO}}", t(*tab.get("comer_revisado", {"pt": "", "es": ""}).values()))

                  .replace("{{ATUALIZADO}}", agora.strftime("%d/%m %H:%M"))
                  .replace("{{ATUALIZADO_ISO}}", agora.isoformat()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="arquivo JSON da MET Norway (teste offline)")
    ap.add_argument("--agora", help="simular data/hora local, ex. 2026-12-08T09:00")
    ap.add_argument("--saida", default=os.path.join(AQUI, "_site"))
    a = ap.parse_args()

    try:
        with open(os.path.join(AQUI, "praias.json"), encoding="utf-8") as f:
            tab = json.load(f)
    except json.JSONDecodeError as e:
        sys.exit(f"praias.json não abre: erro na linha {e.lineno}, coluna {e.colno} ({e.msg}). "
                 "Confira vírgulas, aspas e colchetes perto dali. A página NÃO foi atualizada.")
    validar(tab)
    agora = (datetime.fromisoformat(a.agora).replace(tzinfo=FUSO) if a.agora
             else datetime.now(FUSO))
    if a.input:
        with open(a.input, encoding="utf-8") as f:
            met = json.load(f)
    else:
        met = buscar_previsao(tab["ponto"]["lat"], tab["ponto"]["lon"])

    blocos = resumir_periodos(met, agora)
    os.makedirs(a.saida, exist_ok=True)
    with open(os.path.join(a.saida, "index.html"), "w", encoding="utf-8") as f:
        f.write(render(tab, blocos, agora, horas_tempo(met)))
    for arq in ("logo.webp", "cormorant-600.woff2"):
        if os.path.exists(os.path.join(AQUI, arq)):
            shutil.copy(os.path.join(AQUI, arq), a.saida)
    print(f"ok: {len(blocos)} períodos -> {a.saida}/index.html")


if __name__ == "__main__":
    sys.exit(main())
