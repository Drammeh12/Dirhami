"""Arabic speech from fully vowelled text, with the Piper ar_JO voice run through onnxruntime.
Vowelled Arabic is close to phonemic, so the text is turned into espeak-style IPA by rule."""
import json, re, sys, wave
import numpy as np, onnxruntime as ort

M = __file__.rsplit("/", 1)[0] + "/vits-piper-ar_JO-kareem-medium/"
CFG = json.load(open(M + "ar_JO-kareem-medium.onnx.json"))
IDS = CFG["phoneme_id_map"]

CONS = {"ب": "b", "ت": "t", "ث": "θ", "ج": "ʒ", "ح": "ħ", "خ": "x", "د": "d", "ذ": "ð", "ر": "r", "ز": "z", "س": "s", "ش": "ʃ",
        "ص": "sˤ", "ض": "dˤ", "ط": "tˤ", "ظ": "ðˤ", "ع": "ʕ", "غ": "ɣ", "ف": "f", "ق": "q", "ك": "k", "ل": "l", "م": "m", "ن": "n",
        "ه": "h", "و": "w", "ي": "j", "ء": "ʔ", "أ": "ʔ", "إ": "ʔ", "ؤ": "ʔ", "ئ": "ʔ", "ة": "t", "ى": ""}
SUN = set("تثدذرزسشصضطظلن")
FATHA, DAMMA, KASRA, SUKUN, SHADDA = "َ", "ُ", "ِ", "ْ", "ّ"
TAN = {"ً": "an", "ٌ": "un", "ٍ": "in"}
SHORT = {FATHA: "a", DAMMA: "u", KASRA: "i"}
DAGGER = "ٰ"
MARKS = set([FATHA, DAMMA, KASRA, SUKUN, SHADDA, DAGGER, *TAN])


def word_ipa(w: str, initial: bool, prev_cons: bool = False) -> str:
    # Split into letters each with its marks.
    units = []
    for ch in w:
        if ch in MARKS and units:
            units[-1][1].append(ch)
        elif ch not in MARKS:
            units.append([ch, []])
    out = []
    i = 0
    # The article, with or without a one-letter prefix (و ف ب ك ل + vowel).
    def art_at(k):
        return k + 1 < len(units) and units[k][0] == "ا" and units[k + 1][0] == "ل" and not units[k][1]
    pre = ""
    if len(units) > 2 and units[0][0] in "وفبكل" and units[0][1] and art_at(1):
        pre = CONS[units[0][0]] + SHORT.get(units[0][1][0], "a")
        i = 1
    elif len(units) > 2 and units[0][0] == "ل" and KASRA in units[0][1] and units[1][0] == "ل" and not [m for m in units[1][1] if m in SHORT]:  # لِلْ = li + al
        out.append("li")
        nxt = units[2][0] if len(units) > 2 else ""
        if nxt in SUN and SHADDA in units[2][1]:
            pass
        else:
            out.append("l")
        i = 2
    if i in (0, 1) and art_at(i) and len(units) > i + 2:
        nxt = units[i + 2]
        lead = pre if pre else ("ʔa" if initial else ("i" if prev_cons else "") if not out else "")
        out.append(lead)
        if not (nxt[0] in SUN and SHADDA in nxt[1]):
            out.append("l")
        i += 2
        if i < len(units) and units[i][0] == "ا" and not units[i][1]:  # the article before a wasl alif
            out.append("i"); i += 1
    elif pre:
        i = 0
    # Hamzat al-wasl: a bare initial alif followed by a consonant.
    if i == 0 and units and units[0][0] == "ا" and not units[0][1]:
        if initial:
            out.append("ʔi")
        elif prev_cons:
            out.append("i")
        i = 1
    while i < len(units):
        ch, mk = units[i]
        last = i == len(units) - 1
        prev_v = out[-1][-1] if out and out[-1] else ""
        if ch == "آ":
            out.append("ʔaː"); i += 1; continue
        if ch in "اى":
            if mk and mk[0] in TAN:
                out.append(TAN[mk[0]]); i += 1; continue
            if i > 0 and "\u064b" in units[i - 1][1]:
                i += 1; continue
            if prev_v == "a":
                out[-1] += "ː"
            elif prev_v in ("", "ː") or prev_v not in "aiuː":
                out.append("aː")
            i += 1; continue
        if ch in "وي" and not mk:
            longv = "uː" if ch == "و" else "iː"
            if prev_v == longv[0]:
                out[-1] += "ː"; i += 1; continue
            if prev_v not in "aiuː" and i > 0:  # consonant before, no vowel written: a long vowel
                out.append(longv); i += 1; continue
        c = CONS.get(ch, "")
        if ch == "ة" and not [m for m in mk if m in SHORT or m in TAN]:
            out.append("a"); i += 1; continue
        if SHADDA in mk:
            c = c + c
        out.append(c)
        for m in mk:
            if m in SHORT:
                out.append(SHORT[m])
            elif m in TAN:
                out.append(TAN[m])
            elif m == DAGGER:
                out.append("aː")
        i += 1
    return "".join(out)


def stress(ipa: str) -> str:
    # Syllables by nucleus; heavy = long vowel or closed. Stress the last superheavy, else the penult if heavy, else the antepenult.
    toks = re.findall(r"[aiu]ː?|ʔ|[^aiuː]ˤ?", ipa)
    nuc = [k for k, x in enumerate(toks) if x[0] in "aiu"]
    if len(nuc) < 2:
        return ipa
    def weight(n):
        k = nuc[n]
        end = nuc[n + 1] - 1 if n + 1 < len(nuc) else len(toks)
        coda = end - k - 1
        return (2 if toks[k].endswith("ː") else 1) + max(0, coda)
    last = len(nuc) - 1
    if weight(last) >= 3:
        s = last
    elif weight(last - 1) >= 2 or len(nuc) == 2:
        s = last - 1
    else:
        s = last - 2
    k = nuc[s]
    onset = k - 1 if k > 0 and toks[k - 1][0] not in "aiu" else k
    toks.insert(onset, "ˈ")
    return "".join(toks)


def text_ipa(text: str) -> str:
    parts = re.findall(r"[؀-ۿ]+|[.,!?؟،:]", text)
    out, initial, prev_cons = [], True, False
    for p in parts:
        if re.fullmatch(r"[.,!?؟،:]", p):
            out.append({"،": ",", "؟": "?"}.get(p, p)); initial = p in ".!?؟"
            continue
        w = stress(word_ipa(p, initial, prev_cons))
        out.append(" " + w)
        prev_cons = bool(w) and w[-1] not in "aiuː"
        initial = False
    return "".join(out).strip()


sess = ort.InferenceSession(M + "ar_JO-kareem-medium.onnx")


def synth(text: str, length=1.0):
    ipa = text_ipa(text)
    ids = list(IDS["^"]) + list(IDS["_"])
    for ch in ipa:
        if ch in IDS:
            ids += IDS[ch] + IDS["_"]
    ids += IDS["$"]
    inf = CFG["inference"]
    audio = sess.run(None, {"input": np.array([ids], dtype=np.int64), "input_lengths": np.array([len(ids)], dtype=np.int64),
                            "scales": np.array([inf["noise_scale"], length, inf["noise_w"]], dtype=np.float32)})[0]
    return ipa, np.clip(np.asarray(audio).reshape(-1), -1, 1)


def save(a, fn, sr=22050):
    with wave.open(fn, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((a * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    ipa, a = synth(sys.argv[1]); print(ipa, round(len(a) / 22050, 2)); save(a, sys.argv[2])


# Pauses at punctuation, like a person reading: each phrase is spoken on its own and followed by
# a silence that depends on the mark (comma short, colon longer, full stop longest).
PAUSE = {"،": 0.28, ",": 0.28, "؛": 0.35, ":": 0.35, ".": 0.55, "؟": 0.55, "?": 0.55, "!": 0.55}


def _trim(a, thr=0.008, pad=0.03, sr=22050):
    idx = np.where(np.abs(a) > thr)[0]
    if not len(idx):
        return a[:0]
    p = int(pad * sr)
    return a[max(0, idx[0] - p): idx[-1] + p]


def synth_paced(text: str, length=1.0, sr=22050):
    parts = re.findall(r"[^،,؛:.؟?!]+[،,؛:.؟?!]?", text)
    out, ipas = [], []
    for k, part in enumerate(parts):
        part = part.strip()
        if not re.search(r"[؀-ۿ]", part):
            continue
        ipa, a = synth(part, length)
        ipas.append(ipa)
        out.append(_trim(a))
        mark = part[-1] if part[-1] in PAUSE else ""
        if k < len(parts) - 1:
            out.append(np.zeros(int(PAUSE.get(mark, 0.12) * sr), dtype=np.float32))
    return " | ".join(ipas), np.concatenate(out) if out else np.zeros(1, dtype=np.float32)
