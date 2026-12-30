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
ESTATICOS = ("cormorant-600.woff2", "icone-192.png", "icone-512.png", "previa.png")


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
    lim = [tab.get(c) for c in ("vento_fraco_nos", "vento_brisa_nos", "vento_forte_nos", "rajada_forte_nos", "vendaval_nos")]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in lim) or lim != sorted(lim):
        erros.append("Os limites de vento precisam ser números em ordem crescente: vento_fraco_nos, vento_brisa_nos, "
                     "vento_forte_nos, rajada_forte_nos e vendaval_nos.")
    if not any(p.get("notas") for p in tab.get("praias", [])):
        erros.append("Nenhuma praia tem 'notas' de vento.")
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


# ---------------------------------------------------------------- rajadas (NOAA GFS)
# A MET Norway não manda rajadas fora da região nórdica. A rajada vem do modelo GFS da NOAA
# (domínio público), lido do espelho oficial na AWS. Só a mensagem GUST de cada passo é baixada
# (cerca de 0,6 MB) e decodificada aqui mesmo, sem bibliotecas externas.
GFS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{d:%Y%m%d}/{d:%H}/atmos/gfs.t{d:%H}z.pgrb2.0p25.f{f:03d}"


def _assinado(v, nbytes):
    topo = 1 << (nbytes * 8 - 1)
    return -(v & (topo - 1)) if v & topo else v


def _bits(b, pos, n, k):
    """n inteiros de k bits a partir do bit pos; devolve (lista, novo pos)."""
    if k == 0:
        return [0] * n, pos
    ini, fim = pos >> 3, (pos + n * k + 7) >> 3
    grande = int.from_bytes(b[ini:fim], "big") >> (fim * 8 - (pos + n * k))
    m, out = (1 << k) - 1, [0] * n
    for i in range(n - 1, -1, -1):
        out[i] = grande & m
        grande >>= k
    return out, pos + n * k


def grib2_ponto(b, lat, lon):
    """Valor de uma mensagem GRIB2 (grade lat/lon; empacotamento simples 5.0 ou complexo 5.3) no ponto mais próximo."""
    import struct
    if b[:4] != b"GRIB" or b[7] != 2:
        raise ValueError("não é GRIB2")
    p, sec = 16, {}
    while p < len(b) - 4 and b[p:p + 4] != b"7777":
        n_, num = struct.unpack(">IB", b[p:p + 5])
        sec[num], p = b[p:p + n_], p + n_
    ni = struct.unpack(">I", sec[3][30:34])[0]
    la1, lo1 = _assinado(struct.unpack(">I", sec[3][46:50])[0], 4) / 1e6, struct.unpack(">I", sec[3][50:54])[0] / 1e6
    di, dj = struct.unpack(">II", sec[3][63:71])
    alvo = round((la1 - lat) / (dj / 1e6)) * ni + round(((lon % 360) - lo1) / (di / 1e6))
    s5, d = sec[5], sec[7]
    npt, tpl = struct.unpack(">IH", s5[5:11])
    R = struct.unpack(">f", s5[11:15])[0]
    E, D, nb = _assinado(struct.unpack(">H", s5[15:17])[0], 2), _assinado(struct.unpack(">H", s5[17:19])[0], 2), s5[19]
    pos = 5 * 8
    if tpl == 0:
        X, _ = _bits(d, pos + alvo * nb, 1, nb)
        x = X[0]
    elif tpl == 3:
        ng, rw, nbw = struct.unpack(">I", s5[31:35])[0], s5[35], s5[36]
        rl, il, ul, nbl = struct.unpack(">I", s5[37:41])[0], s5[41], struct.unpack(">I", s5[42:46])[0], s5[46]
        ordem, nex = s5[47], s5[48]
        iv = []
        for _ in range(ordem + 1):
            v_, pos = _bits(d, pos, 1, nex * 8)
            iv.append(_assinado(v_[0], nex))
        minsd, iv = iv[-1], iv[:-1]
        alinha = lambda q: (q + 7) & ~7
        refs, pos = _bits(d, pos, ng, nb); pos = alinha(pos)
        ws, pos = _bits(d, pos, ng, nbw); pos = alinha(pos)
        ls, pos = _bits(d, pos, ng, nbl); pos = alinha(pos)
        ls = [rl + l * il for l in ls]; ls[-1] = ul
        X = []
        for r, w, l in zip(refs, ws, ls):
            if w + rw == 0:
                X.extend([r] * l)
            else:
                vs, pos = _bits(d, pos, l, w + rw)
                X.extend(r + v for v in vs)
            if len(X) > alvo + 1:
                break
        X = X[:alvo + 1]
        for i in range(ordem, len(X)):
            X[i] += minsd
        if ordem == 1:
            X[0] = iv[0]
            for i in range(1, len(X)):
                X[i] += X[i - 1]
        elif ordem == 2:
            X[0], X[1] = iv
            for i in range(2, len(X)):
                X[i] += 2 * X[i - 1] - X[i - 2]
        x = X[alvo]
    else:
        raise ValueError(f"empacotamento GRIB2 {tpl} não suportado")
    return (R + x * 2.0 ** E) / 10.0 ** D


def _baixar(url, faixa=None):
    req = urllib.request.Request(url, headers={"Range": f"bytes={faixa[0]}-{faixa[1]}"} if faixa else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def gfs_corrida(agora, ate_h=54):
    """Corrida mais nova do GFS já publicada até o passo ate_h (None se o espelho não responder)."""
    for atras in range(4, 30, 6):  # a corrida sai cerca de 4 h depois da hora nominal
        c = (agora.astimezone(timezone.utc) - timedelta(hours=atras)).replace(minute=0, second=0, microsecond=0)
        c = c.replace(hour=c.hour // 6 * 6)
        try:
            _baixar(GFS.format(d=c, f=ate_h) + ".idx")
            return c
        except Exception:
            continue
    return None


def gfs_campo(corrida, f, campo, lat, lon):
    """Valor de um campo do GFS (ex.: 'GUST:surface') no passo f, em horas, baixando só a mensagem dele."""
    url = GFS.format(d=corrida, f=f)
    idx = _baixar(url + ".idx").decode().splitlines()
    i = next(k for k, l in enumerate(idx) if f":{campo}:" in l)
    a, b = int(idx[i].split(":")[1]), int(idx[i + 1].split(":")[1]) - 1
    return grib2_ponto(_baixar(url, (a, b)), lat, lon)


# Limite escolhido com 167 dias de 2025 no aeroporto de Florianópolis, das 12h às 21h: pegou 22 dos 23
# dias com trovoada; de cada 2 avisos, cerca de 1 teve trovoada. Com 1000, pegaria 17 dos 23.
CAPE_RAIOS = 700  # J/kg


def raios_gfs(agora, lat, lon):
    """Dias (hoje e os 2 seguintes) com risco de raios: energia para tempestade (CAPE) do GFS de pelo menos
    CAPE_RAIOS entre 12h e 21h. A MET Norway não prevê raios aqui. Lista vazia também se o GFS falhar:
    a página avisa quando há risco, mas nunca diz que não há."""
    corrida = gfs_corrida(agora)
    if corrida is None:
        return []
    dias = []
    for d in range(3):
        dia = (agora + timedelta(days=d)).date()
        for h in (12, 15, 18, 21):
            t = datetime(dia.year, dia.month, dia.day, h, tzinfo=FUSO)
            f = round((t - corrida).total_seconds() / 3600)
            if t < agora - timedelta(hours=3) or f < 0:
                continue
            try:
                if gfs_campo(corrida, f, "CAPE:surface", lat, lon) >= CAPE_RAIOS:
                    dias.append(dia.isoformat())
                    break
            except Exception as e:
                print(f"aviso: risco de raios do passo {f} h falhou ({e})", file=sys.stderr)
    return dias


def rajadas_gfs(horas, agora, lat, lon, ate_h=54):
    """Preenche 'raj' (m/s) nas horas da MET com a rajada do GFS no passo de 3 h mais próximo.
    Se o GFS falhar, a página segue só com o vento médio."""
    agora_utc = agora.astimezone(timezone.utc)
    corrida = gfs_corrida(agora, ate_h)
    if corrida is None:
        print("aviso: sem rajadas (GFS indisponível)", file=sys.stderr)
        return 0
    cache, n = {}, 0
    for h in horas:
        if h["raj"] is not None:
            continue
        f = round((h["tm"].astimezone(timezone.utc) - corrida).total_seconds() / 3600 / 3) * 3
        if f < 0 or f > (agora_utc - corrida).total_seconds() / 3600 + ate_h:
            continue
        if f not in cache:
            try:
                cache[f] = gfs_campo(corrida, f, "GUST:surface", lat, lon)
            except Exception as e:
                print(f"aviso: rajada do passo {f} h falhou ({e})", file=sys.stderr)
                cache[f] = None
        if cache[f] is not None:
            h["raj"], n = cache[f], n + 1
    EXTRAS["rajada_fonte"] = f"NOAA GFS {corrida:%d/%m %H}h UTC"
    return n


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
            nos = sum(h["v"] for h in sel) / len(sel) * KN
            rajs = [h["raj"] for h in sel if h["raj"] is not None]
            raj = max(rajs) * KN if rajs else None
            blocos.append({
                "dia": dia.isoformat(), "per": nome,
                "ini": datetime(dia.year, dia.month, dia.day, h0, tzinfo=FUSO).isoformat(), "fim": fim.isoformat(),
                "g": round(graus), "kmh": round(nos * 1.852), "raj": round(raj * 1.852) if raj is not None else None,
                "chuva": round(chuva_total(sel), 1),
            })
    return blocos


def tempo_horas(horas, agora):
    """Tempo por horário, de agora até 4 dias:
    [hora ISO, temp, nuvem, chuva, passo, vento km/h, direção de onde vem (graus), rajada km/h]."""
    lim = agora + timedelta(days=4, hours=6)
    kmh = lambda ms: None if ms is None else round(ms * 3.6)
    return [[h["tm"].strftime("%Y-%m-%dT%H"), round(h["temp"], 1), round(h["nuvem"]) if h["nuvem"] is not None else None,
             round(h["chuva"], 1), h["passo"], kmh(h["v"]), None if h["g"] is None else round(h["g"]), kmh(h["raj"])]
            for h in horas if h["temp"] is not None and agora - timedelta(hours=1) <= h["tm"] <= lim]


def passado(novas, agora, url):
    """Horas que já passaram: a MET só dá previsão de agora em diante, então guardamos
    a previsão das atualizações anteriores (horas.json do próprio site) para mostrar o turno anterior.
    É previsão guardada, não medição."""
    if not novas:
        return []
    try:
        req = urllib.request.Request(url + "horas.json", headers={"User-Agent": "guia-rosa/2.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            velhas = json.load(r)
    except Exception as e:
        print(f"aviso: sem horas anteriores ({e})", file=sys.stderr)
        return []
    ini = (agora - timedelta(hours=18)).strftime("%Y-%m-%dT%H")
    return [h for h in velhas if isinstance(h, list) and len(h) == 8 and ini <= h[0] < novas[0][0] and h[4] == 1]


def mare(agora):
    """Preamares e baixa-mares de ontem até 4 dias (tábua oficial da Marinha, Porto de Imbituba)."""
    arq = os.path.join(AQUI, "mare-imbituba.json")
    if not os.path.exists(arq):
        return None
    with open(arq, encoding="utf-8") as f:
        dias = json.load(f)["dias"]
    ult = max(dias)
    if ult < (agora + timedelta(days=30)).date().isoformat():
        print(f"aviso: a tábua de maré termina em {ult}; acrescente a do próximo ano", file=sys.stderr)
    lista = []
    for d in range(-1, 5):
        dia = (agora + timedelta(days=d)).date().isoformat()
        lista += [[dia + "T" + hm, alt] for hm, alt in dias.get(dia, [])]
    # alta ou baixa: compara com os vizinhos
    for i, x in enumerate(lista):
        viz = [lista[j][1] for j in (i - 1, i + 1) if 0 <= j < len(lista)]
        x.append("alta" if all(x[1] >= v for v in viz) else "baixa")
    return lista


IDAP = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
CIDADES = {"4205704": "Garopaba", "4207304": "Imbituba"}


def dentro(lat, lon, poligono):
    """Ponto dentro de polígono (lista de 'lat,lon'), por cruzamento de raios."""
    pts = [tuple(map(float, x.split(","))) for x in poligono.split()]
    ok = False
    for (a1, o1), (a2, o2) in zip(pts, pts[1:] + pts[:1]):
        if (o1 > lon) != (o2 > lon) and lat < (a2 - a1) * (lon - o1) / (o2 - o1) + a1:
            ok = not ok
    return ok


def alertas(agora, lat, lon, tentativas=2):
    """Alertas vigentes da Defesa Civil (feed CAP nacional, IDAP) para Garopaba, Imbituba ou SC inteiro.
    Devolve None se o feed não respondeu (a página diz que não deu para consultar)."""
    import xml.etree.ElementTree as ET
    ns = {"a": "http://www.w3.org/2005/Atom", "c": "urn:oasis:names:tc:emergency:cap:1.2"}
    req = urllib.request.Request(IDAP, headers={"User-Agent": "guia-rosa/2.0"})
    raiz = None
    for i in range(tentativas):
        try:
            with urllib.request.urlopen(req, timeout=150) as r:
                raiz = ET.fromstring(r.read())
            break
        except Exception as e:
            print(f"alertas da Defesa Civil falharam ({e})", file=sys.stderr)
            time.sleep(20)
    if raiz is None:
        return None
    vistos, out = set(), []
    for al in raiz.iter("{urn:oasis:names:tc:emergency:cap:1.2}alert"):
        try:
            _alerta(al, ns, agora, lat, lon, vistos, out)
        except Exception as e:  # um alerta mal preenchido não derruba os outros nem a página
            print(f"aviso: alerta da Defesa Civil ignorado ({type(e).__name__}: {e})", file=sys.stderr)
    return out


def _hora(iso):
    """Data do alerta em ISO com fuso; sem fuso, vale a hora de Brasília."""
    if not (iso or "").strip():
        return None
    d = datetime.fromisoformat(iso.strip())
    return d if d.tzinfo else d.replace(tzinfo=FUSO)


def _cobre(lat, lon, poligono):
    try:
        return dentro(lat, lon, poligono)
    except (ValueError, ZeroDivisionError):
        return False


def _alerta(al, ns, agora, lat, lon, vistos, out):
    """Acrescenta a 'out' o alerta, se estiver em vigor e alcançar Garopaba, Imbituba ou o Rosa."""
    if al.findtext("c:msgType", namespaces=ns) == "Cancel" or al.findtext("c:status", namespaces=ns) != "Actual":
        return
    for inf in al.findall("c:info", ns):
        try:
            fim = _hora(inf.findtext("c:expires", namespaces=ns))
        except ValueError:
            continue
        if fim and fim < agora:
            continue
        try:
            inicio = _hora(inf.findtext("c:onset", namespaces=ns))
        except ValueError:
            inicio = None
        area = None
        for ar in inf.findall("c:area", ns):
            desc = ar.findtext("c:areaDesc", default="", namespaces=ns)
            cods = [g.findtext("c:value", namespaces=ns) for g in ar.findall("c:geocode", ns)]
            pol = [p.text for p in ar.findall("c:polygon", ns) if p.text]
            if any(c in CIDADES for c in cods) or re.search(r"garopaba|imbituba", desc, re.I):
                area = desc
            elif pol:  # área desenhada: só vale se cobre o Rosa
                if any(_cobre(lat, lon, p) for p in pol):
                    area = "Santa Catarina" if "SANTA CATARINA" in desc.upper() else desc
            elif desc.strip().upper() in ("SANTA CATARINA/SC", "SANTA CATARINA"):
                area = "Santa Catarina"
            if area:
                break
        if not area:
            continue
        ident = al.findtext("c:identifier", namespaces=ns)
        if ident in vistos:
            continue
        vistos.add(ident)
        out.append({"evento": inf.findtext("c:event", default="", namespaces=ns).strip().capitalize(),
                    "texto": (inf.findtext("c:headline", default="", namespaces=ns).replace("Defesa Civil:", "").strip()
                              or " ".join(inf.findtext("c:description", default="", namespaces=ns).split())[:280]),
                    "nivel": inf.findtext("c:severity", default="", namespaces=ns),
                    "inicio": inicio and inicio.isoformat(), "fim": fim and fim.isoformat(), "area": area,
                    "quem": inf.findtext("c:senderName", default="Defesa Civil", namespaces=ns)})


EXTRAS = {}


def nascer_do_sol(dia, lat, lon):
    return por_do_sol(dia, lat, lon, nascer=True)


def por_do_sol(dia, lat, lon, nascer=False):
    """Hora local do pôr (ou do nascer) do sol (algoritmo da NOAA, precisão de ~1 min)."""
    n = dia.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1 + 0.5)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(dec))
                                - math.tan(la) * math.tan(dec)))
    minutos_utc = 720 - 4 * (lon + ha if nascer else lon - ha) - eqt
    utc = datetime(dia.year, dia.month, dia.day, tzinfo=timezone.utc) + timedelta(minutes=minutos_utc)
    return utc.astimezone(FUSO)


# ---------------------------------------------------------------- lua
# Posição da Lua pela série de Meeus (Astronomical Algorithms, cap. 47), só com os termos maiores:
# nascer e pôr saem com erro de 1 a 2 minutos.
LUA_LON = [(0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027), (2, 0, 0, 0, 658314), (0, 0, 2, 0, 213618),
           (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332), (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066),
           (2, 0, 1, 0, 53322), (2, -1, 0, 0, 45758), (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
           (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327), (0, 0, 1, 2, -12528), (0, 0, 1, -2, 10980),
           (4, 0, -1, 0, 10675), (0, 0, 3, 0, 10034), (4, 0, -2, 0, 8548), (2, 1, -1, 0, -7888),
           (2, 1, 0, 0, -6766), (1, 0, -1, 0, -5163), (1, 1, 0, 0, 4987), (2, -1, 1, 0, 4036)]
LUA_LAT = [(0, 0, 0, 1, 5128122), (0, 0, 1, 1, 280602), (0, 0, 1, -1, 277693), (2, 0, 0, -1, 173237),
           (2, 0, -1, 1, 55413), (2, 0, -1, -1, 46271), (2, 0, 0, 1, 32573), (0, 0, 2, 1, 17198),
           (2, 0, 1, -1, 9266), (0, 0, 2, -1, 8822), (2, -1, 0, -1, 8216), (2, 0, -2, -1, 4324), (2, 0, 1, 1, 4200)]
LUA_DIST = [(0, 0, 1, 0, -20905), (2, 0, -1, 0, -3699), (2, 0, 0, 0, -2956), (0, 0, 2, 0, -570), (2, 0, -2, 0, 246)]


def lua_posicao(t):
    """Longitude e latitude da Lua, distância (km) e longitude do Sol, em graus, no instante t."""
    T = ((t - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() + 69) / 86400 / 36525
    L = 218.3164477 + 481267.88123421 * T
    D = 297.8501921 + 445267.1114034 * T
    M = 357.5291092 + 35999.0502909 * T
    A = 134.9633964 + 477198.8675055 * T
    F = 93.2720950 + 483202.0175233 * T
    arg = lambda x: math.radians(x[0] * D + x[1] * M + x[2] * A + x[3] * F)
    lon = L + sum(x[4] * math.sin(arg(x)) for x in LUA_LON) / 1e6
    lat = sum(x[4] * math.sin(arg(x)) for x in LUA_LAT) / 1e6
    dist = 385000.56 + sum(x[4] * math.cos(arg(x)) for x in LUA_DIST)
    m = math.radians(M)
    sol = 280.46646 + 36000.76983 * T + 1.914602 * math.sin(m) + 0.019993 * math.sin(2 * m) - 0.00569
    return lon % 360, lat, dist, sol % 360


def lua_altura(t, lat, lon):
    """Altura da borda de cima da Lua sobre o horizonte, em graus (já com refração e paralaxe)."""
    l, b, dist, _ = lua_posicao(t)
    l, b, e = math.radians(l), math.radians(b), math.radians(23.4365)
    dec = math.asin(math.sin(b) * math.cos(e) + math.cos(b) * math.sin(e) * math.sin(l))
    ar = math.atan2(math.sin(l) * math.cos(e) - math.tan(b) * math.sin(e), math.cos(l))
    dias = (t - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    ha = math.radians(280.46061837 + 360.98564736629 * dias + lon) - ar
    la = math.radians(lat)
    alt = math.degrees(math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha)))
    return alt - (0.7275 * math.degrees(math.asin(6378.14 / dist)) - 0.5667)


def _raiz(f, a, b):
    """Instante entre a e b em que f troca de sinal (bisseção até 10 s)."""
    fa = f(a)
    while (b - a).total_seconds() > 10:
        m = a + (b - a) / 2
        if (f(m) > 0) == (fa > 0):
            a = m
        else:
            b = m
    return a


def lua(agora, lat, lon, dias=8):
    """Horários de nascer e pôr, fases dos próximos 40 dias e ângulo da fase por dia (0 nova, 180 cheia)."""
    ini = agora.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    iso = lambda t: (t.astimezone(FUSO) + timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M")
    ang = lambda t: (lambda p: (p[0] - p[3]) % 360)(lua_posicao(t))
    alt = lambda t: lua_altura(t, lat, lon)
    eventos, passo, t = [], timedelta(minutes=20), ini
    antes = alt(t)
    while t < ini + timedelta(days=dias + 1):
        depois = alt(t + passo)
        if (antes > 0) != (depois > 0):
            eventos.append([iso(_raiz(alt, t, t + passo)), "nasce" if depois > 0 else "poe"])
        t, antes = t + passo, depois
    fases = []
    for d in range(41):
        a, b = ini + timedelta(days=d), ini + timedelta(days=d + 1)
        for q in range(4):  # 0 nova, 1 crescente, 2 cheia, 3 minguante
            falta = lambda t: (ang(t) - q * 90 + 180) % 360 - 180
            if falta(a) <= 0 < falta(b) and falta(b) - falta(a) < 90:
                fases.append([iso(_raiz(falta, a, b))[:10], q])
    por_dia = {(ini + timedelta(days=d)).date().isoformat(): round(ang(ini + timedelta(days=d, hours=21))) for d in range(dias + 2)}
    return {"eventos": eventos, "fases": fases, "angulo": por_dia}


def dados_cliente(tab, blocos, horas, agora):
    """Cada página leva só os dados que usa."""
    if True:
        lat, lon = tab["ponto"]["lat"], tab["ponto"]["lon"]
        sois = {}
        for n in range(-1, 5):
            dia = (agora + timedelta(days=n)).date()
            sois[dia.isoformat()] = [nascer_do_sol(dia, lat, lon).strftime("%H:%M"), por_do_sol(dia, lat, lon).strftime("%H:%M")]
        d = {"atualizado": agora.isoformat(), "blocos": blocos, "horas": EXTRAS.get("horas_todas") or tempo_horas(horas, agora), "sol": sois,
             "praias": [{k: v for k, v in p.items() if k != "perfis" and not k.startswith("_")} for p in tab["praias"]], "trilhas": [{k: v for k, v in t.items() if not k.startswith("_")} for t in tab["trilhas"]],
             "mare": mare(agora), "lua": lua(agora, lat, lon), "raios": EXTRAS.get("raios", []), "alertas": EXTRAS.get("alertas"), "alertas_em": EXTRAS.get("alertas_em"),
             "fraco": tab["vento_fraco_nos"], "forte": tab["vento_forte_nos"], "rajada": tab["rajada_forte_nos"], "brisa": tab["vento_brisa_nos"], "vendaval": tab["vendaval_nos"]}
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def endereco():
    """Endereço público do site, para a prévia do link (WhatsApp etc.)."""
    repo = os.environ.get("GITHUB_REPOSITORY", "diegogoncalvesfg-lab/guia-rosa")
    dono, nome = repo.split("/", 1)
    return f"https://{dono.lower()}.github.io/{nome}/"


def render(tab, blocos, horas, agora, modelo_arq="modelo.html"):
    with open(os.path.join(AQUI, modelo_arq), encoding="utf-8") as f:
        modelo = f.read()
    return (modelo.replace("{{DADOS}}", dados_cliente(tab, blocos, horas, agora))
                  .replace("{{URL}}", endereco())
                  .replace("{{ATUALIZADO}}", agora.strftime("%d/%m %H:%M")))


SW = """// gerado pelo build.py: guarda o guia no celular para abrir sem internet
const V = "praias-%s";
const ARQS = ["./", "cormorant-600.woff2", "icone-192.png"];
// só guarda o que é mesmo o guia: tela de login de Wi-Fi e página de erro nunca tomam o lugar dele
const guia = res => res.ok && !res.redirected ? res.clone().text().then(x => x.includes('id="dados"')) : Promise.resolve(false);
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(V).then(c =>
  c.addAll(ARQS.slice(1)).then(() => fetch("./", { cache: "no-store" })).then(res => guia(res).then(ok => {
    if (!ok) throw new Error("resposta não é o guia");
    return c.put("./", res);
  })))); });
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(ks =>
  Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const r = e.request;
  if (r.method !== "GET" || new URL(r.url).origin !== location.origin) return;
  if (r.mode === "navigate") {  // página: tenta a mais nova; sem sinal, com o site fora do ar ou depois de 3 s, usa a guardada
    let tarde = false;
    const salvo = caches.match("./");
    const rede = fetch(r).then(async res => {
      if (await guia(res)) {
        await caches.open(V).then(c => c.put("./", res.clone())).catch(() => {});
        if (tarde) (await self.clients.matchAll({ includeUncontrolled: true })).forEach(c => c.postMessage("novo"));
        return res;
      }
      return res.status >= 500 ? (await salvo) || res : res;   // login de Wi-Fi precisa aparecer
    }).catch(async err => { const s = await salvo; if (s) return s; throw err; });
    const espera = new Promise(ok => setTimeout(ok, 3000)).then(async () => { const s = await salvo; tarde = !!s; return s || rede; });
    e.respondWith(Promise.race([rede, espera]));
    e.waitUntil(rede.catch(() => {}));
  } else {
    e.respondWith(caches.match(r).then(x => x || fetch(r)));
  }
});
"""

MANIFESTO = {
    "name": "Vento, praias e trilhas do Rosa · Chalés Caramelo do Rosa", "short_name": "Praias do Rosa",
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
    boas = [h for h in horas if h["v"] is not None and h["g"] is not None and agora - timedelta(hours=1) <= h["tm"] <= agora + timedelta(hours=24)]
    if len(boas) < 18:
        sys.exit(f"A previsão veio incompleta ({len(boas)} horas com vento nas próximas 24). A página NÃO foi atualizada.")
    if not a.input or os.environ.get("RAJADAS") == "1":
        # ponto de grade do GFS (0,25°) logo a leste do Rosa, sobre o mar: o ponto mais próximo cai em
        # terra e dá rajadas menores que o próprio vento médio da praia
        print(f"rajadas: {rajadas_gfs(horas, agora, -28.0, -48.5)} horas com rajada do GFS")
        EXTRAS["raios"] = raios_gfs(agora, -28.0, -48.5)
        print(f"risco de raios: {', '.join(EXTRAS['raios']) or 'nenhum dia'}")
    if not a.input or os.environ.get("ALERTAS") == "1":
        EXTRAS["alertas"] = alertas(agora, tab["ponto"]["lat"], tab["ponto"]["lon"])
        EXTRAS["alertas_em"] = agora.isoformat()
    blocos = blocos_vento(horas, agora, tab)
    novas = tempo_horas(horas, agora)
    if not a.input or os.environ.get("PASSADO"):
        EXTRAS["horas_todas"] = passado(novas, agora, os.environ.get("PASSADO") or endereco()) + novas
    else:
        EXTRAS["horas_todas"] = novas
    os.makedirs(a.saida, exist_ok=True)
    with open(os.path.join(a.saida, "horas.json"), "w", encoding="utf-8") as f:
        json.dump(EXTRAS["horas_todas"], f, separators=(",", ":"))
    for modelo_arq, saida in (("modelo.html", "index.html"),):
        pagina = render(tab, blocos, horas, agora, modelo_arq)
        if re.search(r"wa\.me/|api\.whatsapp", pagina):
            sys.exit("A página teria um link de WhatsApp. O site é público: nada foi publicado.")
        with open(os.path.join(a.saida, saida), "w", encoding="utf-8") as f:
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
