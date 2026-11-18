"""Offline name translation: type a patient's name in English or Arabic and get the other spelling.

Common Egyptian first and family names come from a dictionary (exact, the way they are usually written on hospital
records); any other word falls back to a letter-by-letter transliteration. The result is a *suggestion*: the staff
member can always correct it, and a field they edited by hand is never overwritten.
"""

from __future__ import annotations

import re

# (Arabic, preferred English spelling, other English spellings)
_NAMES: list[tuple[str, str, tuple[str, ...]]] = [
    ("محمد", "Mohamed", ("mohammed", "mohammad", "muhammad", "mohamad", "mohmed")),
    ("أحمد", "Ahmed", ("ahmad", "ahmet")), ("محمود", "Mahmoud", ("mahmood",)), ("علي", "Aly", ("ali",)),
    ("حسن", "Hassan", ("hasan",)), ("حسين", "Hussein", ("hussain", "hussin", "hussien", "hosein", "hossein", "husain")),
    ("إبراهيم", "Ibrahim", ("ebrahim", "ibrahem")), ("إسماعيل", "Ismail", ("ismael", "esmail", "ismaeel")),
    ("عبد الله", "Abdullah", ("abdalla", "abdallah", "abdulla", "abdella")),
    ("عبد الرحمن", "Abdelrahman", ("abdulrahman", "abdalrahman", "abdelrhman")),
    ("عبد العزيز", "Abdelaziz", ("abdulaziz", "abdelazeez")), ("عبد الحميد", "Abdelhamid", ("abdulhamid", "abdelhameed")),
    ("عبد الفتاح", "Abdelfattah", ("abdelfatah",)), ("عبد الغني", "Abdelghany", ("abdelghani", "abdelghany")),
    ("عبد المنعم", "Abdelmoneim", ("abdelmonem", "abdelmoniem")), ("عبد الحليم", "Abdelhalim", ("abdelhaleem",)),
    ("عبد السلام", "Abdelsalam", ()), ("عبد الستار", "Abdelsatar", ("abdelsattar",)), ("عبد الرازق", "Abdelrazek", ("abdelrazik",)),
    ("عمر", "Omar", ("omer",)), ("عثمان", "Osman", ("othman", "osmane")), ("يوسف", "Youssef", ("yousef", "yusuf", "youssif", "yosef")),
    ("مصطفى", "Mostafa", ("mustafa", "moustafa", "mostapha")), ("خالد", "Khaled", ("khalid",)), ("طارق", "Tarek", ("tareq", "tarik")),
    ("سعيد", "Said", ("saeed", "saied")), ("سيد", "Sayed", ("sayyed", "sayid")), ("السيد", "Elsayed", ("elsaid", "elsayyed")),
    ("صلاح", "Salah", ()), ("ماجد", "Maged", ("majed", "majid")), ("هشام", "Hisham", ("hesham",)), ("وائل", "Wael", ("wail",)),
    ("كريم", "Karim", ("kareem",)), ("ياسر", "Yasser", ("yaser", "yasir")), ("عادل", "Adel", ("adil",)), ("نبيل", "Nabil", ("nabeel",)),
    ("رمضان", "Ramadan", ()), ("جمال", "Gamal", ("jamal", "gamaal")), ("كمال", "Kamal", ("kamaal",)), ("فتحي", "Fathy", ("fathi", "fathey")),
    ("أمين", "Ameen", ("amin", "amine")), ("أشرف", "Ashraf", ()), ("أيمن", "Ayman", ("aiman",)), ("حمدي", "Hamdy", ("hamdi",)),
    ("سامي", "Samy", ("sami",)), ("سمير", "Samir", ("sameer",)), ("رضا", "Reda", ("rida", "ridha")), ("شريف", "Sherif", ("sherief", "shareef")),
    ("تامر", "Tamer", ("tamir",)), ("إسلام", "Eslam", ("islam",)), ("عماد", "Emad", ("imad",)), ("بهاء", "Bahaa", ("baha",)),
    ("هاني", "Hany", ("hani",)), ("مجدي", "Magdy", ("magdi", "majdi")), ("نادر", "Nader", ("nadir",)), ("رامي", "Ramy", ("rami",)),
    ("ممدوح", "Mamdouh", ("mamdoh",)), ("صبري", "Sabry", ("sabri",)), ("جابر", "Gaber", ("jaber", "gaber")), ("صابر", "Saber", ("sabir",)),
    ("فاطمة", "Fatma", ("fatima", "fatema", "fatmah")), ("عائشة", "Aisha", ("aysha", "aicha", "ayesha")), ("مريم", "Mariam", ("maryam", "miriam")),
    ("نور", "Nour", ("noor",)), ("سارة", "Sara", ("sarah",)), ("منى", "Mona", ("muna",)), ("هدى", "Hoda", ("huda", "houda")),
    ("هنا", "Hana", ("hanna",)), ("سلمى", "Salma", ("selma",)), ("ياسمين", "Yasmin", ("yasmine", "jasmine")), ("دعاء", "Doaa", ("dua", "doaa", "duaa")),
    ("آية", "Aya", ("ayah",)), ("إسراء", "Esraa", ("israa", "esraa")), ("رحمة", "Rahma", ("rahmah",)), ("ندى", "Nada", ("nadah",)),
    ("نهى", "Noha", ("nuha",)), ("أمل", "Amal", ()), ("أميرة", "Amira", ("ameera",)), ("فريدة", "Farida", ("fareeda", "farida")),
    ("شيماء", "Shaimaa", ("shaymaa", "shimaa", "shaima")), ("زينب", "Zeinab", ("zaynab", "zainab", "zeinap")), ("سعاد", "Soad", ("souad", "suad")),
    ("نجوى", "Nagwa", ("najwa",)), ("سناء", "Sanaa", ("sanaa", "sana")), ("ليلى", "Laila", ("layla", "leila")), ("رانيا", "Rania", ("rania", "ranya")),
    ("هالة", "Hala", ()), ("حنان", "Hanan", ()), ("منال", "Manal", ()), ("ولاء", "Walaa", ("walaa", "wala")), ("أسماء", "Asmaa", ("asma",)),
    ("عبير", "Abeer", ("abir",)), ("سمر", "Samar", ()), ("سهير", "Sohair", ("suhair", "soheir")), ("إيمان", "Eman", ("iman",)),
    ("هبة", "Heba", ("hiba",)), ("رضوى", "Radwa", ("radwa",)), ("جميلة", "Gamila", ("jamila", "gamilah")), ("ابتسام", "Ibtisam", ()),
    ("بسمة", "Basma", ()), ("ريم", "Reem", ("rim",)), ("روان", "Rawan", ()), ("لمياء", "Lamia", ("lamya",)), ("ناهد", "Nahed", ("nahid",)),
    ("صابرين", "Sabreen", ("sabrin", "sabrine")), ("شروق", "Sherouk", ("shorouk", "shourouk", "shuruq")), ("منار", "Manar", ()),
    ("ميرنا", "Mirna", ("mirna",)), ("مي", "May", ("mai",)), ("داليا", "Dalia", ("dalya",)), ("غادة", "Ghada", ("ghadah",)),
    ("نيرمين", "Nermeen", ("nermin", "nirmeen")), ("سوزان", "Susan", ("suzan", "suzanne")), ("نادية", "Nadia", ("nadya",)),
    ("سلوى", "Salwa", ()), ("وفاء", "Wafaa", ("wafa",)), ("نجلاء", "Naglaa", ("najlaa", "naglaa")), ("علا", "Ola", ("ala",)),
    ("رباب", "Rabab", ()), ("هويدا", "Howayda", ("hoyda", "huwaida")), ("إنجي", "Engy", ("injy",)), ("آمنة", "Amina", ("amna", "aminah")),
    # more common names (from the staff and patient registers)
    ("سعد", "Saad", ()), ("علاء", "Alaa", ()), ("كامل", "Kamel", ("kamil",)), ("عاطف", "Atef", ()), ("عمرو", "Amr", ("amro",)),
    ("حامد", "Hamed", ("hamid",)), ("فوزي", "Fawzy", ("fawzi",)), ("عوض", "Awad", ()), ("خميس", "Khamis", ()), ("هاجر", "Hager", ("hajar",)),
    ("فهمي", "Fahmy", ("fahmi",)), ("طه", "Taha", ()), ("منة الله", "Mennatallah", ("menatallah", "mennatullah")), ("جمعة", "Gomaa", ("gomaah",)),
    ("فؤاد", "Fouad", ("fuad",)), ("فرج", "Farag", ("faraj",)), ("سالم", "Salem", ("salim",)), ("عبد الوهاب", "Abdelwahab", ()),
    ("نصر", "Nasr", ()), ("وليد", "Walid", ("waleed",)), ("نورهان", "Nourhan", ()), ("رزق", "Rezk", ("rizk",)), ("عبده", "Abdo", ("abdou",)),
    ("سليمان", "Soliman", ("sulaiman", "suleiman")), ("لطفي", "Lotfy", ("lotfi",)), ("مدحت", "Medhat", ()), ("خليل", "Khalil", ()),
    ("ميار", "Mayar", ()), ("عبد العال", "Abdelaal", ()), ("فهيم", "Fahim", ()), ("مسعد", "Mosaad", ("mosad",)), ("صبحي", "Sobhy", ("sobhi",)),
    ("أدهم", "Adham", ()), ("سلامة", "Salama", ()), ("نورا", "Noura", ("nora",)), ("حسام", "Hossam", ("husam",)), ("مروان", "Marwan", ()),
    ("الدين", "Eldin", ("eldien", "eldine", "dien", "din", "eddin")), ("روان", "Rowan", ()), ("شعبان", "Shaaban", ("shaban",)),
    ("سامح", "Sameh", ()), ("عبد اللطيف", "Abdellatif", ()), ("درويش", "Darwish", ()), ("قطب", "Kotb", ("qotb",)), ("فاروق", "Farouk", ("farouq",)),
    ("زكي", "Zaki", ("zaky",)), ("حمادة", "Hamada", ()), ("هاشم", "Hashem", ()), ("مرسي", "Morsi", ("morsy",)), ("عبد القادر", "Abdelkader", ("abdelqader",)),
    ("عبد العاطي", "Abdelaty", ("abdelaati",)), ("عبد المجيد", "Abdelmajeed", ("abdelmageed",)), ("بدر", "Badr", ()), ("فتح الله", "Fathallah", ()),
    ("شلبي", "Shalaby", ()), ("شهد", "Shahd", ()), ("مؤمن", "Moamen", ("momen",)), ("عيد", "Eid", ()), ("مبروك", "Mabrouk", ()), ("دينا", "Dina", ()),
    ("الله", "Allah", ()), ("العربي", "Araby", ("elaraby", "alaraby")), ("عصام", "Essam", ("issam",)), ("عامر", "Amer", ()), ("رشاد", "Rashad", ()),
    ("أروى", "Arwa", ()), ("جاد", "Gad", ()), ("عبد المحسن", "Abdelmohsen", ()), ("صالح", "Saleh", ()), ("أماني", "Amany", ("amani",)),
    ("زكريا", "Zakaria", ("zakariya",)), ("منصور", "Mansour", ()), ("عبد الرؤوف", "Abdelraouf", ()), ("خلف", "Khalaf", ()), ("دنيا", "Donia", ("donya",)),
    ("موسى", "Mousa", ("moussa", "musa")), ("سحر", "Sahar", ()), ("عبد ربه", "Abdrabo", ("abdrabou",)), ("ماهر", "Maher", ()), ("خاطر", "Khater", ()),
    ("سلام", "Salam", ()), ("توفيق", "Tawfik", ("tawfiq",)), ("ياقوت", "Yakout", ()), ("جوزيف", "Joseph", ()), ("فاضل", "Fadel", ()),
    ("النبي", "Naby", ("elnaby",)), ("رحاب", "Rehab", ()), ("زيدان", "Zidan", ()), ("شرف", "Sharaf", ()), ("البهي", "Bahy", ("elbahy",)),
    ("عبد الحفيظ", "Abdelhafeez", ()), ("يسري", "Yousry", ("yousery", "yosri")), ("أبو", "Abo", ("abu", "abou")), ("حجازي", "Hegazy", ()),
    ("علياء", "Alya", ()), ("الحديدي", "Hadidy", ("elhadidy",)), ("ثابت", "Thabet", ()), ("فرح", "Farah", ()), ("عزيز", "Aziz", ()),
    ("وجيه", "Wageh", ()), ("عبد التواب", "Abdeltawab", ()), ("جلال", "Galal", ()), ("ميادة", "Mayada", ("maiada",)), ("رشا", "Rasha", ()),
    ("أسامة", "Ossama", ("osama", "usama")), ("عيسى", "Issa", ()), ("يونس", "Younes", ()), ("طلعت", "Talaat", ()), ("زغلول", "Zaghloul", ()),
    ("يسرا", "Yosra", ("yousra",)), ("فرحات", "Farhat", ()), ("بسام", "Bassam", ()), ("رجب", "Ragab", ()), ("وجدي", "Wagdy", ()),
    ("شكري", "Shokry", ()), ("محروس", "Mahrous", ()), ("مجيد", "Majeed", ()), ("بكر", "Bakr", ()), ("حسنين", "Hassanin", ()), ("إمام", "Emam", ("imam",)),
    ("الشيخ", "Sheikh", ("elsheikh",)), ("ريهام", "Reham", ()), ("بدوي", "Badawy", ()), ("مسعود", "Masoud", ()), ("عبد المقصود", "Abdelmaqsoud", ("abdelmaksoud", "maksoud")),
    ("الغمري", "Elghamry", ()), ("عزت", "Ezzat", ()), ("عبد النبي", "Abdelnaby", ()), ("بسيوني", "Basuny", ("bassiouny", "basiony")), ("حلمي", "Helmy", ()),
    ("معوض", "Moawad", ()), ("فايز", "Fayez", ()), ("عمار", "Ammar", ()), ("بسنت", "Bassant", ()), ("حبيبة", "Habiba", ()), ("مختار", "Mokhtar", ()),
    ("عبد الغفار", "Abdelghafar", ()), ("رشوان", "Rashwan", ()), ("شوقي", "Shawky", ()), ("حسناء", "Hasnaa", ()), ("خطاب", "Khattab", ()),
    ("منة", "Menna", ()), ("عطا الله", "Atallah", ()), ("الدسوقي", "Desouky", ("dessouky", "eldesouky")), ("تسنيم", "Tasneem", ()), ("صادق", "Sadeq", ("sadek",)),
    ("عبد الرازق", "Abdelrazeq", ()), ("نانسي", "Nancy", ()), ("عبد الجواد", "Abdelgawad", ()), ("أبو زيد", "Abozied", ("abozeid",)), ("فراج", "Farrag", ()),
    ("عبد الهادي", "Abdelhady", ()), ("فريد", "Farid", ()), ("زين", "Zain", ("zein",)), ("بركات", "Barakat", ()), ("شاهندة", "Shahenda", ()),
    ("الحليم", "Haleem", ()), ("لبنى", "Lobna", ()), ("الدهشان", "Dahshan", ()), ("الهادي", "Hady", ()), ("كشك", "Keshk", ()), ("نعمان", "Noaman", ()),
    ("هند", "Hend", ("hind",)), ("محسن", "Mohsen", ()), ("فايد", "Fayed", ()), ("الجوهري", "Elgohary", ()), ("ميشيل", "Michel", ()), ("تادرس", "Tadros", ()),
    ("الشامي", "Shamy", ()), ("شمس", "Shams", ()), ("هيثم", "Haitham", ()), ("الهامي", "Elhamy", ()), ("ميرفت", "Mervat", ()), ("أمير", "Amir", ()),
    ("جبر", "Gabr", ()), ("قاسم", "Kasem", ("qasem",)), ("شيرين", "Sherin", ("shereen",)), ("النجار", "Nagar", ()),
    ("منير", "Mounir", ("monir",)), ("رحمي", "Rahmy", ()), ("نجاح", "Nagah", ()), ("أحلام", "Ahlam", ()), ("ابتهال", "Ebtehal", ()),
    ("هبة الله", "Hebatallah", ()), ("رنا", "Rana", ()), ("رضوان", "Radwan", ()), ("البنا", "Elbanna", ("banna",)),
    ("نهال", "Nehal", ()), ("يحيى", "Yehia", ("yahia", "yahya", "yehya")), ("البربري", "Elbarbary", ("barbary",)),
    # family names / words
    ("عوض الله", "Awadallah", ("awadalla", "awdallah", "awdalla")), ("شحاتة", "Shehata", ("shehatah", "shihata")), ("خليفة", "Khalifa", ("khalefa",)),
    ("هارون", "Haroun", ("haron", "harun")), ("حمودة", "Hamouda", ("hamoda", "hamouda")), ("محجوب", "Mahgoub", ("mahgub",)),
    ("رباح", "Rabah", ()), ("الشاذلي", "Elshazly", ("shazly", "elshazli")), ("البحيري", "Elbehiry", ("elbeheiry",)),
    ("النجار", "Elnaggar", ("naggar", "elnajjar")), ("الجمل", "Elgamal", ()), ("عطية", "Attia", ("atteya", "attiya")), ("مقار", "Maqar", ("makar",)),
    ("فرغلي", "Farghaly", ("farghali",)), ("صدقي", "Sedik", ("sedky", "sidqi", "sedik")), ("عثمان", "Othman", ()), ("بلال", "Belal", ("bilal",)),
    ("غرب", "West", ()), ("الإسكندرية", "Alexandria", ("alex",)),
]

_AR2EN: dict[str, str] = {}
_EN2AR: dict[str, str] = {}


def _ar_key(word: str) -> str:
    w = re.sub(r"[ً-ٰٟـ]", "", word)          # diacritics, tatweel
    w = re.sub("[أإآٱ]", "ا", w).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return w.strip()


def _en_key(word: str) -> str:
    return re.sub(r"[^a-z]", "", word.lower())


for _ar, _en, _alts in _NAMES:
    _AR2EN.setdefault(_ar_key(_ar.replace(" ", "")), _en)
    _EN2AR.setdefault(_en_key(_en), _ar)
    for _a in _alts:
        _EN2AR.setdefault(_en_key(_a), _ar)

# fall-back letter mappings
_AR_LETTERS = {
    "ا": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "g", "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z",
    "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "k", "ك": "k",
    "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "o", "ي": "y", "ء": "", "ئ": "e", "ؤ": "o", "ى": "a", "ة": "a",
}
_VOWELS = set("aeiouy")
_EN_DIGRAPHS = [("sh", "ش"), ("kh", "خ"), ("gh", "غ"), ("th", "ث"), ("ch", "تش"), ("ph", "ف"), ("ou", "و"), ("oo", "و"),
                ("ee", "ي"), ("aa", "ا"), ("ei", "ي"), ("ai", "ي")]
_EN_LETTERS = {"a": "ا", "b": "ب", "c": "ك", "d": "د", "e": "ي", "f": "ف", "g": "ج", "h": "ه", "i": "ي", "j": "ج", "k": "ك",
               "l": "ل", "m": "م", "n": "ن", "o": "و", "p": "ب", "q": "ق", "r": "ر", "s": "س", "t": "ت", "u": "و", "v": "ف",
               "w": "و", "x": "كس", "y": "ي", "z": "ز"}


def has_arabic(text: str) -> bool:
    return bool(re.search(r"[؀-ۿ]", text or ""))


def _word_to_english(word: str) -> str:
    key = _ar_key(word)
    if key in _AR2EN:
        return _AR2EN[key]
    if key.startswith("ال") and len(key) > 3:           # the definite article: El + name
        rest = _word_to_english(key[2:])
        return "El" + rest.lower() if rest else ""
    out: list[str] = []
    for i, ch in enumerate(key):
        latin = _AR_LETTERS.get(ch, "")
        # no short vowels in Arabic: put an "a" between two consonants so the result can be read
        if out and latin and latin[0] not in _VOWELS and out[-1][-1:] not in _VOWELS and ch not in "اويى":
            out.append("a")
        out.append(latin)
    s = "".join(out)
    return (s[:1].upper() + s[1:]) if s else ""


def _word_to_arabic(word: str) -> str:
    key = _en_key(word)
    if not key:
        return ""
    if key in _EN2AR:
        return _EN2AR[key]
    for pre in ("abdel", "abdul", "abdal"):              # Abdel-anything: "عبد ال" + the rest
        if key.startswith(pre) and len(key) > len(pre) + 2:
            rest = _word_to_arabic(key[len(pre):])
            return "عبد ال" + (rest[2:] if rest.startswith("ال") else rest)
    for art in ("el", "al"):                              # El-Sayed / Al Sayed / ElNaqeb
        if key.startswith(art) and len(key) > 4:
            rest = _EN2AR.get(key[2:]) or _word_to_arabic(key[2:])
            return "ال" + (rest[2:] if rest.startswith("ال") else rest)
    key = re.sub(r"([bcdfghjklmnpqrstvwxz])\1", r"\1", key)    # doubled consonants are written once (Moussad, Hassn)
    first = {"a": "ا", "e": "إ", "i": "إ", "o": "أ", "u": "أ"}.get(key[0], "")
    if first:                                            # a name that starts with a vowel starts with alef
        return first + _word_to_arabic_tail(key[1:])
    return _word_to_arabic_tail(key)


def _word_to_arabic_tail(key: str) -> str:
    if not key:
        return ""
    out, i = [], 0
    while i < len(key):
        for dg, ar in _EN_DIGRAPHS:
            if key.startswith(dg, i):
                out.append(ar)
                i += len(dg)
                break
        else:
            ch = key[i]
            if ch in "aeiou" and 0 < i < len(key) - 1:   # inner short vowels are not written in Arabic
                if ch in "ou" and i + 1 < len(key) and key[i + 1] not in "aeiou":
                    out.append(_EN_LETTERS[ch])
            elif ch == "a" and i == len(key) - 1:
                out.append("ة" if False else "ا")
            else:
                out.append(_EN_LETTERS.get(ch, ""))
            i += 1
    return "".join(out)


def to_english(arabic: str) -> str:
    words = [w for w in re.split(r"\s+", (arabic or "").strip()) if w]
    out, i = [], 0
    while i < len(words):
        if i + 1 < len(words) and _ar_key(words[i] + words[i + 1]) in _AR2EN:     # "عبد الغني", "عوض الله"
            out.append(_AR2EN[_ar_key(words[i] + words[i + 1])])
            i += 2
            continue
        out.append(_word_to_english(words[i]))
        i += 1
    return " ".join(x for x in out if x)


def to_arabic(english: str) -> str:
    # "Abdel Rahman" style names: try gluing neighbouring words first ("abdelrahman")
    words = [w for w in re.split(r"[\s\-]+", (english or "").strip()) if w]
    out, i = [], 0
    while i < len(words):
        if i + 1 < len(words) and _en_key(words[i]) in ("el", "al", "abdel", "abdul", "abd") and \
                _en_key(words[i] + words[i + 1]) not in _EN2AR:
            out.append(_word_to_arabic(words[i] + words[i + 1]))    # "Abdel Ghany", "El Sayed" read as one name
            i += 2
            continue
        if i + 1 < len(words) and _en_key(words[i] + words[i + 1]) in _EN2AR:
            out.append(_EN2AR[_en_key(words[i] + words[i + 1])])
            i += 2
            continue
        out.append(_word_to_arabic(words[i]))
        i += 1
    return " ".join(x for x in out if x)


def counterpart(text: str) -> tuple[str, str]:
    """(language of the text, the same name in the other language): ("ar", English) for Arabic input and vice versa."""
    text = (text or "").strip()
    if not text:
        return "", ""
    if has_arabic(text):
        return "ar", to_english(text)
    return "en", to_arabic(text)
