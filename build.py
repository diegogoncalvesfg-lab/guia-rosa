#!/usr/bin/env python3
"""Guia do Rosa: busca a previsão (MET Norway), aplica as notas de vento de praias.json
e gera _site/ (index.html, ícones, manifesto e sw.js para uso sem internet).

A página leva a avaliação de todos os turnos de hoje até depois de amanhã; o celular do
hóspede escolhe o turno atual e escreve "hoje"/"amanhã" pela própria data. Assim a página
continua certa mesmo quando o GitHub atrasa a atualização.

Uso:
  python3 build.py                    # busca a previsão online
  python3 build.py --input met.json   # usa uma previsão salva (teste)
  python3 build.py --agora 2026-12-08T09:00   # simula a hora local da geração
Só usa a biblioteca padrão do Python.
"""
import argparse, html, json, math, os, re, shutil, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
FUSO = timezone(timedelta(hours=-3))  # Brasília, sem horário de verão
PERIODOS = [("manha", 6, 12), ("tarde", 12, 18)]
KN = 1.94384  # m/s -> nós
ESTATICOS = ("logo.webp", "cormorant-600.woff2", "icone-192.png", "icone-512.png", "previa.png")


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
    grupos_secoes = {x for g in tab.get("grupos", []) for x in g[3]}
    for s_ in secoes - grupos_secoes:
        if any(c.get("secao") == s_ for c in tab.get("comer", [])):
            erros.append(f"Onde comer: a seção '{s_}' não está em nenhum dos 'grupos' (filtros).")
    # o site é público: telefone nunca entra
    texto = json.dumps(tab, ensure_ascii=False)
    if re.search(r'"(whatsapp|telefone|fone|celular)"', texto, re.I) or \
       re.search(r"(?<!\d)(\+?55[\s-]?)?\(?\d{2}\)?[\s-]?9?\d{4}[\s-]?\d{4}(?!\d)", texto):
        erros.append("Há um telefone no arquivo. O site é público: tire o número antes de salvar.")
    if erros:
        sys.exit("praias.json tem erros; a página NÃO foi atualizada:\n- " + "\n- ".join(erros))




def buscar_previsao(lat, lon, tentativas=3):
    """Previsão completa da MET Norway (traz rajadas)."""
    repo = os.environ.get("GITHUB_REPOSITORY", "local")
    ua = f"guia-rosa/2.0 github.com/{repo}"
    url = ("https://api.met.no/weatherapi/locationforecast/2.0/complete?"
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


def horas_met(met):
    """Cada horário da previsão: vento, rajada, temperatura, nuvens e chuva (de 1 h ou de 6 h)."""
    horas = []
    for p in met["properties"]["timeseries"]:
        det = p["data"]["instant"]["details"]
        prox1 = p["data"].get("next_1_hours", {}).get("details", {})
        prox6 = p["data"].get("next_6_hours", {}).get("details", {})
        chuva, passo = prox1.get("precipitation_amount"), 1
        if chuva is None:
            chuva, passo = prox6.get("precipitation_amount"), 6
        horas.append({"tm": datetime.fromisoformat(p["time"].replace("Z", "+00:00")).astimezone(FUSO),
                      "v": det.get("wind_speed"), "g": det.get("wind_from_direction"),
                      "raj": det.get("wind_speed_of_gust"), "temp": det.get("air_temperature"),
                      "nuvem": det.get("cloud_area_fraction"), "chuva": chuva or 0.0, "passo": passo})
    return horas


def chuva_total(sel):
    """Soma a chuva sem contar duas vezes um bloco de 6 h."""
    total, fim = 0.0, None
    for h in sorted(sel, key=lambda h: h["tm"]):
        if fim is None or h["tm"] >= fim:
            total += h["chuva"]
            fim = h["tm"] + timedelta(hours=h["passo"])
    return total


def avaliar(nos, raj, setor, tab):
    """Nota de cada praia (na ordem do arquivo), com as regras de vento fraco, forte e rajadas."""
    notas = []
    for p in tab["praias"]:
        if not p.get("notas"):
            notas.append(None)
            continue
        n = p["notas"][setor]
        if nos < tab["vento_fraco_nos"]:
            n = max(n, 2)               # vento fraco: direção pouco importa
        elif nos > tab["vento_forte_nos"] and n < 3:
            n = 0                       # vento forte: só as ótimas
        if raj is not None and tab.get("rajada_forte_nos") and raj > tab["rajada_forte_nos"] and n < 3:
            n = max(n - 1, 0)           # rajadas fortes: quem não é abrigada perde um nível
        notas.append(n)
    return notas


def blocos_vento(horas, agora, tab, dias=3):
    """Manhã e tarde de hoje até depois de amanhã (o celular descarta os que já passaram)."""
    blocos = []
    for d in range(dias):
        dia = (agora + timedelta(days=d)).date()
        for nome, h0, h1 in PERIODOS:
            fim = datetime(dia.year, dia.month, dia.day, h1, tzinfo=FUSO)
            if fim <= agora:
                continue
            sel = [h for h in horas if h["tm"].date() == dia and h0 <= h["tm"].hour < h1
                   and h["v"] is not None and h["g"] is not None]
            if not sel:
                continue
            u = sum(h["v"] * math.sin(math.radians(h["g"])) for h in sel)
            w = sum(h["v"] * math.cos(math.radians(h["g"])) for h in sel)
            graus = (math.degrees(math.atan2(u, w)) + 360) % 360
            setor = int((graus + 11.25) // 22.5) % 16
            nos = sum(h["v"] for h in sel) / len(sel) * KN
            rajs = [h["raj"] for h in sel if h["raj"] is not None]
            raj = max(rajs) * KN if rajs else None
            blocos.append({
                "dia": dia.isoformat(), "per": nome,
                "ini": datetime(dia.year, dia.month, dia.day, h0, tzinfo=FUSO).isoformat(), "fim": fim.isoformat(),
                "setor": setor, "kmh": round(nos * 1.852), "raj": round(raj * 1.852) if raj is not None else None,
                "forca": "fraco" if nos < tab["vento_fraco_nos"] + 5 else ("moderado" if nos <= tab["vento_forte_nos"] else "forte"),
                "calmo": nos < tab["vento_fraco_nos"], "forte": nos > tab["vento_forte_nos"],
                "chuva": round(chuva_total(sel), 1),
                "notas": avaliar(nos, raj, setor, tab),
            })
    return blocos


def tempo_horas(horas, agora):
    """Temperatura, nuvens e chuva por horário, de agora até 4 dias: [hora ISO, temp, nuvem, chuva, passo]."""
    lim = agora + timedelta(days=4, hours=6)
    return [[h["tm"].strftime("%Y-%m-%dT%H"), round(h["temp"], 1), round(h["nuvem"]) if h["nuvem"] is not None else None,
             round(h["chuva"], 1), h["passo"]]
            for h in horas if h["temp"] is not None and agora - timedelta(hours=1) <= h["tm"] <= lim]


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




def dados_cliente(tab, blocos, horas, agora):
    lat, lon = tab["ponto"]["lat"], tab["ponto"]["lon"]
    sois = {}
    for d in range(5):
        dia = (agora + timedelta(days=d)).date()
        sois[dia.isoformat()] = por_do_sol(dia, lat, lon).strftime("%H:%M")
    d = {"atualizado": agora.isoformat(), "blocos": blocos, "horas": tempo_horas(horas, agora), "sol": sois,
         "fraco": tab["vento_fraco_nos"], "praias": tab["praias"], "trilhas": tab["trilhas"],
         "comer": tab.get("comer", []), "secoes": tab.get("secoes", []), "grupos": tab.get("grupos", []),
         "epocas": tab.get("epocas", []), "revisado": tab.get("comer_revisado")}
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def endereco():
    """Endereço público do site, para a prévia do link (WhatsApp etc.)."""
    repo = os.environ.get("GITHUB_REPOSITORY", "diegogoncalvesfg-lab/guia-rosa")
    dono, nome = repo.split("/", 1)
    return f"https://{dono.lower()}.github.io/{nome}/"


def render(tab, blocos, horas, agora):
    with open(os.path.join(AQUI, "modelo.html"), encoding="utf-8") as f:
        modelo = f.read()
    return (modelo.replace("{{DADOS}}", dados_cliente(tab, blocos, horas, agora))
                  .replace("{{URL}}", endereco())
                  .replace("{{ATUALIZADO}}", agora.strftime("%d/%m %H:%M")))


SW = """// gerado pelo build.py: guarda o guia no celular para abrir sem internet
const V = "guia-%s";
const ARQS = ["./", "logo.webp", "cormorant-600.woff2", "icone-192.png"];
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(V).then(c => c.addAll(ARQS))); });
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(ks =>
  Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const r = e.request;
  if (r.method !== "GET" || new URL(r.url).origin !== location.origin) return;
  if (r.mode === "navigate") {  // página: tenta a mais nova; sem sinal, usa a guardada
    e.respondWith(fetch(r).then(res => { const cp = res.clone(); caches.open(V).then(c => c.put("./", cp)); return res; })
      .catch(() => caches.match("./")));
  } else {
    e.respondWith(caches.match(r).then(x => x || fetch(r)));
  }
});
"""

MANIFESTO = {
    "name": "Guia do Rosa · Chalés Caramelo do Rosa", "short_name": "Guia do Rosa",
    "start_url": "./", "scope": "./", "display": "standalone",
    "background_color": "#f5eedd", "theme_color": "#f5eedd", "lang": "pt-BR",
    "icons": [{"src": "icone-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "icone-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
}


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

    horas = horas_met(met)
    blocos = blocos_vento(horas, agora, tab)
    os.makedirs(a.saida, exist_ok=True)
    pagina = render(tab, blocos, horas, agora)
    if re.search(r"wa\.me/|api\.whatsapp", pagina):
        sys.exit("A página teria um link de WhatsApp. O site é público: nada foi publicado.")
    with open(os.path.join(a.saida, "index.html"), "w", encoding="utf-8") as f:
        f.write(pagina)
    with open(os.path.join(a.saida, "sw.js"), "w", encoding="utf-8") as f:
        f.write(SW % agora.strftime("%Y%m%d%H%M"))
    with open(os.path.join(a.saida, "manifest.webmanifest"), "w", encoding="utf-8") as f:
        json.dump(MANIFESTO, f, ensure_ascii=False)
    for arq in ESTATICOS:
        if os.path.exists(os.path.join(AQUI, arq)):
            shutil.copy(os.path.join(AQUI, arq), a.saida)
    print(f"ok: {len(blocos)} turnos -> {a.saida}/index.html")


if __name__ == "__main__":
    sys.exit(main())
