import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CHANNEL = "godfreddy"
YEAR = 2026
SCHEMA_VERSION = 6
TZ_OFFSET_HOURS = -6  # Hora CDMX (GMT-6)
RAW_CACHE_DIR = Path("raw_logs_cache")
OUTPUT_DATA_FILE = Path("data_2026.json")
OUTPUT_USERS_FILE = Path("users_2026.json")

USER_AGENT = "GoDFreddY-Rewind-2026/6.0 (https://github.com/fandegodfreddy/godfreddy-rewind)"
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# Bots excluidos de rankings, frases y emotes
BOTS = {
    "nightbot", "streamelements", "streamlabs", "moobot", "fossabot",
    "wizebot", "soundalerts", "botrixoficial", "botrix", "commanderroot",
    "kofistreambot", "creatisbot", "sery_bot", "pokemoncommunitygame",
    "dixperbot", "tangiabot", "songlistbot", "stay_hydrated_bot",
    "own3d", "thepositivebot", "supibot", "pajbot", "anotherttvviewer",
    "frostytoolsdotcom", "drapsnatt", "streamstickers", "blerp",
    "soybotfreddy",
}

# Si quitaste algun emote de 7TV en 2026 y quieres contarlo igual:
# {"name": "NombreExacto", "url": "https://cdn.7tv.app/emote/ID/2x.webp", "id": "ID"}
EXTRA_EMOTES = []

# Emotes globales conocidos de Twitch/BTTV/FFZ para que no se cuelen en frases
TWITCH_GLOBAL_EMOTES = {
    "DinoDance", "NotLikeThis", "BigSad", "Kappa", "KappaPride", "KappaClaus",
    "PogChamp", "LUL", "BibleThump", "Keepo", "Kreygasm", "ResidentSleeper",
    "WutFace", "FailFish", "4Head", "PJSalt", "SwiftRage", "BabyRage",
    "DansGame", "EleGiggle", "HeyGuys", "Jebaited", "VoHiYo", "SeemsGood",
    "CoolStoryBob", "DoritosChip", "FrankerZ", "TriHard", "cmonBruh",
    "PepeLaugh", "Sadge", "KEKW", "OMEGALUL", "LULW", "catJAM", "catRave",
    "peepoHappy", "peepoSad", "peepoClap", "peepoLeave", "peepoArrive",
    "monkaS", "monkaW", "monkaEyes", "FeelsBadMan", "FeelsGoodMan",
    "FeelsStrongMan", "FeelsDankMan", "FeelsOkayMan", "FeelsRainMan",
    "POGGERS", "NODDERS", "NOPERS", "modCheck", "ModCheck", "Bedge",
    "Madge", "SadCat", "GIGACHAD", "ICANT", "CAUGHT", "SCHIZO", "AYAYA",
    "DonoWall", "Copege", "Copium", "Hopium", "PauseChamp", "WeirdChamp",
    "Okayge", "Gladge", "Susge", "Smoge", "Prayge", "Despair", "Clueless",
    "AlienDance", "RatJAM", "PartyParrot", "SabaPing", "StinkyCheese",
    "PowerUpL", "PowerUpR", "GlitchCat", "CurseLit", "KomodoHype",
    "PopNemo", "GivePLZ", "TakeNRG", "PixelBob", "BloodTrail", "OpieOP",
    "BatChest", "forsenCD", "BigBrother", "BrokeBack", "CoolCat", "DendiFace",
    "HumbleLife", "MVGame", "OSFrog", "Poooound", "PunOko", "RaccAttack",
    "RalpherZ", "SeriousSloth", "ShadyLulu", "SMOrc", "SoonerLater",
    "TooSpicy", "UncleNox", "WTRuck", "BOP", "YEP", "NOPE", "Aware",
    "AWARE", "PepeHands", "PogU", "Pog", "KEKL", "HYPERS", "pepeD",
    "pepeJAM", "COPIUM", "HOPIUM", "EZ", "Clap", "WICKED", "Pepega",
    "5Head", "Weirdge", "OkayChamp", "catKiss", "HUGGIES", "NOWAYING",
    "NOWAY", "WaitWhat", "LULUL", "Cheer", "PrideHeart", "TwitchUnity",
    "TwitchLit", "VirtualHug", "CarlSmile", "ChefFrank", "StinkyGlitch",
    "BlackLivesMatter", "GayPride", "TransgenderPride", "BisexualPride",
    "LesbianPride", "PansexualPride", "AsexualPride", "NonBinaryPride",
}

COMMON_ES_WORDS = {
    "no", "si", "un", "una", "uno", "unos", "unas", "es", "el", "la", "los", "las",
    "de", "del", "en", "y", "a", "o", "mi", "tu", "su", "te", "me", "se", "le", "les",
    "nos", "que", "por", "para", "con", "sin", "mas", "ya", "pero", "como", "solo",
    "muy", "bien", "mal", "todo", "nada", "algo", "hay", "fue", "son", "ser", "ver",
    "ir", "dar", "tan", "ni", "sus", "mis", "tus", "esa", "ese", "eso", "esta", "este",
    "esto", "aqui", "alla", "hoy", "ayer", "siempre", "nunca", "oh", "yo", "al", "lo",
    "chad", "hermano", "casa", "tio", "meme", "temazo", "pan", "canela", "niño",
    "dias", "noche", "tarde", "hola", "buenas", "dios", "puro", "real", "true",
    "wait", "stop", "yes", "wow", "rip", "f", "w", "l", "gg", "ok", "dale", "va",
}

LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})\] #\S+ ([^:]+): (.*)$")
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
EDGE_PUNCT_RE = re.compile(r"^[\s.,;:!?¿¡\"'()\[\]{}<>\-_*~`]+|[\s.,;:!?¿¡\"'()\[\]{}<>\-_*~`]+$")
WORD_ALPHA_RE = re.compile(r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ]{2,}")
MULTI_SPACE_RE = re.compile(r"\s+")
STRETCHED_CHAR_RE = re.compile(r"^(.)\1{2,}$")
INTERNAL_CAMEL_RE = re.compile(r"[a-z][A-Z]")
GENERIC_STRETCH_RE = re.compile(
    r"^(?:h?o+l+a+[sz]?|b+u+e+n+a+s+|w+e+n+a+s+|s+i+|n+o+|o+k+a*y*|o+k+e+y*|g+g+s*|f+|"
    r"a+h+|e+h+|o+h+|u+h+|m+m+|z+|b+y+e+|c+h+a+o+|a+d+i+o+s+|u+w+u+|o+w+o+|h+e+y+|h+i+|b+r+u+h+)$",
    re.IGNORECASE,
)

LAUGH_PATTERNS = [
    re.compile(r"^x+d+$", re.IGNORECASE),
    re.compile(r"^d{2,}x+$", re.IGNORECASE),
    re.compile(r"^(?:a?(?:ja){2,}j?a?|(?=.*j)(?=.*a)[aj]{4,})$", re.IGNORECASE),
    re.compile(r"^(?:e?(?:je){2,}j?e?|i?(?:ji){2,}j?i?)$", re.IGNORECASE),
    re.compile(r"^(?:s?(?:js){2,}j?s?|(?:sj){2,}s?j?|s?(?:ks){2,}k?s?)$", re.IGNORECASE),
    re.compile(r"^a?(?:ha){2,}h?a?$", re.IGNORECASE),
    re.compile(r"^(?:lo+l+|l+m+a+o+|lmfao+|rofl+)$", re.IGNORECASE),
    re.compile(r"^(?:kekw*|kekl)$", re.IGNORECASE),
    re.compile(r"^(?:l+u+l+w*|omegalul)$", re.IGNORECASE),
]

# Saludos y palabras/frases genericas excluidas ("meme", "y ya" y "temazo" SE MANTIENEN)
GENERIC_PHRASES = {
    "anime", "bruh", "bruhh", "bruhhh",
    "hola", "ola", "holis", "holaa", "buenas", "wenas", "buenos", "hey", "hello", "alo",
    "hola chat", "ola chat", "buenas chat", "wenas chat", "hola freddy", "buenas freddy",
    "hola a todos", "buenas a todos", "buenos dias", "buenas tardes", "buenas noches",
    "buen dia", "buena noche", "hola godfreddy", "buenas godfreddy", "hola banda",
    "bye", "adios", "chao", "chau", "nos vemos", "hasta luego", "hasta mañana",
    "bye chat", "adios chat", "chao chat", "chau chat", "hasta pronto", "cuidense",
    "feliz año", "feliz año nuevo", "feliz navidad", "buenas noches chat", "buenos dias chat",
    "si", "no", "ok", "okay", "okey", "oki", "dale", "va", "vale", "sip", "nop", "simon",
    "claro", "obvio", "obviamente", "cierto", "verdad", "exacto", "total", "real", "true",
    "false", "fact", "facts", "facto", "factos", "literal", "same", "igual", "bueno",
    "bien", "mal", "mejor", "peor", "malo", "mala", "buena", "gracias", "grax", "ty",
    "de nada", "por favor", "porfa", "pls", "plis", "perdon", "sorry", "disculpa", "salud",
    "ntp", "tqm", "besos", "abrazos", "listo", "hecho", "aja", "nel", "chi", "nah",
    "yep", "yup", "nope", "nice", "cool", "god", "top", "wtf", "idk", "brb", "afk", "rip",
    "amen", "porfis", "alv", "nmms", "no mames", "watafak", "verga", "vrga", "ptm", "ctm",
    "bro", "broo", "amigo", "amiga", "mano", "man", "wey", "we", "pana", "compa", "chat",
    "freddy", "godfreddy", "gracias freddy", "te quiero", "te amo", "muy bien", "todo bien",
    "que bien", "que mal", "que paso", "que tal", "como estas", "ya llegue", "ya volvi",
    "aqui estoy", "me voy", "yo si", "yo no", "yo igual", "yo tambien", "no se", "ya se",
    "ni idea", "tal vez", "quizas", "puede ser", "a ver", "es verdad", "es cierto",
    "por que", "para que", "y si", "y no", "o no", "que", "cual", "quien", "como", "cuando",
    "donde", "cuanto", "cuantos", "pero", "porque", "aunque", "entonces", "luego", "ahora",
    "antes", "despues", "hoy", "ayer", "mañana", "siempre", "nunca", "nada", "todo", "algo",
    "aqui", "alla", "eso", "esto", "esta", "este", "ese", "esa", "ellos", "ellas", "nosotros",
    "uno", "dos", "tres", "mas", "menos", "muy", "solo", "tan", "ya", "aun", "todavia",
    "tambien", "tampoco", "otro", "otra", "otros", "otras", "mismo", "misma", "poco", "mucho",
    "muchos", "muchas", "nadie", "alguien", "sin", "con", "por", "para", "del", "las", "los",
    "una", "unos", "unas", "sus", "mis", "tus", "soy", "eres", "era", "fue", "son",
    "hay", "voy", "vas", "van", "estoy", "estan", "puedo", "puede", "tengo", "tiene",
    "hace", "dice", "dijo", "mira", "oye", "vamos", "espera", "f en el chat", "oof",
    "uff", "ay", "uy", "ayuda", "cuidado", "silencio", "calma", "basta", "pausa", "ya basta",
    "que haces", "que onda", "que pedo", "a poco", "en serio", "de verdad", "oh no", "no puede ser",
    "que bueno", "que malo", "que loco", "que miedo", "que risa", "que pena", "que triste",
    "ni modo", "por si acaso", "la verdad", "de hecho", "o sea", "al fin", "por fin", "ya era hora",
    "hola a todo el chat", "hola de nuevo", "volvi", "llegue", "presente", "uwu", "owo",
    "basado", "epico", "brutal", "tremendo", "increible", "horrible", "terrible", "genial",
    "perfecto", "sigue", "sigue asi", "vamos chat", "grande freddy", "grande", "crack",
    "tienes razon", "tienen razon", "si es", "no es", "no creo", "si creo", "creo que si",
    "creo que no", "no manches", "no te creo", "no inventes", "ya me voy", "me dormi",
    "perdi", "gane", "venga", "andale", "animo", "suerte", "exito", "bendiciones",
    "saludos", "un saludo", "saluda", "saludame", "pon", "quita", "cambia", "sube", "baja",
    "repite", "otra vez", "siguiente", "next", "skip", "pause", "play", "stop",
}

MONTH_NAMES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]

PHRASE_BUCKETS = ("1", "2", "3", "4+")
PHRASES_PER_BUCKET = 40
GLOBAL_EMOTE_TOP_N = 100
USER_PHRASE_MAX_LEN = 64
MSG_SNIPPET_MAX_LEN = 95


def http_get_bytes(url: str, timeout: int = 25, retries: int = 2):
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(), resp.status
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, 404
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                retry_after = e.headers.get("Retry-After") if e.headers else None
                wait = min(max(float(retry_after), 1.0), 10.0) if (retry_after and retry_after.isdigit()) else 1.5 * (attempt + 1)
                time.sleep(wait)
                continue
            return None, e.code
        except Exception:
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            return None, 0
    return None, 0


def http_get_json(url: str, timeout: int = 20):
    raw, status = http_get_bytes(url, timeout=timeout, retries=2)
    if raw and status == 200:
        try:
            return json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            return None
    return None


def get_channel_info():
    info = {
        "login": CHANNEL,
        "displayName": "GoDFreddY",
        "id": None,
        "avatarUrl": None,
        "loggedDays": [],
    }

    zonian = http_get_json(f"https://logs.zonian.dev/api/{CHANNEL}")
    if zonian:
        ch = (zonian.get("request") or {}).get("channel") or {}
        if ch.get("id"):
            info["id"] = str(ch["id"])
        logged = ((zonian.get("loggedData") or {}).get("list")) or []
        for entry in logged:
            try:
                y, m, d = int(entry["year"]), int(entry["month"]), int(entry["day"])
                if y == YEAR:
                    info["loggedDays"].append(date(y, m, d))
            except Exception:
                continue

    lurk = http_get_json(f"https://api.lurkology.com/v1/channels/{CHANNEL}")
    if lurk:
        if lurk.get("id") and not info["id"]:
            info["id"] = str(lurk["id"])
        if lurk.get("displayName"):
            info["displayName"] = lurk["displayName"]
        if lurk.get("avatarUrl"):
            info["avatarUrl"] = lurk["avatarUrl"]

    if not info["id"] or not info["avatarUrl"]:
        ivr = http_get_json(f"https://api.ivr.fi/v2/twitch/user?login={CHANNEL}")
        if isinstance(ivr, list) and ivr:
            u = ivr[0]
            if u.get("id") and not info["id"]:
                info["id"] = str(u["id"])
            if u.get("displayName") and info["displayName"] == "GoDFreddY":
                info["displayName"] = u["displayName"]
            if u.get("logo") and not info["avatarUrl"]:
                info["avatarUrl"] = u["logo"]

    return info


def get_7tv_emotes(twitch_id: str | None):
    channel_emotes = {}
    global_emotes = {}
    set_name = None

    if twitch_id:
        data = http_get_json(f"https://7tv.io/v3/users/twitch/{twitch_id}")
        if data:
            emote_set = data.get("emote_set") or {}
            set_name = emote_set.get("name")
            for em in emote_set.get("emotes") or []:
                eid = em.get("id")
                name = em.get("name")
                if eid and name:
                    channel_emotes[name] = {
                        "id": eid,
                        "name": name,
                        "url": f"https://cdn.7tv.app/emote/{eid}/2x.webp",
                        "isGlobal": False,
                    }

    for extra in EXTRA_EMOTES:
        if extra.get("name") and extra["name"] not in channel_emotes:
            channel_emotes[extra["name"]] = {
                "id": extra.get("id", ""),
                "name": extra["name"],
                "url": extra.get("url", ""),
                "isGlobal": False,
            }

    gdata = http_get_json("https://7tv.io/v3/emote-sets/global")
    if gdata:
        for em in gdata.get("emotes") or []:
            eid = em.get("id")
            name = em.get("name")
            if eid and name and name not in channel_emotes:
                global_emotes[name] = {
                    "id": eid,
                    "name": name,
                    "url": f"https://cdn.7tv.app/emote/{eid}/2x.webp",
                    "isGlobal": True,
                }

    return channel_emotes, global_emotes, set_name


def get_other_platform_emotes(twitch_id: str | None) -> set[str]:
    """Obtiene nombres de emotes BTTV, FFZ y Twitch para no ensuciar la lista de frases."""
    names = set(TWITCH_GLOBAL_EMOTES)

    bttv_g = http_get_json("https://api.betterttv.net/3/cached/emotes/global")
    if isinstance(bttv_g, list):
        for em in bttv_g:
            code = em.get("code")
            if code:
                names.add(code)

    ffz_g = http_get_json("https://api.frankerfacez.com/v1/set/global")
    if isinstance(ffz_g, dict):
        for s in (ffz_g.get("sets") or {}).values():
            for em in (s.get("emoticons") or []):
                n = em.get("name")
                if n:
                    names.add(n)

    if twitch_id:
        bttv_c = http_get_json(f"https://api.betterttv.net/3/cached/users/twitch/{twitch_id}")
        if isinstance(bttv_c, dict):
            for key in ("channelEmotes", "sharedEmotes"):
                for em in (bttv_c.get(key) or []):
                    code = em.get("code")
                    if code:
                        names.add(code)

        ffz_c = http_get_json(f"https://api.frankerfacez.com/v1/room/id/{twitch_id}")
        if isinstance(ffz_c, dict):
            for s in (ffz_c.get("sets") or {}).values():
                for em in (s.get("emoticons") or []):
                    n = em.get("name")
                    if n:
                        names.add(n)

    tw_c = http_get_json(f"https://api.ivr.fi/v2/twitch/emotes/channel?login={CHANNEL}")
    if isinstance(tw_c, dict):
        for s in (tw_c.get("emoteSets") or []):
            for em in (s.get("emotes") or []):
                code = em.get("code")
                if code:
                    names.add(code)
    elif isinstance(tw_c, list):
        for s in tw_c:
            if isinstance(s, dict):
                for em in (s.get("emotes") or []):
                    code = em.get("code")
                    if code:
                        names.add(code)

    return {n for n in names if n.lower() not in COMMON_ES_WORDS}


def fetch_user_profiles(logins: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Consulta best-effort de colores reales y avatares de Twitch para el Top de usuarios."""
    colors: dict[str, str] = {}
    avatars: dict[str, str] = {}
    batch_size = 25
    for i in range(0, len(logins), batch_size):
        chunk = [u for u in logins[i:i + batch_size] if u]
        if not chunk:
            continue
        q = urllib.parse.quote(",".join(chunk), safe=",")
        data = http_get_json(f"https://api.ivr.fi/v2/twitch/user?login={q}", timeout=15)
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                login = str(item.get("login") or "").lower()
                cc = str(item.get("chatColor") or "")
                logo = str(item.get("logo") or "")
                if login and HEX_COLOR_RE.match(cc):
                    colors[login] = cc
                if login and logo.startswith("https://"):
                    avatars[login] = logo
        time.sleep(0.2)
    return colors, avatars


def load_or_fetch_day(d: date, today_utc: date) -> str:
    RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = RAW_CACHE_DIR / f"{d.isoformat()}.txt.gz"
    is_recent = d >= (today_utc - timedelta(days=1))

    if cache_path.exists() and not is_recent:
        try:
            with gzip.open(cache_path, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            pass

    urls = [
        f"https://logs.cyex.app/channel/{CHANNEL}/{d.year}/{d.month}/{d.day}",
        f"https://logs.twitchmetrics.xyz/channel/{CHANNEL}/{d.year}/{d.month}/{d.day}",
    ]

    text = None
    got_404 = False
    for url in urls:
        raw, status = http_get_bytes(url, timeout=25, retries=2)
        if status == 200 and raw is not None:
            text = raw.decode("utf-8", errors="replace")
            break
        if status == 404:
            got_404 = True
        time.sleep(0.15)

    time.sleep(0.10)

    if text is None:
        if got_404 and not is_recent:
            with gzip.open(cache_path, "wt", encoding="utf-8") as f:
                f.write("")
            return ""
        if cache_path.exists():
            try:
                with gzip.open(cache_path, "rt", encoding="utf-8", errors="replace") as f:
                    return f.read()
            except Exception:
                pass
        return ""

    with gzip.open(cache_path, "wt", encoding="utf-8") as f:
        f.write(text)
    return text


def strip_accents(s: str) -> str:
    return (
        s.replace("á", "a").replace("é", "e").replace("í", "i")
        .replace("ó", "o").replace("ú", "u").replace("ü", "u")
        .replace("Á", "a").replace("É", "e").replace("Í", "i")
        .replace("Ó", "o").replace("Ú", "u").replace("Ü", "u")
    )


def truncate_snippet(text: str, max_len: int = MSG_SNIPPET_MAX_LEN) -> str:
    """Trunca por limite de palabra para no cortar emotes de 7TV a la mitad."""
    if len(text) <= max_len:
        return text
    limit = max(1, max_len - 3)
    cut = text[:limit]
    if limit < len(text) and not text[limit].isspace():
        sp = cut.rfind(" ")
        if sp >= max(1, int(limit * 0.4)):
            cut = cut[:sp]
    cut = cut.rstrip(" ,;:.")
    if not cut:
        cut = text[:limit].rstrip()
    return cut + "..."


def is_laugh_token(token: str) -> bool:
    clean = token.strip(".,;:!?¡¿()[]{}\"'*~`")
    if not clean or len(clean) < 2:
        return False
    return any(rx.match(clean) for rx in LAUGH_PATTERNS)


def extract_phrase(msg_strip: str, non_emote_tokens: list[str]):
    if not msg_strip or msg_strip.startswith(("!", "/")):
        return None
    if not non_emote_tokens:
        return None

    clean_words = []
    for tok in non_emote_tokens:
        if tok.startswith("@") and len(non_emote_tokens) <= 2:
            return None
        w = EDGE_PUNCT_RE.sub("", tok)
        if w:
            clean_words.append(w)

    if not (1 <= len(clean_words) <= 18):
        return None

    if len(clean_words) >= 2 and len({w.lower() for w in clean_words}) == 1:
        return None

    alpha_words = [w for w in clean_words if WORD_ALPHA_RE.search(w)]
    if not alpha_words:
        return None

    norm = MULTI_SPACE_RE.sub(" ", " ".join(w.lower() for w in clean_words)).strip()
    norm_no_acc = strip_accents(norm)

    if not (3 <= len(norm) <= 120):
        return None
    if norm in GENERIC_PHRASES or norm_no_acc in GENERIC_PHRASES:
        return None
    if norm.startswith("hoy vemos") and ("hora cdmx" in norm or "viernes" in norm or "lunes" in norm):
        return None

    if len(clean_words) == 1:
        w_orig = clean_words[0]
        w0 = norm_no_acc
        if STRETCHED_CHAR_RE.match(w0) or GENERIC_STRETCH_RE.match(w0):
            return None
        if INTERNAL_CAMEL_RE.search(w_orig):
            return None
        if not re.match(r"^[a-zñáéíóúü]{3,28}$", norm):
            return None

    disp = MULTI_SPACE_RE.sub(" ", " ".join(clean_words)).strip()
    return norm, disp


def pretty_phrase(text: str) -> str:
    if len(text) >= 6 and text.isupper():
        low = text.lower()
        return low[0].upper() + low[1:]
    return text


def phrase_bucket_key(word_count: int) -> str:
    if word_count <= 1:
        return "1"
    if word_count == 2:
        return "2"
    if word_count == 3:
        return "3"
    return "4+"


def format_phrase_entry(norm: str, cnt: int, uc: int, phrase_displays: dict[str, str]) -> dict:
    return {
        "text": pretty_phrase(phrase_displays.get(norm, norm)),
        "count": cnt,
        "uniqueUsers": uc,
        "wordCount": len(norm.split()),
    }


def assign_user_title(rank: int, msgs: int, streak: int, avg_words: float, emote_ratio: float, peak_tod: int) -> str:
    if rank <= 3:
        return "Leyenda del chat"
    if rank <= 10:
        return "Pilar de la comunidad"
    if streak >= 60:
        return "Incondicional"
    if msgs >= 100 and avg_words >= 9.0:
        return "Escritor de biblias"
    if msgs >= 80 and emote_ratio >= 0.85:
        return "Alma de 7TV"
    if msgs >= 40 and peak_tod == 0:
        return "Búho nocturno"
    if msgs >= 40 and peak_tod == 1:
        return "Madrugador fiel"
    if msgs >= 150:
        return "Voz frecuente"
    if msgs >= 30:
        return "Parte de la banda"
    if msgs >= 5:
        return "Presencia estelar"
    return "Pasó a saludar"


def main():
    force = "--force" in sys.argv
    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()

    if not force and today_utc >= date(YEAR + 1, 1, 2) and OUTPUT_DATA_FILE.exists() and OUTPUT_USERS_FILE.exists():
        try:
            existing = json.loads(OUTPUT_DATA_FILE.read_text(encoding="utf-8"))
            if existing.get("isComplete") and existing.get("schemaVersion") == SCHEMA_VERSION:
                print(f"Rewind {YEAR} ya esta cerrado y completo. Nada que actualizar.")
                return
        except Exception:
            pass

    print(f"Obteniendo info del canal {CHANNEL}...")
    info = get_channel_info()
    channel_emotes, global_emotes, emote_set_name = get_7tv_emotes(info["id"])
    other_emotes = get_other_platform_emotes(info["id"])
    print(f"Emotes 7TV canal: {len(channel_emotes)} | Globales 7TV: {len(global_emotes)} | Otros excluidos de frases: {len(other_emotes)}")

    end_date = min(today_utc, date(YEAR, 12, 31))
    start_date = date(YEAR, 1, 1)

    if info["loggedDays"]:
        day_set = {d for d in info["loggedDays"] if start_date <= d <= end_date}
        for offset in (0, 1):
            cand = end_date - timedelta(days=offset)
            if start_date <= cand <= end_date:
                day_set.add(cand)
        days_list = sorted(day_set)
    else:
        days_list = []
        cur = start_date
        while cur <= end_date:
            days_list.append(cur)
            cur += timedelta(days=1)

    print(f"Procesando {len(days_list)} dias de {YEAR} ({start_date} a {end_date})...")

    uid_map: dict[str, int] = {}
    uid_login: list[str] = []
    uid_display: list[str] = []

    def get_uid(login: str, display: str) -> int:
        uid = uid_map.get(login)
        if uid is None:
            uid = len(uid_login)
            uid_map[login] = uid
            uid_login.append(login)
            uid_display.append(display)
        else:
            uid_display[uid] = display
        return uid

    total_messages = 0
    bot_messages = 0
    streamer_messages = 0
    total_words = 0

    user_msgs = Counter()
    user_words = Counter()
    user_active_days = Counter()
    user_last_ord: dict[int, int] = {}
    user_cur_streak: dict[int, int] = {}
    user_max_streak: dict[int, int] = {}
    user_best_day: dict[int, tuple[str, int]] = {}
    user_first_msg: dict[int, tuple[str, str]] = {}
    user_last_msg: dict[int, tuple[str, str]] = {}
    user_tod: dict[int, list[int]] = {}
    user_ch_emote_uses = Counter()

    user_phrases: dict[int, Counter] = {}
    up_entry_count = 0
    next_up_prune = 1_000_000

    ch_emote_totals = Counter()
    gl_emote_totals = Counter()
    ch_emote_users: dict[str, Counter] = defaultdict(Counter)
    gl_emote_users: dict[str, Counter] = defaultdict(Counter)

    daily_counts = Counter()
    month_counts = [0] * 12

    phrase_counts = Counter()
    phrase_first_user: dict[str, int] = {}
    phrase_multi_users: dict[str, set[int]] = {}
    phrase_displays: dict[str, str] = {}

    first_message = None
    last_log_date = None

    for idx, d in enumerate(days_list, start=1):
        content = load_or_fetch_day(d, today_utc)
        if idx % 30 == 0 or idx == len(days_list):
            print(f"  Progreso: {idx}/{len(days_list)} dias ({d.isoformat()})")
        if not content:
            continue

        day_ord_default = d.toordinal()
        day_user_counts: dict[str, Counter] = defaultdict(Counter)

        for line in content.splitlines():
            m = LINE_RE.match(line.strip())
            if not m:
                continue
            d_str, t_str, raw_user, msg = m.groups()
            if not d_str.startswith(f"{YEAR}-"):
                continue
            user = raw_user.strip().lower()
            if not user:
                continue
            if user in BOTS:
                bot_messages += 1
                continue

            msg_strip = msg.strip()
            last_log_date = d_str
            total_messages += 1
            daily_counts[d_str] += 1

            try:
                month_idx = int(d_str[5:7]) - 1
                utc_hour = int(t_str[0:2])
                local_hour = (utc_hour + TZ_OFFSET_HOURS) % 24
                if 0 <= month_idx < 12:
                    month_counts[month_idx] += 1
                tod_bucket = local_hour // 6
            except Exception:
                tod_bucket = 3

            uid = None
            if user == CHANNEL:
                streamer_messages += 1
            else:
                display = raw_user.strip()
                uid = get_uid(user, display)
                user_msgs[uid] += 1
                day_user_counts[d_str][uid] += 1

                snippet = truncate_snippet(msg_strip, MSG_SNIPPET_MAX_LEN)
                if uid not in user_first_msg:
                    user_first_msg[uid] = (d_str, snippet)
                user_last_msg[uid] = (d_str, snippet)

                if first_message is None:
                    first_message = {
                        "date": d_str,
                        "timeUtc": t_str,
                        "user": display,
                        "login": user,
                        "text": msg_strip,
                    }

                tod_arr = user_tod.get(uid)
                if tod_arr is None:
                    tod_arr = [0, 0, 0, 0]
                    user_tod[uid] = tod_arr
                tod_arr[tod_bucket] += 1

                last_ord = user_last_ord.get(uid)
                if last_ord != day_ord_default:
                    user_active_days[uid] += 1
                    cur_st = (user_cur_streak[uid] + 1) if (last_ord == day_ord_default - 1) else 1
                    user_cur_streak[uid] = cur_st
                    user_last_ord[uid] = day_ord_default
                    if cur_st > user_max_streak.get(uid, 0):
                        user_max_streak[uid] = cur_st

            no_url = URL_RE.sub("", msg_strip)
            raw_tokens = msg_strip.split()
            total_words += len(raw_tokens)
            if uid is not None:
                user_words[uid] += len(raw_tokens)

            seen_ch_in_msg = set()
            seen_gl_in_msg = set()
            non_emote_tokens = []

            for tok in no_url.split():
                tok_clean = tok.strip(".,;:!?¡¿()[]{}\"'")
                if tok in channel_emotes:
                    if tok not in seen_ch_in_msg:
                        seen_ch_in_msg.add(tok)
                        ch_emote_totals[tok] += 1
                        if uid is not None:
                            user_ch_emote_uses[uid] += 1
                            ch_emote_users[tok][uid] += 1
                elif tok in global_emotes:
                    if tok not in seen_gl_in_msg:
                        seen_gl_in_msg.add(tok)
                        gl_emote_totals[tok] += 1
                        if uid is not None:
                            gl_emote_users[tok][uid] += 1
                elif tok in other_emotes or tok_clean in other_emotes:
                    continue
                elif not is_laugh_token(tok):
                    non_emote_tokens.append(tok)

            if uid is not None:
                phrase_res = extract_phrase(msg_strip, non_emote_tokens)
                if phrase_res is not None:
                    norm, disp = phrase_res
                    phrase_counts[norm] += 1
                    fu = phrase_first_user.get(norm)
                    if fu is None:
                        phrase_first_user[norm] = uid
                        phrase_displays[norm] = disp
                    else:
                        if fu != uid:
                            u_set = phrase_multi_users.get(norm)
                            if u_set is None:
                                phrase_multi_users[norm] = {fu, uid}
                            elif len(u_set) < 5000:
                                u_set.add(uid)
                        cur_disp = phrase_displays.get(norm, disp)
                        if cur_disp.isupper() and not disp.isupper():
                            phrase_displays[norm] = disp

                    up = user_phrases.get(uid)
                    if up is None:
                        up = Counter()
                        user_phrases[uid] = up
                    if norm not in up:
                        up_entry_count += 1
                    up[norm] += 1

        # Actualizar dia record de cada usuario activo en este archivo
        for d_str_key, u_counter in day_user_counts.items():
            for u_id, u_day_cnt in u_counter.items():
                prev_bd = user_best_day.get(u_id)
                if prev_bd is None or u_day_cnt > prev_bd[1] or (u_day_cnt == prev_bd[1] and d_str_key < prev_bd[0]):
                    user_best_day[u_id] = (d_str_key, u_day_cnt)

        if len(phrase_counts) > 400_000:
            to_drop = [k for k, v in phrase_counts.items() if v == 1]
            for k in to_drop:
                phrase_counts.pop(k, None)
                phrase_first_user.pop(k, None)
                if k not in phrase_multi_users:
                    phrase_displays.pop(k, None)

        if up_entry_count > next_up_prune:
            for up_c in user_phrases.values():
                if len(up_c) > 40:
                    singles = [p_k for p_k, p_v in up_c.items() if p_v == 1]
                    if singles:
                        for p_k in singles:
                            del up_c[p_k]
                        up_entry_count -= len(singles)
            next_up_prune = max(1_000_000, up_entry_count + 250_000)

    print("Armando emotes, frases, grafico mensual, mapa diario y usuarios...")

    user_top_ch: dict[int, list[tuple[int, str, int]]] = {}
    total_channel_emote_uses = sum(ch_emote_totals.values())
    all_emotes = []

    for name, meta in channel_emotes.items():
        cnt = ch_emote_totals.get(name, 0)
        uc = ch_emote_users.get(name)
        top_owner = None
        unique_users = 0
        if uc:
            unique_users = len(uc)
            sorted_uc = sorted(uc.items(), key=lambda kv: (-kv[1], uid_login[kv[0]]))
            owner_uid, owner_cnt = sorted_uc[0]
            top_owner = {
                "login": uid_login[owner_uid],
                "displayName": uid_display[owner_uid],
                "count": owner_cnt,
            }
            for e_rank, (u_id, u_cnt) in enumerate(sorted_uc, start=1):
                lst = user_top_ch.get(u_id)
                if lst is None:
                    user_top_ch[u_id] = [(u_cnt, name, e_rank)]
                else:
                    lst.append((u_cnt, name, e_rank))
                    if len(lst) > 3:
                        lst.sort(key=lambda x: (-x[0], x[1].lower(), x[1]))
                        del lst[3:]

        all_emotes.append({
            "name": name,
            "url": meta["url"],
            "count": cnt,
            "uniqueUsers": unique_users,
            "sharePct": round((cnt / total_channel_emote_uses) * 100, 1) if total_channel_emote_uses else 0,
            "topUser": top_owner,
        })

    all_emotes.sort(key=lambda e: (-e["count"], e["name"].lower()))
    unused_emotes_count = sum(1 for e in all_emotes if e["count"] == 0)
    distinct_emotes_used = len(all_emotes) - unused_emotes_count

    user_top_gl: dict[int, list[tuple[int, str, int]]] = {}
    global_emotes_meta: dict[str, list] = {}
    for name, _ in gl_emote_totals.most_common(GLOBAL_EMOTE_TOP_N):
        meta = global_emotes.get(name)
        if not meta:
            continue
        uc = gl_emote_users.get(name)
        unique_users = len(uc) if uc else 0
        global_emotes_meta[name] = [meta["url"], unique_users]
        if not uc:
            continue
        sorted_uc = sorted(uc.items(), key=lambda kv: (-kv[1], uid_login[kv[0]]))
        for e_rank, (u_id, u_cnt) in enumerate(sorted_uc, start=1):
            lst = user_top_gl.get(u_id)
            if lst is None:
                user_top_gl[u_id] = [(u_cnt, name, e_rank)]
            else:
                lst.append((u_cnt, name, e_rank))
                if len(lst) > 3:
                    lst.sort(key=lambda x: (-x[0], x[1].lower(), x[1]))
                    del lst[3:]

    # Frases globales + rankings separados por cantidad de palabras (1, 2, 3, 4+)
    phrase_items_primary = []
    phrase_items_fallback = []
    bucket_primary: dict[str, list[tuple[int, int, str]]] = {k: [] for k in PHRASE_BUCKETS}
    bucket_fallback: dict[str, list[tuple[int, int, str]]] = {k: [] for k in PHRASE_BUCKETS}

    for norm, cnt in phrase_counts.items():
        if cnt < 2:
            continue
        uc = len(phrase_multi_users[norm]) if norm in phrase_multi_users else 1
        if uc < 2:
            continue
        item = (uc, cnt, norm)
        bkey = phrase_bucket_key(len(norm.split()))
        phrase_items_fallback.append(item)
        bucket_fallback[bkey].append(item)
        if cnt >= 3 and uc >= 5:
            phrase_items_primary.append(item)
            bucket_primary[bkey].append(item)

    global_pool = phrase_items_primary if len(phrase_items_primary) >= 10 else phrase_items_fallback
    global_pool.sort(key=lambda x: (-x[0], -x[1], x[2]))
    top_phrases = [
        format_phrase_entry(norm, cnt, uc, phrase_displays)
        for uc, cnt, norm in global_pool[:60]
    ]

    phrases_by_length: dict[str, list[dict]] = {}
    for bkey in PHRASE_BUCKETS:
        b_pool = bucket_primary[bkey] if len(bucket_primary[bkey]) >= 10 else bucket_fallback[bkey]
        b_pool.sort(key=lambda x: (-x[0], -x[1], x[2]))
        phrases_by_length[bkey] = [
            format_phrase_entry(norm, cnt, uc, phrase_displays)
            for uc, cnt, norm in b_pool[:PHRASES_PER_BUCKET]
        ]

    monthly_counts = [
        {"month": m_idx + 1, "name": MONTH_NAMES[m_idx], "messages": month_counts[m_idx]}
        for m_idx in range(12)
    ]

    ranked_uids = sorted(
        user_msgs.keys(),
        key=lambda u: (-user_msgs[u], -user_active_days[u], uid_login[u]),
    )
    total_users = len(ranked_uids)

    profile_targets = {uid_login[u] for u in ranked_uids[:50]}
    for em in all_emotes[:20]:
        if em.get("topUser"):
            profile_targets.add(em["topUser"]["login"])
    if first_message:
        profile_targets.add(first_message["login"])
    print(f"Consultando colores y avatares reales de Twitch para {len(profile_targets)} usuarios...")
    twitch_colors, twitch_avatars = fetch_user_profiles(sorted(profile_targets))

    if first_message:
        if first_message["login"] in twitch_colors:
            first_message["color"] = twitch_colors[first_message["login"]]
        if first_message["login"] in twitch_avatars:
            first_message["avatar"] = twitch_avatars[first_message["login"]]
    for em in all_emotes:
        tu = em.get("topUser")
        if tu:
            if tu["login"] in twitch_colors:
                tu["color"] = twitch_colors[tu["login"]]
            if tu["login"] in twitch_avatars:
                tu["avatar"] = twitch_avatars[tu["login"]]

    users_payload_list = []
    top_chatters_summary = []

    for rank, uid in enumerate(ranked_uids, start=1):
        login = uid_login[uid]
        msgs = user_msgs[uid]
        words = user_words[uid]
        act_days = user_active_days[uid]
        streak = user_max_streak.get(uid, 1)
        ch_eu = user_ch_emote_uses.get(uid, 0)
        avg_words = (words / msgs) if msgs else 0.0
        emote_ratio = (ch_eu / msgs) if msgs else 0.0
        tod_arr = user_tod.get(uid, [0, 0, 0, 0])
        peak_tod = int(max(range(4), key=lambda b: tod_arr[b]))

        title = assign_user_title(rank, msgs, streak, avg_words, emote_ratio, peak_tod)
        row: dict = {
            "l": login,
            "d": uid_display[uid],
            "r": rank,
            "m": msgs,
            "ad": act_days,
            "tod": peak_tod,
            "t": title,
        }
        if login in twitch_colors:
            row["c"] = twitch_colors[login]
        if login in twitch_avatars:
            row["a"] = twitch_avatars[login]

        bd = user_best_day.get(uid)
        if bd:
            row["bd"] = bd[0]
            row["bm"] = bd[1]

        # Top 3 emotes (prioriza emotes de canal; completa con top 100 global si faltan)
        ch_list = user_top_ch.get(uid)
        gl_list = user_top_gl.get(uid)
        top_emotes_compact = []
        fav_rank = None

        if ch_list:
            ch_sorted = sorted(ch_list, key=lambda x: (-x[0], x[1].lower(), x[1]))
            fav_rank = ch_sorted[0][2]
            for u_cnt, e_name, _ in ch_sorted[:3]:
                top_emotes_compact.append([e_name, u_cnt])

        if len(top_emotes_compact) < 3 and gl_list:
            gl_sorted = sorted(gl_list, key=lambda x: (-x[0], x[1].lower(), x[1]))
            if fav_rank is None:
                fav_rank = gl_sorted[0][2]
            need = 3 - len(top_emotes_compact)
            for u_cnt, e_name, _ in gl_sorted[:need]:
                top_emotes_compact.append([e_name, u_cnt, 1])

        if top_emotes_compact:
            row["te"] = top_emotes_compact
            row["fr"] = fav_rank

        # Palabra o frase propia mas repetida (solo si la repitio >= 2 veces)
        up = user_phrases.get(uid)
        if up:
            best_norm = None
            best_cnt = 1
            best_wlen = 0
            for p_norm, p_cnt in up.items():
                if p_cnt < 2:
                    continue
                p_wlen = len(p_norm.split())
                if (
                    p_cnt > best_cnt
                    or (p_cnt == best_cnt and p_wlen > best_wlen)
                    or (p_cnt == best_cnt and p_wlen == best_wlen and (best_norm is None or p_norm < best_norm))
                ):
                    best_norm = p_norm
                    best_cnt = p_cnt
                    best_wlen = p_wlen
            if best_norm is not None:
                raw_tp = pretty_phrase(phrase_displays.get(best_norm, best_norm))
                row["tp"] = truncate_snippet(raw_tp, USER_PHRASE_MAX_LEN)
                row["tc"] = best_cnt

        fm = user_first_msg.get(uid)
        if fm:
            row["fmd"] = fm[0]
            row["fmt"] = fm[1]

        lm = user_last_msg.get(uid)
        if lm:
            row["lmd"] = lm[0]
            row["lmt"] = lm[1]

        users_payload_list.append(row)
        if rank <= 50:
            top_chatters_summary.append(row)

    daily_activity = [[d_iso, cnt] for d_iso, cnt in sorted(daily_counts.items())]
    busiest_day = None
    if daily_counts:
        bd_date, bd_cnt = daily_counts.most_common(1)[0]
        busiest_day = {"date": bd_date, "messages": bd_cnt}

    active_days = len(daily_counts)
    is_complete = today_utc >= date(YEAR + 1, 1, 2)
    days_elapsed = (end_date - start_date).days + 1
    days_total = 365
    days_remaining = max(0, (date(YEAR, 12, 31) - today_utc).days)

    data_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "year": YEAR,
        "channel": {
            "login": CHANNEL,
            "displayName": info["displayName"],
            "id": info["id"],
            "avatarUrl": info["avatarUrl"],
            "emoteSetName": emote_set_name,
            "channelEmoteSetSize": len(all_emotes),
            "unusedEmotesCount": unused_emotes_count,
        },
        "period": {
            "start": f"{YEAR}-01-01",
            "end": f"{YEAR}-12-31",
            "lastLogDate": last_log_date or end_date.isoformat(),
            "daysElapsed": days_elapsed,
            "daysTotal": days_total,
            "daysRemaining": days_remaining,
            "isComplete": is_complete,
        },
        "isComplete": is_complete,
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tzLabel": "Hora CDMX (GMT-6)",
        "sources": {
            "chatLogs": "logs.cyex.app / logs.twitchmetrics.xyz",
            "emotes": "7TV API",
        },
        "summary": {
            "totalMessages": total_messages,
            "uniqueChatters": total_users,
            "activeDays": active_days,
            "avgMessagesPerDay": round(total_messages / active_days) if active_days else 0,
            "totalWords": total_words,
            "totalChannelEmoteUses": total_channel_emote_uses,
            "distinctChannelEmotesUsed": distinct_emotes_used,
            "unusedChannelEmotes": unused_emotes_count,
            "streamerMessages": streamer_messages,
            "botMessagesExcluded": bot_messages,
        },
        "highlights": {
            "firstMessage": first_message,
            "busiestDay": busiest_day,
        },
        "topPhrases": top_phrases,
        "phrasesByLength": phrases_by_length,
        "monthlyCounts": monthly_counts,
        "dailyActivity": daily_activity,
        "topChatters": top_chatters_summary,
        "allEmotes": all_emotes,
        "globalEmotes": global_emotes_meta,
    }

    users_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "year": YEAR,
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totalUsers": total_users,
        "users": users_payload_list,
    }

    OUTPUT_DATA_FILE.write_text(
        json.dumps(data_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    OUTPUT_USERS_FILE.write_text(
        json.dumps(users_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    print(
        f"Listo! {total_messages:,} msgs | {total_users:,} usuarios | "
        f"{len(all_emotes)} emotes | {len(global_emotes_meta)} globales | "
        f"{len(top_phrases)} frases ({'/'.join(str(len(phrases_by_length[k])) for k in PHRASE_BUCKETS)}) | "
        f"{len(twitch_colors)} colores | {len(twitch_avatars)} avatares."
    )


if __name__ == "__main__":
    main()
