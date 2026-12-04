"""Stahování písní z pisnicky-akordy.cz a převod do formátu zpěvníku (.tex).

Písně se ukládají do songs/. Použití (spouštět z kořene repozitáře):
    python scripts/stahni_pisne.py seznam jablkon            # písně interpreta, * = má akordy, [JE] = už ve zpěvníku
    python scripts/stahni_pisne.py stahni jablkon/akcni-hvezda chinaski/klara ...
    python scripts/stahni_pisne.py stahni https://pisnicky-akordy.cz/jablkon/akcni-hvezda
    python scripts/stahni_pisne.py stahni https://akordy.kytary.cz/song/bylo-to-jisty   # funguje i akordy.kytary.cz
    python scripts/stahni_pisne.py stahni --vse jablkon       # všechny písně s akordy, které ve zpěvníku ještě nejsou

Volby:  --prepsat   přepíše existující .tex soubor
        --nahled    nic neukládá, jen vypíše výsledek

Výstup je potřeba vždy zkontrolovat - akordy na webu zadávají uživatelé.
"""

import html
import re
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

WEB = "https://pisnicky-akordy.cz"
PRODLEVA = 1.5  # sekund mezi požadavky, ať web zbytečně nezatěžujeme
SLOZKA = Path(__file__).resolve().parent.parent / "songs"

_posledni_pozadavek = 0.0


def stahni(url):
    global _posledni_pozadavek
    cekat = PRODLEVA - (time.time() - _posledni_pozadavek)
    if cekat > 0:
        time.sleep(cekat)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (zpevnik - osobni pouziti)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read().decode("utf-8", errors="replace")
    _posledni_pozadavek = time.time()
    return data


def bez_diakritiky(text):
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def nazev_souboru(nazev):
    s = bez_diakritiky(nazev).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s + ".tex"


def normalizuj_nazev(nazev):
    return re.sub(r"[^a-z0-9]", "", bez_diakritiky(nazev).lower())


def existujici_pisne():
    """Vrátí {normalizovaný název písně: [(interpret, soubor)]} pro všechny písně ve zpěvníku."""
    pisne = {}
    for f in SLOZKA.glob("*.tex"):
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = f.read_text(encoding="cp1250", errors="replace")
        hlavicky = re.findall(r"\\song\{([^}(]*)(?:\(([^)]*)\))?", text)
        for nazev, interpret in hlavicky or [(f.stem, "")]:
            pisne.setdefault(normalizuj_nazev(nazev), []).append((normalizuj_nazev(interpret), f.name))
    return pisne


def najdi_ve_zpevniku(existujici, nazev, interpret):
    """Vrátí (soubor, stejný_interpret) nebo None."""
    kandidati = existujici.get(normalizuj_nazev(nazev), [])
    interpret = normalizuj_nazev(interpret)
    for jejich, soubor in kandidati:
        if not jejich or interpret in jejich or jejich in interpret:
            return soubor, True
    return (kandidati[0][1], False) if kandidati else None


def popis_nalezu(nalez):
    if not nalez:
        return ""
    soubor, stejny = nalez
    return f"   [JE: {soubor}]" if stejny else f"   [stejný název, jiný interpret: {soubor}]"


# ---------------------------------------------------------------- akordy

_AKORD = re.compile(r"^([A-H])(is|es|s|#|b)?(.*)$")
_JE_AKORD = re.compile(r"^\(?[A-H](is|es|s|#|b)?(m|mi|maj|dim|sus|add|aug|\+|[0-9]|/[0-9]+|/[A-H](is|es|#|b)?)*\)?$")
_NE_AKORD_OK = {"/:", ":/", "|", "||", "-", "–", "(2x)", "2x", "(3x)", "3x", "(4x)", "4x"}  # smí být v řádku s akordy


def akord_tex(akord):
    """Převede akord z webu do zápisu zpěvníku: Am -> Ami, F#m -> F\\guitarSharp{}mi, Eb -> E\\guitarFlat{}."""
    casti = []
    for cast in akord.split("/"):
        m = _AKORD.match(cast)
        if not m:
            casti.append(tex_escape(cast))
            continue
        zaklad, posuv, zbytek = m.groups()
        if posuv == "#":
            posuv = r"\guitarSharp{}"
        elif posuv == "b":
            posuv = r"\guitarFlat{}"
        posuv = posuv or ""
        if zbytek.startswith("m") and not zbytek.startswith("maj") and not zbytek.startswith("mi"):
            zbytek = "mi" + zbytek[1:]
        zbytek = zbytek.replace("#", r"\guitarSharp{}")
        casti.append(zaklad + posuv + zbytek)
    return "/".join(casti)


# ---------------------------------------------------------------- text

_TEX_SPECIALNI = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
                  "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\^{}", "\\": r"\textbackslash{}"}


def tex_escape(text):
    return "".join(_TEX_SPECIALNI.get(c, c) for c in text)


def vloz_akordy(radek, akordy):
    """radek = text, akordy = [(sloupec, akord)]. Vrací řádek v TeXu s \\ch{} na správných místech."""
    useky = []  # střídavě text a akordy
    pozice = 0
    for sloupec, akord in akordy:
        if sloupec < len(radek):
            # akord nad mezerou patří k následující slabice
            while sloupec < len(radek) and radek[sloupec] == " ":
                sloupec += 1
        sloupec = max(sloupec, pozice)
        if sloupec >= len(radek):
            useky.append(("text", radek[pozice:]))
            pozice = len(radek)
            if useky[-1][1] and not useky[-1][1].endswith(" "):
                useky.append(("text", " "))
        else:
            useky.append(("text", radek[pozice:sloupec]))
            pozice = sloupec
        useky.append(("akord", akord))
    useky.append(("text", radek[pozice:]))

    # akordy těsně za sebou (bez textu mezi nimi) do jednoho \ch{A B C}
    sloucene = []
    for druh, obsah in useky:
        if druh == "text" and not obsah.strip() and sloucene and sloucene[-1][0] == "akord":
            continue
        if druh == "akord" and sloucene and sloucene[-1][0] == "akord":
            sloucene[-1] = ("akord", sloucene[-1][1] + [obsah])
        else:
            sloucene.append((druh, [obsah] if druh == "akord" else obsah))
    useky = sloucene

    vystup = ""
    for i, (druh, obsah) in enumerate(useky):
        if druh == "akord":
            vystup += r"\ch{" + " ".join(akord_tex(a) for a in obsah) + "}"
            if i == len(useky) - 1:
                vystup += "{}"  # akord na konci řádku nemá nad čím stát
            continue
        obsah = tex_escape(obsah)
        # \ch{} si bere další znak jako argument - písmena s diakritikou musí být ve složených závorkách
        if i > 0 and useky[i - 1][0] == "akord" and obsah and ord(obsah[0]) > 127:
            obsah = "{" + obsah[0] + "}" + obsah[1:]
        vystup += obsah
    return re.sub(r"(?<=\S) {2,}", " ", vystup)


_ZNACKA_SLOKY = re.compile(r"^(\d+)\s*[.):]\s*")
_ZNACKA_REFRENU = re.compile(r"^(\[(?:Chorus|Refrén|Ref)[^\]]*\]:?|R(?:ef(?:rén)?)?\.?\s*\d*\s*:|R\d*\.|Ref\.?\s*\d*)\s*", re.IGNORECASE)
_ZNACKA_OSTATNI = re.compile(
    r"^(\*+\s*:|\[?(?:Rec(?:itace)?|Předehra|Mezihra|Dohra|Intro|Outro|Solo|Bridge|Coda|Kytara|Instr\w*)\.?\s*\d*\s*\]?\s*:?)\s*",
    re.IGNORECASE)


def parsuj_songtext(pre):
    """Z obsahu <pre> vrátí seznam řádků [(text, [(sloupec, akord)])]."""
    radky = []
    # řádek s akordy: <el class='aline' ...>   <span class='akord'>E</span>  ...\n</el>text řádku
    casti = re.split(r"<el class='aline'[^>]*>(.*?)\n?</el>", pre, flags=re.S)
    # casti = [text, akordy, text, akordy, text, ...]
    for i, cast in enumerate(casti):
        if i % 2 == 1:
            akordova = html.unescape(re.sub(r"<span class='akord'>(.*?)</span>", r"\1", cast))
            akordova = re.sub(r"<[^>]+>", "", akordova)
            akordy, poznamky = [], []
            for m in re.finditer(r"[^\s,;|]+", akordova):
                if _JE_AKORD.match(m.group()):
                    akordy.append((m.start(), m.group()))
                elif m.group() not in "-–":
                    poznamky.append(m.group())  # např. "2x" nebo "/:" v řádku s akordy
            radky.append(("__AKORDY__", akordy, " ".join(poznamky)))
            continue
        text = html.unescape(re.sub(r"<[^>]+>", "", cast))
        kusy = text.split("\n")
        if i + 1 < len(casti) and kusy[-1] == "":
            kusy.pop()  # konec řádku před dalším akordovým řádkem, ne prázdný řádek
        for j, radek in enumerate(kusy):
            if j == 0 and radky and radky[-1][0] == "__AKORDY__":
                # první řádek za akordy patří k nim
                _, akordy, poznamka = radky[-1]
                radky[-1] = ((radek.rstrip() + " " + poznamka).rstrip(), akordy, "")
                continue
            radky.append((radek.rstrip(), [], ""))
    # osamocené akordové řádky (např. předehra) bez textu
    radky = [(p if t == "__AKORDY__" else t, a) for t, a, p in radky]
    return akordy_z_textu(radky)


def akordy_v_textu(radek):
    """Řádek psaný jen akordy jako obyčejný text ("Em D9/6", "/: C F G B :/") -> [(sloupec, akord)], jinak None."""
    akordy = []
    for m in re.finditer(r"[^\s,;]+", radek):
        if _JE_AKORD.match(m.group()):
            akordy.append((m.start(), m.group()))
        elif m.group() not in _NE_AKORD_OK:
            return None
    return akordy or None


def akordy_z_textu(radky):
    """Některé písně mají akordy jen jako text bez HTML značek - přiřadí je k řádku pod nimi."""
    vysledek = []
    i = 0
    while i < len(radky):
        text, akordy = radky[i]
        nalezene = None if akordy else akordy_v_textu(text)
        if nalezene:
            dalsi = radky[i + 1] if i + 1 < len(radky) else ("", [])
            if dalsi[0].strip() and not dalsi[1] and not akordy_v_textu(dalsi[0]):
                vysledek.append((dalsi[0], nalezene))
                i += 2
                continue
            poznamky = " ".join(t for t in text.split() if t in _NE_AKORD_OK)
            vysledek.append((poznamky, nalezene))
        else:
            vysledek.append((text, akordy))
        i += 1
    return vysledek


def preved_na_tex(nazev, interpret, url, radky):
    vystup = [r"\song{" + tex_escape(nazev) + " (" + tex_escape(interpret) + ")}", f"%zdroj: {url}"]
    sloka = []  # řádky aktuální sloky

    def uzavri():
        if sloka:
            vystup.extend(sloka[:-1] and [r + r"\\" for r in sloka[:-1]])
            vystup.append(sloka[-1])
            sloka.clear()

    zacatek = True
    v_mezihre = False  # právě běží sekce jen s akordy (předehra)
    for text, akordy in radky:
        if not text.strip() and not akordy:
            uzavri()
            zacatek = True
            continue
        bez_poznamek = " ".join(t for t in re.sub(_ZNACKA_OSTATNI, "", text.strip()).split() if t not in _NE_AKORD_OK)
        jen_akordy = bool(akordy) and not re.search(r"\w{2}", bez_poznamek, re.U)
        if v_mezihre and not jen_akordy:
            zacatek = True  # text hned za předehrou bez prázdného řádku = nová sloka

        # akordy se vkládají podle sloupců původního řádku, značky (1., R:) se odstraňují až potom
        odsazeni = len(text) - len(text.lstrip())
        holy = text.strip()
        prikaz = None
        for vzor, cmd in ((_ZNACKA_SLOKY, r"\ve{}"), (_ZNACKA_REFRENU, r"\cho{}"), (_ZNACKA_OSTATNI, r"\re{}")):
            m = vzor.match(holy)
            if m:
                prikaz = cmd
                znacka = ""
                if cmd == r"\re{}":
                    znacka = re.sub(r"[\[\]\s:]+$|^\[", "", m.group(1)).replace("]", "") + ":"
                delka = odsazeni + m.end()
                cislo = re.search(r"\d+(?!\s*x)", m.group(1))
                opakovani = re.search(r"\d+\s*x", m.group(1))
                if cmd == r"\cho{}" and (cislo or opakovani):
                    # číslovaný / opakovaný refrén (R2:, 2x R:) - \cho{} umí jen "R:", viz dobry_kafe.tex
                    prikaz = r"\re{}"
                    znacka = (opakovani.group().replace(" ", "") + " " if opakovani else "")
                    znacka += f"R{cislo.group() if cislo else ''}:"
                if cmd == r"\ve{}" and not holy[m.end():].strip():
                    text = text + " " * (delka - len(text)) + f"= {m.group(1)}."  # samotné "1." = opakuj 1. sloku
                break
        if prikaz is None:
            delka = odsazeni
            znacka = ""
            if zacatek:
                prikaz = r"\ve{}"

        zbytek = text[delka:].rstrip()
        if jen_akordy:
            # řádek jen s akordy (předehra, mezihra) - zapsat jako seznam akordů, viz kutil.tex
            radek = r"{\footnotesize\textbf{" + " ".join(akord_tex(a) for _, a in akordy) + "}}"
            if "/:" in zbytek and ":/" in zbytek:
                radek = "/: " + radek + " :/"
                zbytek = zbytek.replace("/:", "").replace(":/", "")
            if zbytek.strip():
                radek += " " + tex_escape(zbytek.strip())
            if prikaz == r"\ve{}" and not znacka and not _ZNACKA_SLOKY.match(holy):
                prikaz = r"\re{}"
        else:
            posunute = [(max(s - delka, 0), a) for s, a in akordy]
            radek = vloz_akordy(zbytek, posunute)

        if prikaz:
            uzavri()
            vystup.append("")
            vystup.append(r"\re{" + tex_escape(znacka) + "}" if znacka else prikaz)
            if radek.strip():
                sloka.append(radek)
            elif prikaz == r"\cho{}":
                pass  # samotné "R:" = opakování refrénu
        elif radek.strip():
            sloka.append(radek)
        if prikaz:
            v_mezihre = jen_akordy and prikaz == r"\re{}"
        zacatek = False

    uzavri()
    vystup += ["", r"\esong{}", ""]
    tex = re.sub(r"\n{3,}", "\n\n", "\n".join(vystup))
    # stejná mezihra dvakrát za sebou -> jednou s (2x)
    return re.sub(r"(\\re\{\}\n(\{\\footnotesize\\textbf\{[^\n]*\}\}))\n\n\\re\{\}\n\2\n", r"\1 (2x)\n", tex)


# ---------------------------------------------------------------- web

def seznam_interpreta(slug):
    """Vrátí (interpret, {song: (název, má_akordy)})."""
    stranka = stahni(f"{WEB}/{slug}")
    m = re.search(r"<title>(.*?) : akordy a texty", stranka)
    if not m:
        raise ValueError(f"interpret '{slug}' na {WEB} neexistuje")
    interpret = html.unescape(m.group(1)).strip()
    # jen sekce A-Z; v sekci "na albech" bývá u všech písní "akordy a text", i když akordy nemají
    az = re.search(r"<small>A - Z</small>(.*?)<small>Chrolonogicky", stranka, re.S)
    if az:
        stranka = az.group(1)
    pisne = {}
    for m in re.finditer(r'<a title="([^"]*?) (akordy a )?text písně" href="/' + re.escape(slug) + r'/([^"]+)"', stranka):
        nazev, s_akordy, song = m.groups()
        nazev = html.unescape(nazev)
        pisne.setdefault(song, (nazev, bool(s_akordy)))
    return interpret, pisne


_KYTARY_SEKCE = {"verse": "1.", "chorus": "R:", "intro": "Intro:", "interlude": "Mezihra:",
                 "bridge": "Bridge:", "ending": "Dohra:", "solo": "Solo:"}


def stahni_pisen_kytary(url):
    """akordy.kytary.cz - akordy jsou přímo v textu, sekce mají data-type (verse, chorus, ...)."""
    stranka = stahni(url)
    titulek = html.unescape(re.search(r"<title>(.*?) \| Akordy", stranka).group(1))
    interpret, nazev = (s.strip() for s in titulek.split(" - ", 1))
    list_ = stranka.split('class="smartchordsheet', 1)[1].split('class="used-chords', 1)[0]
    sekce = re.findall(r'<div class="scs-section" data-type="(\w+)">(.*?)(?=<div class="scs-section"|$)', list_, re.S)
    radky = []
    for druh, obsah in sekce:
        if druh not in _KYTARY_SEKCE and druh != "tab":
            print(f"  pozor: neznámý typ sekce '{druh}', beru jako sloku")
        if druh == "tab":
            continue  # tabulatury do zpěvníku nedáváme
        prvni = True
        for radek in re.findall(r"<div>(.*?)</div>", obsah, re.S):
            text, akordy = "", []
            for kus in re.split(r'(<span class="scs-chord">.*?</span></span></span>)', radek):
                if kus.startswith('<span class="scs-chord">'):
                    akordy.append((len(text), html.unescape(re.sub(r"<[^>]+>", "", kus))))
                else:
                    text += html.unescape(re.sub(r"<[^>]+>", "", kus))
            # značka sekce na první řádek; řádek jen s akordy necháme bez značky, ať z něj je mezihra
            if prvni and (text.strip() or druh not in ("verse", "chorus")):
                znacka = _KYTARY_SEKCE.get(druh, "1.") + " "
                text = znacka + text
                akordy = [(s + len(znacka), a) for s, a in akordy]
            prvni = False
            radky.append((text, akordy))
        radky.append(("", []))
    return nazev, interpret, preved_na_tex(nazev, interpret, url, akordy_z_textu(radky))


def stahni_pisen(cesta):
    if "kytary.cz" in cesta:
        return stahni_pisen_kytary(cesta)
    cesta = cesta.replace(WEB, "").strip("/")
    url = f"{WEB}/{cesta}"
    stranka = stahni(url)
    m = re.search(r'<div id="songtext">\s*<pre>(.*?)</pre>', stranka, re.S)
    if not m:
        raise ValueError(f"na stránce {url} není text písně")
    nazev = html.unescape(re.search(r"<h1><a [^>]*>(.*?)</a></h1>", stranka).group(1)).strip()
    interpret = html.unescape(re.search(r'<h2 class="pull-right"><a [^>]*>(.*?)</a></h2>', stranka).group(1)).strip()
    radky = parsuj_songtext(m.group(1))
    if not any(a for _, a in radky):
        print(f"  pozor: {nazev} nemá akordy")
    return nazev, interpret, preved_na_tex(nazev, interpret, url, radky)


def uloz(nazev, interpret, tex, prepsat, nahled):
    if nahled:
        print(tex)
        return
    soubor = SLOZKA / nazev_souboru(nazev)
    if soubor.exists() and not prepsat:
        soubor = SLOZKA / nazev_souboru(f"{nazev} {interpret}")
    if soubor.exists() and not prepsat:
        print(f"  {soubor.name} už existuje, přeskakuji (--prepsat pro přepsání)")
        return
    soubor.write_text(tex, encoding="utf-8")
    print(f"  uloženo: {soubor.name}")


def main(argv):
    volby = {a for a in argv if a.startswith("--")}
    args = [a for a in argv if not a.startswith("--")]
    if len(args) < 2 or args[0] not in ("seznam", "stahni"):
        print(__doc__)
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    existujici = existujici_pisne()

    if args[0] == "seznam":
        for slug in args[1:]:
            interpret, pisne = seznam_interpreta(slug)
            print(f"{interpret} ({slug}): {len(pisne)} písní, {sum(a for _, a in pisne.values())} s akordy")
            for song, (nazev, s_akordy) in sorted(pisne.items()):
                nalez = najdi_ve_zpevniku(existujici, nazev, interpret)
                print(f"  {'*' if s_akordy else ' '} {slug}/{song:45} {nazev}" + popis_nalezu(nalez))
        return 0

    cesty = []
    for arg in args[1:]:
        if "--vse" in volby:
            interpret, pisne = seznam_interpreta(arg)
            for song, (nazev, s_akordy) in sorted(pisne.items()):
                nalez = najdi_ve_zpevniku(existujici, nazev, interpret)
                if s_akordy and not (nalez and nalez[1]):
                    cesty.append(f"{arg}/{song}")
        else:
            cesty.append(arg)

    for cesta in cesty:
        print(cesta)
        try:
            nazev, interpret, tex = stahni_pisen(cesta)
        except Exception as e:  # jedna vadná stránka nemá shodit celé stahování
            print(f"  CHYBA: {e}")
            continue
        nalez = najdi_ve_zpevniku(existujici, nazev, interpret)
        if nalez:
            print(f"  pozor:{popis_nalezu(nalez)}")
            if nalez[1] and not volby & {"--prepsat", "--nahled"}:
                print("  přeskakuji (--prepsat pro přepsání)")
                continue
        uloz(nazev, interpret, tex, "--prepsat" in volby, "--nahled" in volby)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
