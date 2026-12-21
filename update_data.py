import gzip
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CHANNEL = "godfreddy"
YEAR = 2026
TZ_OFFSET_HOURS = -6  # Hora CDMX (GMT-6)
RAW_CACHE_DIR = Path("raw_logs_cache")
OUTPUT_DATA_FILE = Path("data_2026.json")
OUTPUT_USERS_FILE = Path("users_2026.json")
SCHEMA_VERSION = 6

# Frase/palabra propia mas repetida por usuario (para la tarjeta 2026)
USER_PHRASE_MAX_LEN = 60              # ignora frases mas largas (mantiene liviano users_2026.json)
USER_PHRASE_ENTRIES_CAP = 1_200_000   # tope de entradas (usuario, frase) en memoria antes de podar unicas
PHRASES_PER_TAB = 60                  # top por pestana: 1, 2, 3 y 4+ palabras

USER_AGENT = "GoDFreddY-Rewind-2026/5.0 (https://github.com/fandegodfreddy/godfreddy-rewind)"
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
RAW_LINE_RE = re.compile(r"^@(\S+) :([^!\s]+)![^ ]* PRIVMSG #\S+ :(.*)$")

# ---------------------------------------------------------------------------
# Identidad de usuarios (cambios de nombre en Twitch)
# 1) Si la fuente devuelve el formato crudo de IRC (?raw) hay un "user-id" permanente:
#    se agrupa por ese ID y se usa el nombre MAS RECIENTE.
# 2) Respaldo manual: alias "usuario viejo" -> "usuario nuevo" (minusculas), que se fusionan
#    antes de calcular rankings. Editalo a mano cuando la consola avise de una cuenta renombrada.
# ---------------------------------------------------------------------------
USER_ALIASES: dict[str, str] = {
    # "usuario_viejo": "usuario_nuevo",
}
LOG_SOURCES = ["https://logs.cyex.app", "https://logs.twitchmetrics.xyz"]

# ---------------------------------------------------------------------------
# Clips de Twitch (API oficial Helix). Credenciales por variables de entorno
# (GitHub Actions Secrets): TWITCH_CLIENT_ID y TWITCH_CLIENT_SECRET.
# Sin credenciales el script sigue funcionando y conserva los clips de la ejecucion anterior.
# ---------------------------------------------------------------------------
CLIPS_MIN_VIEWS = 50                   # minimo de visitas para entrar en la seleccion
CLIPS_PER_MONTH = 12                   # clips guardados por mes (los de mas visitas)
CLIPS_MAX_PAGES_PER_MONTH = 5          # paginas de 100 clips a pedir por mes
CLIPS_DEFAULT_TITLE_MIN_REPEATS = 3    # un titulo que aparece >= N veces en el año se considera repetido/por defecto
GENERIC_CLIP_TITLES = {"", "untitled", "untitled clip", "clip", "clips", "sin titulo", "sin título", "stream", "directo"}
# Lista editable para ocultar clips: pega el ID (slug) o la URL del clip, ej. "FancyBlueSlugPJSalt"
# o "https://clips.twitch.tv/FancyBlueSlugPJSalt".
HIDDEN_CLIPS: set[str] = set()
CLIPS_POOL_FILE = Path("clips_pool.json")      # TODOS los clips con visitas minimas + su estado automatico (lo lee curar_clips.html)
CLIPS_CONFIG_FILE = Path("clips_config.json")  # curacion manual opcional (la genera curar_clips.html)
PREFER_RAW_LOGS = True  # pide ?raw primero (trae user-id); si falla, cae al texto plano de siempre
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


def fetch_user_profiles(logins: list[str]):
    """Consulta best-effort de colores y avatares. Devuelve (colores, avatares, inexistentes, baneados).
    'inexistentes' solo incluye logins de lotes consultados con exito que la API no devolvio."""
    colors: dict[str, str] = {}
    avatars: dict[str, str] = {}
    checked: set[str] = set()
    found: set[str] = set()
    banned: set[str] = set()
    batch_size = 25
    for i in range(0, len(logins), batch_size):
        chunk = [u for u in logins[i:i + batch_size] if u]
        if not chunk:
            continue
        q = urllib.parse.quote(",".join(chunk), safe=",")
        data = http_get_json(f"https://api.ivr.fi/v2/twitch/user?login={q}", timeout=15)
        if isinstance(data, list):
            checked.update(chunk)
            for item in data:
                if not isinstance(item, dict):
                    continue
                login = str(item.get("login") or "").lower()
                if login:
                    found.add(login)
                    if item.get("banned"):
                        banned.add(login)
                cc = str(item.get("chatColor") or "")
                logo = str(item.get("logo") or "")
                if login and HEX_COLOR_RE.match(cc):
                    colors[login] = cc
                if login and logo.startswith("https://"):
                    avatars[login] = logo
        time.sleep(0.2)
    return colors, avatars, checked - found, banned


def load_or_fetch_day(d: date, today_utc: date, ignore_cache: bool = False) -> str:
    RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = RAW_CACHE_DIR / f"{d.isoformat()}.txt.gz"
    is_recent = d >= (today_utc - timedelta(days=1))

    if cache_path.exists() and not is_recent and not ignore_cache:
        try:
            with gzip.open(cache_path, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            pass

    text = None
    got_404 = False
    for base in LOG_SOURCES:
        base_url = f"{base}/channel/{CHANNEL}/{d.year}/{d.month}/{d.day}"
        for url in ([base_url + "?raw", base_url] if PREFER_RAW_LOGS else [base_url]):
            raw, status = http_get_bytes(url, timeout=25, retries=2)
            if status == 200 and raw is not None:
                text = raw.decode("utf-8", errors="replace")
                break
            if status == 404:
                got_404 = True
            time.sleep(0.15)
        if text is not None:
            break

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


def _unescape_tag(v: str) -> str:
    return v.replace("\\s", " ").replace("\\:", ";").replace("\\\\", "\\").replace("\\r", "").replace("\\n", "")


def parse_raw_line(line: str):
    """Linea IRC cruda con etiquetas -> (fecha, hora, login, display, mensaje, user_id) o None."""
    m = RAW_LINE_RE.match(line)
    if not m:
        return None
    tags = {}
    for part in m.group(1).split(";"):
        k, _, v = part.partition("=")
        tags[k] = v
    login = m.group(2).lower()
    msg = m.group(3)
    if msg.startswith("\x01ACTION "):
        msg = msg[8:].rstrip("\x01")
    d_str = t_str = None
    ts = tags.get("tmi-sent-ts", "")
    if ts.isdigit():
        dt = datetime.fromtimestamp(int(ts) / 1000, tz=timezone.utc)
        d_str, t_str = dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S")
    display = _unescape_tag(tags.get("display-name", "")) or login
    return d_str, t_str, login, display, msg, (tags.get("user-id") or None)


def parse_log_line(line: str, day: date):
    """Acepta texto plano ([fecha hora] #canal usuario: msg) o IRC crudo. Mismo formato de salida."""
    line = line.strip()
    if line.startswith("@"):
        r = parse_raw_line(line)
        if not r:
            return None
        d_str, t_str, login, display, msg, tid = r
        return d_str or day.isoformat(), t_str or "12:00:00", login, display, msg, tid
    m = LINE_RE.match(line)
    if not m:
        return None
    d_str, t_str, raw_user, msg = m.groups()
    raw_user = raw_user.strip()
    return d_str, t_str, raw_user.lower(), raw_user, msg, None


def twitch_request(url: str, headers: dict | None = None, data: dict | None = None, timeout: int = 25, retries: int = 2):
    """GET (o POST si hay data) con cabeceras propias. Devuelve (json | None, status | None). No imprime credenciales."""
    body = urllib.parse.urlencode(data).encode("utf-8") if data else None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace")), resp.status
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
            return None, e.code
        except Exception:
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            return None, None
    return None, None


def _norm_title(t) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", str(t or "").lower())).strip()


def fetch_game_names(game_ids, headers: dict) -> dict[str, str]:
    """Resuelve game_id -> nombre real consultando el endpoint de games en lotes de 100."""
    names: dict[str, str] = {}
    ids = sorted({str(g) for g in game_ids if g})
    for i in range(0, len(ids), 100):
        q = urllib.parse.urlencode([("id", g) for g in ids[i:i + 100]])
        data, status = twitch_request("https://api.twitch.tv/helix/games?" + q, headers=headers)
        if data is None:
            print(f"Clips: no se pudieron resolver nombres de juegos (HTTP {status}).")
            continue
        for g in data.get("data") or []:
            if g.get("id") and g.get("name"):
                names[str(g["id"])] = str(g["name"])
        time.sleep(0.1)
    return names


def fetch_clips_pool(broadcaster_id, end_date: date, prev_pool=None):
    """Clips del año via Helix con su estado automatico. Devuelve el pool o None si no hay credenciales / falla la API."""
    cid = os.environ.get("TWITCH_CLIENT_ID", "").strip()
    secret = os.environ.get("TWITCH_CLIENT_SECRET", "").strip()
    if not cid or not secret:
        print("Clips: faltan TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET (Secrets de GitHub). Se omite la descarga de clips.")
        return None

    tok, status = twitch_request(
        "https://id.twitch.tv/oauth2/token",
        data={"client_id": cid, "client_secret": secret, "grant_type": "client_credentials"},
        retries=1,
    )
    if not tok or not tok.get("access_token"):
        print(f"Clips: no se pudo obtener el token de Twitch (HTTP {status}). Revisa los Secrets.")
        return None
    headers = {"Client-ID": cid, "Authorization": f"Bearer {tok['access_token']}"}

    fmt = "%Y-%m-%dT%H:%M:%SZ"
    fetched: dict[str, dict] = {}
    ok_requests = 0
    for month in range(1, end_date.month + 1):
        start = datetime(YEAR, month, 1, tzinfo=timezone.utc)
        nxt = datetime(YEAR + 1, 1, 1, tzinfo=timezone.utc) if month == 12 else datetime(YEAR, month + 1, 1, tzinfo=timezone.utc)
        cursor = None
        for _ in range(CLIPS_MAX_PAGES_PER_MONTH):
            params = {"broadcaster_id": str(broadcaster_id), "started_at": start.strftime(fmt), "ended_at": nxt.strftime(fmt), "first": "100"}
            if cursor:
                params["after"] = cursor
            data, status = twitch_request("https://api.twitch.tv/helix/clips?" + urllib.parse.urlencode(params), headers=headers)
            if data is None:
                print(f"Clips: error consultando el mes {month} (HTTP {status}).")
                break
            ok_requests += 1
            rows = data.get("data") or []
            for c in rows:
                if c.get("id") and str(c.get("created_at", ""))[:4] == str(YEAR):
                    fetched[c["id"]] = c
            cursor = (data.get("pagination") or {}).get("cursor")
            if not cursor or not rows:
                break
            time.sleep(0.1)
    if not ok_requests:
        return None

    # Nombres reales de juego/categoria (en lote). Si falla, se reutilizan los del pool anterior.
    known_games: dict[str, str] = {}
    for r in (prev_pool or {}).get("clips") or []:
        if isinstance(r, dict) and r.get("gameId") and r.get("game"):
            known_games[str(r["gameId"])] = str(r["game"])
    known_games.update(fetch_game_names(
        {c.get("game_id") for c in fetched.values() if int(c.get("view_count") or 0) >= CLIPS_MIN_VIEWS}, headers))

    generic = {_norm_title(t) for t in GENERIC_CLIP_TITLES}
    hidden_code = {clip_key(h) for h in HIDDEN_CLIPS if h and str(h).strip()}
    title_counts = Counter(_norm_title(c.get("title")) for c in fetched.values())
    below_min = 0
    repeated: dict[str, int] = {}
    rows: list[dict] = []
    candidates: dict[int, list] = defaultdict(list)
    for c in fetched.values():
        views = int(c.get("view_count") or 0)
        if views < CLIPS_MIN_VIEWS:
            below_min += 1
            continue
        nt = _norm_title(c.get("title"))
        month = int(str(c["created_at"])[5:7])
        if clip_key(c["id"]) in hidden_code:
            status = "oculto_codigo"
        elif nt in generic:
            status = "titulo_vacio_o_generico"
        elif title_counts[nt] >= CLIPS_DEFAULT_TITLE_MIN_REPEATS:
            status = "titulo_repetido"
            repeated[nt] = title_counts[nt]
        else:
            status = None  # candidato: se decide abajo (aprobado / titulo repetido en el mes / tope mensual)
        gid = str(c.get("game_id") or "")
        row = {
            "id": c["id"],
            "url": str(c.get("url") or f"https://clips.twitch.tv/{c['id']}"),
            "title": str(c.get("title") or "").strip(),
            "month": month,
            "date": str(c.get("created_at"))[:10],
            "views": views,
            "dur": int(round(float(c.get("duration") or 0))),
            "thumb": str(c.get("thumbnail_url") or ""),
            "creator": str(c.get("creator_name") or ""),
            "game": known_games.get(gid, ""),
            "gameId": gid,
            "status": status,
        }
        rows.append(row)
        if status is None:
            candidates[month].append((c, row))

    for month, items in candidates.items():
        items.sort(key=lambda it: (-int(it[0].get("view_count") or 0), str(it[0].get("created_at")), it[0]["id"]))
        seen, kept = set(), 0
        for c, row in items:
            nt = _norm_title(c.get("title"))
            if nt in seen:
                row["status"] = "titulo_repetido"      # mismo titulo que otro clip con mas visitas del mes
                continue
            seen.add(nt)
            if kept >= CLIPS_PER_MONTH:
                row["status"] = "tope_mensual"
            else:
                row["status"] = "aprobado"
                kept += 1

    rows.sort(key=lambda r: (r["month"], -r["views"], r["id"]))
    counts = Counter(r["status"] for r in rows)
    print(f"Clips: {len(fetched)} descargados | {len(rows)} en el pool (minimo {CLIPS_MIN_VIEWS} visitas) | "
          f"{counts['aprobado']} aprobados automaticamente ({CLIPS_PER_MONTH} max por mes)")
    if below_min:
        print(f"  descartados por menos de {CLIPS_MIN_VIEWS} visitas: {below_min}")
    for st, n in counts.most_common():
        if st != "aprobado":
            print(f"  estado {st}: {n}")
    if repeated:
        top_rep = sorted(repeated.items(), key=lambda kv: -kv[1])[:5]
        print("  titulos repetidos mas comunes (si alguno es legitimo, ajusta CLIPS_DEFAULT_TITLE_MIN_REPEATS): "
              + "; ".join(f'"{t}" x{n}' for t, n in top_rep))
    return {
        "schemaVersion": 1,
        "year": YEAR,
        "minViews": CLIPS_MIN_VIEWS,
        "perMonth": CLIPS_PER_MONTH,
        "fetchedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": len(rows),
        "clips": rows,
    }


# ---------------------------------------------------------------------------
# Curacion manual (clips_config.json) y categorias automaticas
# ---------------------------------------------------------------------------
def clip_key(v) -> str:
    """ID (slug) de un clip a partir de un ID o una URL. Comparacion en minusculas."""
    return str(v or "").strip().split("?")[0].split("#")[0].rstrip("/").split("/")[-1].lower()


def norm_text(s) -> str:
    """Minusculas y sin acentos, para coincidencias parciales."""
    s = unicodedata.normalize("NFD", str(s or ""))
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn").lower().strip()


def _key_list(v) -> list[str]:
    out: list[str] = []
    for x in v if isinstance(v, (list, tuple, set)) else []:
        k = clip_key(x)
        if k and k not in out:
            out.append(k)
    return out


def _term_list(v) -> list[str]:
    if isinstance(v, str):
        v = [v]
    out: list[str] = []
    for x in v if isinstance(v, (list, tuple)) else []:
        for part in str(x or "").split(","):  # acepta ["krilin", "goku"] y tambien "krilin, goku"
            t = norm_text(part)
            if t and t not in out:
                out.append(t)
    return out


def load_clips_config() -> dict:
    """Lee clips_config.json. Si no existe, esta vacio o es invalido, devuelve una configuracion vacia."""
    cfg = {"hidden": set(), "rescue": set(), "monthBest": {}, "rename": {}, "categories": []}
    if not CLIPS_CONFIG_FILE.exists():
        return cfg
    try:
        text = CLIPS_CONFIG_FILE.read_text(encoding="utf-8-sig").strip()
    except Exception as e:
        print(f"Clips: no se pudo leer {CLIPS_CONFIG_FILE} ({e}); se ignora.")
        return cfg
    if not text:
        return cfg
    try:
        raw = json.loads(text)
    except Exception as e:
        print(f"AVISO Clips: {CLIPS_CONFIG_FILE} no es JSON valido ({e}); se ignora la curacion manual.")
        return cfg
    if not isinstance(raw, dict):
        print(f"AVISO Clips: {CLIPS_CONFIG_FILE} debe ser un objeto JSON; se ignora la curacion manual.")
        return cfg

    cfg["hidden"] = set(_key_list(raw.get("hidden")))
    cfg["rescue"] = set(_key_list(raw.get("rescue")))
    mb = raw.get("monthBest")
    for mk, v in (mb.items() if isinstance(mb, dict) else []):
        m = re.match(r"^(\d{4})-(\d{1,2})$", str(mk).strip())
        if m and int(m.group(1)) == YEAR and 1 <= int(m.group(2)) <= 12 and clip_key(v):
            cfg["monthBest"][int(m.group(2))] = clip_key(v)
    rn = raw.get("rename")
    for k, v in (rn.items() if isinstance(rn, dict) else []):
        if clip_key(k) and str(v or "").strip():
            cfg["rename"][clip_key(k)] = str(v).strip()
    used: set[str] = set()
    cats = raw.get("categories")
    for x in (cats if isinstance(cats, list) else []):
        if not isinstance(x, dict) or not str(x.get("name") or "").strip():
            continue
        name = str(x["name"]).strip()
        cid = str(x.get("id") or "").strip() or re.sub(r"[^a-z0-9]+", "-", norm_text(name)).strip("-") or "cat"
        base, n = cid, 2
        while cid in used:
            cid, n = f"{base}-{n}", n + 1
        used.add(cid)
        cfg["categories"].append({
            "id": cid,
            "name": name,
            "emoji": str(x.get("emoji") or "").strip(),
            "kw": _term_list(x.get("keywords")),
            "gm": _term_list(x.get("games")),
            "inc": set(_key_list(x.get("include"))),
            "exc": set(_key_list(x.get("exclude"))),
        })
    return cfg


def clip_in_category(cat: dict, key: str, orig_title: str, final_title: str, game: str) -> bool:
    if key in cat["exc"]:
        return False
    if key in cat["inc"]:
        return True
    titles = (norm_text(orig_title), norm_text(final_title))
    g = norm_text(game)
    return any(w in t for w in cat["kw"] for t in titles) or any(w in g for w in cat["gm"])


def load_clips_pool():
    try:
        if CLIPS_POOL_FILE.exists():
            p = json.loads(CLIPS_POOL_FILE.read_text(encoding="utf-8"))
            if isinstance(p, dict) and isinstance(p.get("clips"), list):
                return p
    except Exception:
        pass
    return None


def curate_clips(pool: dict, cfg: dict):
    """Aplica HIDDEN_CLIPS + clips_config.json al pool. Devuelve el payload liviano de 'clips' para data_2026.json."""
    rows = [r for r in pool.get("clips") or [] if isinstance(r, dict) and r.get("id") and 1 <= int(r.get("month") or 0) <= 12]
    by_key = {clip_key(r["id"]): r for r in rows}
    hidden = {clip_key(h) for h in HIDDEN_CLIPS if h and str(h).strip()} | cfg["hidden"]

    pins: dict[int, str] = {}
    for month, k in cfg["monthBest"].items():
        r = by_key.get(k)
        if r is None:
            print(f"  AVISO monthBest: el clip {k} no esta en el pool; se ignora.")
        elif int(r["month"]) != month:
            print(f"  AVISO monthBest: el clip {k} es del mes {r['month']}, no del {month}; se ignora.")
        else:
            pins[month] = k
    pinned = set(pins.values())

    by_month: dict[int, list] = defaultdict(list)
    n_hidden = n_rescued = 0
    for r in rows:
        k = clip_key(r["id"])
        if k in hidden:
            n_hidden += 1
            continue
        if r.get("status") == "aprobado":
            pass
        elif k in cfg["rescue"] or k in pinned:
            n_rescued += 1
        else:
            continue
        by_month[int(r["month"])].append(r)

    cats = cfg["categories"]
    cat_counts: Counter = Counter()
    months_out = []
    total = 0
    for m in range(1, 13):
        items = sorted(by_month.get(m, []), key=lambda r: (-int(r.get("views") or 0), str(r.get("date")), r["id"]))
        if m in pins:
            items.sort(key=lambda r: clip_key(r["id"]) != pins[m])  # estable: el fijado va primero
        chosen = []
        for r in items:
            k = clip_key(r["id"])
            orig = str(r.get("title") or "")
            title = cfg["rename"].get(k) or orig or "Clip sin título"
            entry = {
                "id": r["id"],
                "title": title,
                "views": int(r.get("views") or 0),
                "creator": str(r.get("creator") or ""),
                "date": str(r.get("date") or ""),
                "thumb": str(r.get("thumb") or ""),
                "dur": int(r.get("dur") or 0),
            }
            ids = [c["id"] for c in cats if clip_in_category(c, k, orig, title, str(r.get("game") or ""))]
            if ids:
                entry["cats"] = ids
                cat_counts.update(ids)
            chosen.append(entry)
        total += len(chosen)
        months_out.append({"month": m, "clips": chosen})

    for label, keys in (("hidden", cfg["hidden"]), ("rescue", cfg["rescue"]), ("rename", set(cfg["rename"]))):
        missing = sorted(k for k in keys if k not in by_key)
        if missing:
            print(f"  AVISO {label}: {len(missing)} clip(s) de clips_config.json no estan en el pool (ej. {', '.join(missing[:3])}).")

    active = [{k: v for k, v in (("id", c["id"]), ("name", c["name"]), ("emoji", c["emoji"])) if v}
              for c in cats if cat_counts[c["id"]] > 0]
    auto_ok = sum(1 for r in rows if r.get("status") == "aprobado")
    print(f"Clips curados: {len(rows)} en pool | {auto_ok} aprobados automaticos | {total} finales en data_2026.json | "
          f"{n_hidden} ocultos | {n_rescued} rescatados | {len(pins)} mejores de mes fijados | {len(cfg['rename'])} renombrados")
    if cats:
        print("  categorias: " + " | ".join(f"{c['name']} ({c['id']}): {cat_counts[c['id']]}" for c in cats))

    payload = {
        "minViews": pool.get("minViews", CLIPS_MIN_VIEWS),
        "perMonth": pool.get("perMonth", CLIPS_PER_MONTH),
        "fetchedAt": pool.get("fetchedAt") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": total,
        "months": months_out,
    }
    if active:
        payload["categories"] = active
    return payload


def build_clips(broadcaster_id, end_date: date):
    """Descarga clips (o reutiliza clips_pool.json si Twitch falla), escribe el pool y aplica la curacion."""
    cfg = load_clips_config()
    prev = load_clips_pool()
    pool = fetch_clips_pool(broadcaster_id, end_date, prev)
    if pool is not None:
        CLIPS_POOL_FILE.write_text(json.dumps(pool, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    elif prev is not None:
        print("Clips: sin datos nuevos de Twitch; se reaplica la curacion sobre el clips_pool.json existente.")
        pool = prev
    else:
        return None
    return curate_clips(pool, cfg)

def make_snippet(msg: str) -> str:
    """Recorta a 95 caracteres (92 + '...') sin partir una palabra/emote a la mitad."""
    if len(msg) <= 95:
        return msg
    cut = msg[:92]
    if msg[92] != " ":
        sp = cut.rfind(" ")
        if sp >= 40:
            cut = cut[:sp]
    return cut.rstrip() + "..."


def pretty_phrase(text: str) -> str:
    if len(text) >= 6 and text.isupper():
        low = text.lower()
        return low[0].upper() + low[1:]
    return text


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
    refresh_cache = "--refresh-cache" in sys.argv  # vuelve a descargar todos los dias (necesario para obtener user-id)
    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()

    if not force and today_utc >= date(YEAR + 1, 1, 2) and OUTPUT_DATA_FILE.exists() and OUTPUT_USERS_FILE.exists():
        try:
            existing = json.loads(OUTPUT_DATA_FILE.read_text(encoding="utf-8"))
            if existing.get("isComplete") and existing.get("schemaVersion") == SCHEMA_VERSION:
                print("Rewind 2026 ya esta cerrado y completo. Nada que actualizar.")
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

    aliases = {k.strip().lower(): v.strip().lower() for k, v in USER_ALIASES.items() if k and v}

    # --- Verificacion de fuentes: devuelven el ID permanente de Twitch? ---
    if days_list:
        probe_day = days_list[-1]
        print("Verificando si las fuentes de logs devuelven el user-id permanente de Twitch...")
        for base in LOG_SOURCES:
            raw, status = http_get_bytes(f"{base}/channel/{CHANNEL}/{probe_day.year}/{probe_day.month}/{probe_day.day}?raw", timeout=25, retries=1)
            txt = raw.decode("utf-8", errors="replace") if (status == 200 and raw) else ""
            ok = "user-id=" in txt and "PRIVMSG" in txt
            print(f"  {base}: {'SI trae user-id' if ok else ('responde pero sin user-id (texto plano)' if txt else f'sin respuesta ({status})')}")

    # --- Pre-pase: mapa ID -> nombre mas reciente (cronologico) ---
    id_latest: dict[str, tuple[str, str]] = {}
    id_logins: dict[str, list[str]] = defaultdict(list)
    name_to_ids: dict[str, set[str]] = defaultdict(set)
    day_texts: dict[date, str] = {}
    id_lines = 0
    for d in days_list:
        content = load_or_fetch_day(d, today_utc, refresh_cache)
        if d >= today_utc - timedelta(days=1) or not content:
            day_texts[d] = content  # evita descargar otra vez en el pase principal
        if "user-id=" not in content:
            continue
        for line in content.splitlines():
            if not line.startswith("@"):
                continue
            r = parse_raw_line(line.strip())
            if not r or not r[5]:
                continue
            id_lines += 1
            tid, login, display = r[5], r[2], r[3]
            id_latest[tid] = (login, display)
            if login not in id_logins[tid]:
                id_logins[tid].append(login)
            name_to_ids[login].add(tid)

    if id_lines:
        renamed = {t: ls for t, ls in id_logins.items() if len(ls) > 1}
        print(f"IDs permanentes: {len(id_latest)} cuentas | renombradas detectadas por ID: {len(renamed)}")
        for t, ls in list(renamed.items())[:15]:
            print(f"  {' -> '.join(ls)}  (id {t})")
        print("  Nota: los dias en cache anteriores sin user-id se fusionan por nombre; usa --refresh-cache para re-descargarlos con IDs.")
    else:
        print("Las fuentes solo devolvieron texto plano (sin user-id): se agrupa por nombre. Usa USER_ALIASES para fusionar renombres.")
    if aliases:
        print(f"Alias manuales activos: {len(aliases)}")

    def resolve_login(login: str, tid):
        """(login canonico, id usado). Prioridad: ID permanente > nombre ya asociado a un unico ID > alias manual."""
        tid_used = None
        if tid and tid in id_latest:
            tid_used = tid
        elif not tid:
            ids = name_to_ids.get(login)
            if ids and len(ids) == 1:
                tid_used = next(iter(ids))
        if tid_used:
            login = id_latest[tid_used][0]
        for _ in range(5):
            nxt = aliases.get(login)
            if not nxt or nxt == login:
                break
            login = nxt
        return login, tid_used

    uid_map: dict[str, int] = {}
    uid_login: list[str] = []
    uid_display: list[str] = []

    def get_uid(login: str, display: str, overwrite: bool = True) -> int:
        uid = uid_map.get(login)
        if uid is None:
            uid = len(uid_login)
            uid_map[login] = uid
            uid_login.append(login)
            uid_display.append(display)
        elif overwrite:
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
    user_first_msg: dict[int, tuple[str, str]] = {}
    user_last_msg: dict[int, tuple[str, str]] = {}
    user_tod: dict[int, list[int]] = {}
    user_ch_emote_uses = Counter()
    user_day_cnt = Counter()                       # (uid, fecha) -> mensajes del dia en curso
    user_best_day: dict[int, tuple[int, str]] = {}  # uid -> (mensajes, fecha) del dia record
    user_phrases: dict[int, Counter] = {}           # uid -> Counter(frase normalizada)
    user_phrase_entries = 0
    user_phrase_cap = USER_PHRASE_ENTRIES_CAP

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
        content = day_texts[d] if d in day_texts else load_or_fetch_day(d, today_utc)
        if idx % 30 == 0 or idx == len(days_list):
            print(f"  Progreso: {idx}/{len(days_list)} dias ({d.isoformat()})")
        if not content:
            continue

        day_ord_default = d.toordinal()
        for line in content.splitlines():
            parsed = parse_log_line(line, d)
            if parsed is None:
                continue
            d_str, t_str, orig_login, raw_display, msg, tid = parsed
            if not d_str.startswith(f"{YEAR}-"):
                continue
            if not orig_login:
                continue
            user, tid_used = resolve_login(orig_login, tid)
            if user in BOTS or orig_login in BOTS:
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
                if user == orig_login:
                    display, overwrite = raw_display, True
                else:  # cuenta renombrada/fusionada: se conserva el nombre mas reciente
                    src = id_latest.get(tid_used) if tid_used else None
                    display = src[1] if (src and src[0] == user) else user
                    overwrite = False
                uid = get_uid(user, display, overwrite)
                user_msgs[uid] += 1

                snippet = make_snippet(msg_strip)
                user_day_cnt[(uid, d_str)] += 1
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
                    if len(norm) <= USER_PHRASE_MAX_LEN:
                        up = user_phrases.get(uid)
                        if up is None:
                            up = Counter()
                            user_phrases[uid] = up
                        if norm not in up:
                            user_phrase_entries += 1
                        up[norm] += 1

        for (u_id, ds), c in user_day_cnt.items():
            prev = user_best_day.get(u_id)
            if prev is None or c > prev[0] or (c == prev[0] and ds < prev[1]):
                user_best_day[u_id] = (c, ds)
        user_day_cnt.clear()

        if user_phrase_entries > user_phrase_cap:
            user_phrase_entries = 0
            for up in user_phrases.values():
                for k in [k for k, v in up.items() if v == 1]:
                    del up[k]
                user_phrase_entries += len(up)
            user_phrase_cap = max(USER_PHRASE_ENTRIES_CAP, int(user_phrase_entries * 1.5))

        if len(phrase_counts) > 400_000:
            to_drop = [k for k, v in phrase_counts.items() if v == 1]
            for k in to_drop:
                phrase_counts.pop(k, None)
                phrase_first_user.pop(k, None)
                phrase_displays.pop(k, None)

    print("Armando emotes, frases, grafico mensual, mapa diario y usuarios...")

    user_best_ch: dict[int, tuple[str, int]] = {}
    user_ch_lists: dict[int, list[tuple[int, str]]] = defaultdict(list)
    total_channel_emote_uses = sum(ch_emote_totals.values())
    all_emotes = []

    for name, meta in channel_emotes.items():
        cnt = ch_emote_totals.get(name, 0)
        uc = ch_emote_users.get(name)
        top_owner = None
        unique_users = 0
        if uc:
            unique_users = len(uc)
            owner_uid, owner_cnt = uc.most_common(1)[0]
            top_owner = {
                "login": uid_login[owner_uid],
                "displayName": uid_display[owner_uid],
                "count": owner_cnt,
            }
            for u_id, u_cnt in uc.items():
                user_ch_lists[u_id].append((u_cnt, name))
                prev = user_best_ch.get(u_id)
                if prev is None or u_cnt > prev[1] or (u_cnt == prev[1] and name < prev[0]):
                    user_best_ch[u_id] = (name, u_cnt)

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

    user_best_gl: dict[int, tuple[str, int]] = {}
    user_gl_lists: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for name, _ in gl_emote_totals.most_common(100):
        uc = gl_emote_users.get(name)
        if not uc:
            continue
        for u_id, u_cnt in uc.items():
            user_gl_lists[u_id].append((u_cnt, name))
            prev = user_best_gl.get(u_id)
            if prev is None or u_cnt > prev[1] or (u_cnt == prev[1] and name < prev[0]):
                user_best_gl[u_id] = (name, u_cnt)

    primary: dict[int, list] = {1: [], 2: [], 3: [], 4: []}
    relaxed: dict[int, list] = {1: [], 2: [], 3: [], 4: []}
    for norm, cnt in phrase_counts.items():
        if cnt < 2:
            continue
        uc = len(phrase_multi_users[norm]) if norm in phrase_multi_users else 1
        if uc < 2:
            continue
        bucket = min(len(norm.split()), 4)
        relaxed[bucket].append((uc, cnt, norm))
        if cnt >= 3 and uc >= 5:
            primary[bucket].append((uc, cnt, norm))

    phrase_items = []
    for bucket in (1, 2, 3, 4):
        items = primary[bucket] if len(primary[bucket]) >= 10 else relaxed[bucket]
        items.sort(key=lambda x: (x[0], x[1]), reverse=True)
        phrase_items.extend(items[:PHRASES_PER_TAB])
    phrase_items.sort(key=lambda x: (x[0], x[1]), reverse=True)
    top_phrases = [
        {
            "text": pretty_phrase(phrase_displays.get(norm, norm)),
            "count": cnt,
            "uniqueUsers": uc,
            "wordCount": len(norm.split()),
        }
        for uc, cnt, norm in phrase_items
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
    twitch_colors, twitch_avatars, missing_logins, banned_logins = fetch_user_profiles(sorted(profile_targets))

    top_rank = {uid_login[u]: pos for pos, u in enumerate(ranked_uids[:50], start=1)}
    gone = sorted((top_rank[l], l) for l in missing_logins if l in top_rank)
    susp = sorted((top_rank[l], l) for l in banned_logins if l in top_rank)
    if gone:
        print("AVISO: usuarios del Top 50 que ya NO existen en Twitch (renombrados, borrados o cambiaron de login):")
        for pos, l in gone:
            print(f"  #{pos} {l} ({user_msgs[uid_map[l]]} mensajes)")
        print('  Si es un renombre, agrega en USER_ALIASES:  "' + gone[0][1] + '": "nombre_nuevo"  y vuelve a ejecutar.')
    if susp:
        print("AVISO: usuarios del Top 50 suspendidos/baneados en Twitch: " + ", ".join(f"#{p} {l}" for p, l in susp))
    if not gone and not susp:
        print("Top 50: todas las cuentas siguen existiendo en Twitch.")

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

    fav_rank_cache: dict[tuple[bool, str], dict[int, int]] = {}

    def rank_in_emote(name: str, is_global: bool, u_id: int):
        key = (is_global, name)
        rm = fav_rank_cache.get(key)
        if rm is None:
            uc = (gl_emote_users if is_global else ch_emote_users).get(name) or {}
            rm = {}
            prev_cnt, prev_rank = None, 0
            ordered = sorted(uc.items(), key=lambda kv: (-kv[1], uid_login[kv[0]]))
            for pos, (o_id, o_cnt) in enumerate(ordered, start=1):
                if o_cnt != prev_cnt:
                    prev_cnt, prev_rank = o_cnt, pos
                rm[o_id] = prev_rank
            fav_rank_cache[key] = rm
        return rm.get(u_id)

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
        row = {
            "l": login,
            "d": uid_display[uid],
            "r": rank,
            "m": msgs,
            "ad": act_days,
            "st": streak,
            "tod": peak_tod,
            "t": title,
        }
        if login in twitch_colors:
            row["c"] = twitch_colors[login]
        if login in twitch_avatars:
            row["a"] = twitch_avatars[login]

        best_ch = user_best_ch.get(uid)
        best_gl = user_best_gl.get(uid)
        if best_ch:
            row["fe"] = best_ch[0]
            row["fc"] = best_ch[1]
            fr = rank_in_emote(best_ch[0], False, uid)
            tops = sorted(user_ch_lists.get(uid, []), key=lambda x: (-x[0], x[1]))[:3]
        elif best_gl:
            row["fe"] = best_gl[0]
            row["fc"] = best_gl[1]
            row["fg"] = 1
            fr = rank_in_emote(best_gl[0], True, uid)
            tops = sorted(user_gl_lists.get(uid, []), key=lambda x: (-x[0], x[1]))[:3]
        else:
            fr, tops = None, []
        if fr:
            row["fr"] = fr
        # te = 2.o y 3.o emote (el 1.o ya va en fe/fc); asi no se duplica peso
        if len(tops) > 1:
            row["te"] = [[n, c] for c, n in tops[1:3]]

        # Dia record (si solo estuvo 1 dia activo se deriva de fmd + m en el frontend)
        bd = user_best_day.get(uid)
        if bd and act_days >= 2:
            row["rd"] = bd[1][5:]  # MM-DD
            row["rc"] = bd[0]

        # Palabra/frase propia mas repetida (minimo 2 veces)
        up = user_phrases.get(uid)
        if up:
            best_p = None
            for k, v in up.items():
                if v < 2:
                    continue
                if (best_p is None or v > best_p[1]
                        or (v == best_p[1] and (len(k) > len(best_p[0]) or (len(k) == len(best_p[0]) and k < best_p[0])))):
                    best_p = (k, v)
            if best_p:
                row["pw"] = best_p[0]
                row["pc"] = best_p[1]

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

    clips_payload = build_clips(info["id"], end_date)
    if clips_payload is None and OUTPUT_DATA_FILE.exists():
        try:
            clips_payload = json.loads(OUTPUT_DATA_FILE.read_text(encoding="utf-8")).get("clips")
            if clips_payload:
                print("Clips: se conservan los de la ejecucion anterior.")
        except Exception:
            clips_payload = None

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
            "clips": "Twitch Helix API",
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
        "monthlyCounts": monthly_counts,
        "dailyActivity": daily_activity,
        "topChatters": top_chatters_summary,
        "allEmotes": all_emotes,
        "globalEmotes": {n: m["id"] for n, m in global_emotes.items() if m.get("id")},
    }
    if clips_payload:
        data_payload["clips"] = clips_payload

    users_payload = {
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
        f"{len(all_emotes)} emotes | {len(top_phrases)} frases | "
        f"{len(twitch_colors)} colores | {len(twitch_avatars)} avatares."
    )


if __name__ == "__main__":
    main()
