# -*- coding: utf-8 -*-
"""Turn the raw text of a CV into structured fields.

Rule-based on purpose: every value can be explained to the recruiter. It
extracts skills (through a finder supplied by the caller, so the career taxonomy
and its aliases are used), years of experience (from date ranges), the
jobs held (title, employer, period), languages, and the highest degree level.
Address, photo, age and sex are NOT extracted, so they cannot reach the score.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

DEGREE_LABELS = {0: "", 1: "Baccalauréat", 2: "Bac+2 (BTS/DUT/HND)", 3: "Licence / Bachelor",
                 4: "Master / Ingénieur", 5: "Doctorat"}

SECTION_WORDS = {
    "experience": ["experience", "experiences", "experience professionnelle", "experiences professionnelles",
                   "parcours professionnel", "work experience", "work history", "professional experience",
                   "employment history", "stages et experiences", "experience et stages"],
    "education": ["formation", "formations", "education", "etudes", "parcours academique", "diplomes",
                  "academic background", "cursus", "formation academique", "education and training",
                  "formation et diplomes"],
    "skills": ["competences", "competences techniques", "skills", "technical skills", "outils",
               "technologies", "competences cles", "key skills", "savoir-faire", "hard skills", "soft skills"],
    "languages": ["langues", "languages", "competences linguistiques"],
    "other": ["profil", "profile", "resume", "summary", "objectif", "objective", "centres d'interet",
              "interests", "loisirs", "hobbies", "references", "certifications", "projets", "projects",
              "contact", "coordonnees", "informations personnelles", "a propos", "about me"],
}
_HEADING = {}
for _cat, _words in SECTION_WORDS.items():
    for _w in _words:
        _HEADING[_w] = _cat

_MONTHS = {"jan": 1, "fev": 2, "feb": 2, "mar": 3, "avr": 4, "apr": 4, "mai": 5, "may": 5, "juin": 6,
           "jun": 6, "juil": 7, "jul": 7, "aou": 8, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_PRESENT = r"(?:present|aujourd'hui|aujourdhui|actuel|actuellement|ce jour|en cours|now|current|ongoing|date)"
_YEAR = r"(?:19|20)\d{2}"
_MONTH_PREFIX = r"(?:(?:[a-z]{3,9}\.?|\d{1,2}[/.])\s*)?"
_RANGE = re.compile(
    r"(?P<s>" + _MONTH_PREFIX + _YEAR + r")\s*(?:-|to|\sa\s|au|jusqu'?a|jusqu'?en|until|->)\s*"
    r"(?P<e>" + _MONTH_PREFIX + _YEAR + r"|" + _PRESENT + r")")
_SINCE = re.compile(r"(?:depuis|since|from)\s+(?P<s>" + _MONTH_PREFIX + _YEAR + r")")
# « 2014-17 » (two-digit end year) and « Feb-Jun 2016 » (the start month has no year of its own)
_RANGE_SHORT = re.compile(r"(?P<s>" + _MONTH_PREFIX + _YEAR + r")\s*-\s*(?P<e>\d{2})(?!\d|[/.]\d|\s*(?:ans?|years?|yrs|%|\+))")
_MONTH_WORD = (r"(?:jan(?:uary|vier)?|feb(?:ruary)?|fev(?:rier)?|mar(?:ch|s)?|apr(?:il)?|avr(?:il)?|may|mai|jun(?:e)?|"
               r"juin|jul(?:y)?|juil(?:let)?|aug(?:ust)?|aou(?:t)?|sep(?:t(?:ember|embre)?)?|oct(?:ober|obre)?|"
               r"nov(?:ember|embre)?|dec(?:ember|embre)?)")
_RANGE_MONTHS = re.compile(r"\b(?P<m>" + _MONTH_WORD + r")\.?\s*-\s*(?P<e>" + _MONTH_WORD + r"\.?\s+" + _YEAR + r")")
_EXPLICIT_YEARS = re.compile(
    r"(\d{1,2})\+?\s*(?:ans?|years?|yrs)\s+(?:(?:d'?|of)\s*)?(?:experience|exp)\b")
# « Développeur - Société X », « Développeur chez X », « Developer at X », « X | Développeur »
# (applied after the spaces were collapsed, so a single space on each side is enough)
_ROLE_SPLIT = re.compile(r" (?:[-–—@]|chez|at|à) |\||, ", re.I)
_ROLE_TRIM = " -–—|:,;()"
MAX_ROLE_CHARS = 80

_DEGREE_RULES = [
    (5, r"\bdoctorat\b|\bphd\b|\bph\.d\b|\bdoctorate\b|\bdoctoral\b|\bdoctor of\b"),
    (4, r"(?<!scrum )(?<!web )\bmasters?\b|\bmsc\b|\bm\.sc\b|\bmba\b|\bingenieur\b|\bingenieure\b"
        r"|\bengineering degree\b|\bmaitrise\b|\bbac\s*\+\s*[45]\b|\bm\.s\b|\bm\.a\b|\bm\.?eng\b"
        r"|\bms\b(?=\s*[:,]|\s+(?:in|of)\b)|\bpost[- ]?graduat\w*"),
    (3, r"\blicence\b|\bbachelors?\b|\bbsc\b|\bb\.sc\b|\bbac\s*\+\s*3\b|\bhnd level 6\b|\bbba\b|\bb\.s\b"
        r"|\bb\.a\b|\bb\.?tech\b|\bb\.?eng\b|\b(?:bs|ba)\b(?=\s*[:,]|\s+(?:in|of)\b)"),
    (2, r"\bbts\b|\bdut\b|\bhnd\b|\bbac\s*\+\s*2\b|\bassociate degree\b|\bdeug\b|\bassociates? (?:of|in)\b"
        r"|\bassociate's\b"),
    (1, r"\bbaccalaureat\b|\bprobatoire\b|\bbac\b(?!\s*\+)|\ba[- ]levels?\b|\bhigh ?school(?:diploma)?\b|\bgce\b|\bged\b"),
]
_STRICT_DEGREE_RULES = [
    (5, r"\bdoctorate\b|\bdoctorat\b|\bph\.?d\b|\bdoctor of\b"),
    (4, r"\bmasters? (?:of|in)\b|\bmaster's\b|\bmsc\b|\bm\.sc\b|\bmba\b|\bpost[- ]?graduate degree\b"
        r"|\bdiplome d'?ingenieur\b|\bengineering degree\b|\bmaster (?:en|2|1)\b"),
    (3, r"\bbachelors? (?:of|in|degree)\b|\bbachelor's\b|\bbsc\b|\bb\.sc\b|\blicence\b|\bdegree of engineer\b"),
    (2, r"\bassociate degree\b|\bdiploma of\b|\bhigher diploma\b|\bbts\b|\bdut\b"),
]
_LANG_RULES = {
    "fr": r"\bfrancais\b|\bfrench\b|\bfrancophone\b",
    "en": r"\banglais\b|\benglish\b|\banglophone\b",
}
_STOP_FR = set("le la les de des du un une et en au aux pour par sur dans avec sans est sont je mon ma mes "
               "ce cette ces qui que dont ou ainsi chez entre vers sous plus tres".split())
_STOP_EN = set("the and for with from that this are was were have has been your you our their his her its "
               "into over under about between through during while where which who".split())


def normalize(text):
    """Lower case, no accents, simple quotes and dashes, one space between words."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = (text.replace("’", "'").replace("‘", "'").replace("–", "-")
            .replace("—", "-").replace("−", "-").replace(" ", " "))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return text


@dataclass
class ParsedCV:
    skills: list = field(default_factory=list)
    years: Optional[float] = None
    years_source: str = ""            # 'ranges', 'explicit' or ''
    experiences: list = field(default_factory=list)   # [{'title', 'employer', 'start', 'end'}]
    languages: list = field(default_factory=list)
    degree: int = 0
    sections: list = field(default_factory=list)
    confidence: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def degree_label(self):
        return DEGREE_LABELS.get(self.degree, "")

    @property
    def looks_like_cv(self):
        """False when nothing of a CV was recognised: such a text must not receive a score."""
        return bool(self.skills or self.years or self.degree or self.sections or self.experiences)

    def low_confidence_fields(self, threshold=0.7):
        return sorted(name for name, value in self.confidence.items() if value < threshold)


# ----------------------------------------------------------------- sections
def _heading_of(norm_line):
    """Category of a section title (« Expérience professionnelle »...), or None."""
    key = re.sub(r"[^a-z' +-]", " ", norm_line).strip(" :-_+")
    key = re.sub(r"\s+", " ", key)
    # Une ligne « Expérience : 2019 - 2023 » est une donnée, pas un titre de section.
    if key and len(key) <= 40 and not re.search(r"\d", norm_line):
        return _HEADING.get(key)
    return None


def _split_lines(text):
    """{section: [lines]} with the lines exactly as written (accents and capitals kept)."""
    sections = {"header": []}
    current = "header"
    for line in text.split("\n"):
        heading = _heading_of(normalize(line))
        if heading:
            current = heading
            sections.setdefault(current, [])
            continue
        sections[current].append(line)
    return sections


def split_sections(norm_text):
    return {k: "\n".join(v) for k, v in _split_lines(norm_text).items()}


# -------------------------------------------------------------------- years
def _month_of(token):
    """Month (1-12) written before the year of a date token, or 1 when there is none."""
    m = re.match(r"(\d{1,2})[/.]", token)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    w = re.match(r"([a-z]{3,9})", token)
    if not w:
        return 1
    word = w.group(1)
    for prefix in ("juin", "juil"):
        if word.startswith(prefix):
            return _MONTHS[prefix]
    return _MONTHS.get(word[:3], 1)


def _to_index(token, today):
    """Months since year 0 of a date token (« mars 2019 », « 03/2019 », « présent »)."""
    token = token.strip()
    if re.fullmatch(_PRESENT, token):
        return today.year * 12 + today.month - 1
    year = int(re.search(_YEAR, token).group(0))
    return year * 12 + _month_of(token) - 1


def _valid_interval(start, end, now):
    return end >= start and end - start <= 50 * 12 and 1970 * 12 <= start <= now


def _find_ranges(norm):
    """[(start token, end token, position)] of every date range of a normalised text, in reading order."""
    found = [(m.group("s"), m.group("e"), m.start()) for m in _RANGE.finditer(norm)]
    for m in _RANGE_SHORT.finditer(norm):
        start_year = int(re.search(_YEAR, m.group("s")).group(0))
        end_year = start_year // 100 * 100 + int(m.group("e"))
        end_year = end_year + 100 if end_year < start_year else end_year
        if end_year - start_year <= 50:
            found.append((m.group("s"), str(end_year), m.start()))
    for m in _RANGE_MONTHS.finditer(norm):
        year = re.search(_YEAR, m.group("e")).group(0)
        found.append(("%s %s" % (m.group("m"), year), m.group("e"), m.start()))
    return sorted(found, key=lambda item: item[2])


def _collect_intervals(text, today):
    now = today.year * 12 + today.month - 1
    intervals = []
    for start, end, _pos in _find_ranges(text):
        s, e = _to_index(start, today), _to_index(end, today)
        if _valid_interval(s, e, now):
            intervals.append((s, min(e, now)))
    for m in _SINCE.finditer(text):
        s = _to_index(m.group("s"), today)
        if 1970 * 12 <= s <= now:
            intervals.append((s, now))
    return intervals


def compute_years(text, today=None):
    """Sum of the months covered by date ranges, overlaps counted once."""
    intervals = _collect_intervals(text, today or date.today())
    if not intervals:
        return None
    intervals.sort()
    total, cur_s, cur_e = 0, intervals[0][0], intervals[0][1]
    for s, e in intervals[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
    total += cur_e - cur_s
    return round(total / 12.0, 1)


# ------------------------------------------------------------- jobs held
def _split_role(text):
    """(title, employer) from « Développeur Python - Société X », or None."""
    parts = [p.strip(_ROLE_TRIM) for p in _ROLE_SPLIT.split(" ".join(text.split()))]
    parts = [p for p in parts if p]
    if not parts or len(parts[0]) > MAX_ROLE_CHARS or parts[0].endswith("."):
        return None
    employer = parts[1] if len(parts) > 1 and len(parts[1]) <= MAX_ROLE_CHARS else ""
    return parts[0], employer


def _date_label(token, today):
    if re.fullmatch(_PRESENT, token.strip()):
        return "présent"
    year, month = divmod(_to_index(token, today), 12)
    return "%04d-%02d" % (year, month + 1)


BULLETS = ("•", "-", "*", "–", "·", "▪", "◦")


def _is_title_like(text):
    """A short line that is not a bullet, a sentence or a section heading."""
    text = text.strip()
    return (bool(text) and len(text) <= MAX_ROLE_CHARS and not text.startswith(BULLETS)
            and not text.endswith((".", ":")) and not _heading_of(normalize(text)))


def _role_below(lines, index, consumed):
    """(title, employer) when the dates come first and the job below them (« 01/2023 - Actuel », « Titre »,
    « Employeur | Ville | Contrat »). The lines used are added to ``consumed``."""
    found = []
    for pos in range(index + 1, len(lines)):
        text = lines[pos].strip()
        norm = normalize(text)
        if text and (_find_ranges(norm) or _heading_of(norm)):
            break
        if text:
            found.append((pos, text))
        if len(found) == 2:
            break
    if not found or not _is_title_like(found[0][1]):
        return None
    role = _split_role(found[0][1])
    if not role:
        return None
    consumed.add(found[0][0])
    employer = role[1]
    if len(found) > 1 and _is_title_like(found[1][1]):
        employer = re.split(r"[|,]", found[1][1])[0].strip(_ROLE_TRIM) or employer
        consumed.add(found[1][0])
    return role[0], employer


def _role_for(lines, index, before, previous, consumed):
    if before:
        return _split_role(before)
    if _is_title_like(previous):
        return _split_role(previous)
    return _role_below(lines, index, consumed) or _split_role(previous)


def extract_experiences(lines, today=None):
    """Jobs held: [{'title', 'employer', 'start', 'end'}], one per date range.

    The job is the text before the dates on the same line, or else the short line above them, or else (dates
    first, as in many CV templates) the lines below them. A value that is not clearly a job title is skipped."""
    today = today or date.today()
    now = today.year * 12 + today.month - 1
    jobs, previous, consumed = [], "", set()
    for index, line in enumerate(lines):
        if index in consumed:
            continue
        norm = normalize(line)
        ranges = _find_ranges(norm)
        if not ranges:
            previous = line.strip() or previous
            continue
        start, end, position = ranges[0]
        before = (line[:position] if len(norm) == len(line) else "").strip(_ROLE_TRIM)
        role = _role_for(lines, index, before, previous, consumed)
        previous = ""
        if not role or not _valid_interval(_to_index(start, today), _to_index(end, today), now):
            continue
        jobs.append({"title": role[0], "employer": role[1],
                     "start": _date_label(start, today), "end": _date_label(end, today)})
    return jobs


# ------------------------------------------------------------------ the rest
def detect_degree(text, rules=None):
    best = 0
    for level, pattern in rules or _DEGREE_RULES:
        if re.search(pattern, text):
            best = max(best, level)
    return best


def text_language(norm_text):
    words = re.findall(r"[a-z']+", norm_text)
    fr = sum(1 for w in words if w in _STOP_FR)
    en = sum(1 for w in words if w in _STOP_EN)
    if fr + en < 5:
        return None
    return "fr" if fr >= en else "en"


def _parse_skills(result, norm, sections, finder):
    all_skills = set(finder(norm))
    in_section = set(finder(sections["skills"])) if sections.get("skills") else set()
    result.skills = sorted(all_skills)
    if all_skills:
        scores = [0.9 if s in in_section else 0.75 for s in all_skills]
        result.confidence["skills"] = round(sum(scores) / len(scores), 2)
    else:
        result.confidence["skills"] = 0.0


def _parse_years(result, norm, sections, today):
    if sections.get("experience", "").strip():
        exp_text = sections["experience"]
    else:
        exp_text = "\n".join(v for k, v in sections.items() if k != "education")
    years = compute_years(exp_text, today)
    if years is not None:
        result.years, result.years_source = years, "ranges"
        result.confidence["years"] = 0.85 if "experience" in result.sections else 0.7
        return
    claims = [int(n) for n in _EXPLICIT_YEARS.findall(norm)]
    if claims:
        result.years, result.years_source = float(max(claims)), "explicit"
        result.confidence["years"] = 0.5
    else:
        result.confidence["years"] = 0.0


def _parse_experiences(result, text, today):
    raw = _split_lines(text)
    if "".join(raw.get("experience", [])).strip():
        lines = raw["experience"]
    else:
        lines = [line for name, group in raw.items() if name != "education" for line in group]
    result.experiences = extract_experiences(lines, today)
    if not result.experiences:
        result.confidence["titles"] = 0.0
    elif any(job["employer"] for job in result.experiences):
        result.confidence["titles"] = 0.65
    else:
        result.confidence["titles"] = 0.5


def _parse_degree(result, sections, norm=""):
    edu = sections.get("education", "")
    result.degree = detect_degree(edu) if edu.strip() else 0
    if result.degree:
        result.confidence["degree"] = 0.85
        return
    # no education section (or nothing in it): only unambiguous wordings are trusted elsewhere, so a job title
    # such as "Ingenieur logiciel" or a "driving licence" is not read as a degree
    result.degree = detect_degree(norm, _STRICT_DEGREE_RULES)
    result.confidence["degree"] = 0.5 if result.degree else 0.0


def _parse_languages(result, sections, norm):
    lang_text = sections.get("languages", "")
    pool = lang_text if lang_text.strip() else norm
    langs = {code for code, pattern in _LANG_RULES.items() if re.search(pattern, pool)}
    confidence_lang = 0.85 if lang_text.strip() else 0.65
    written = text_language(norm)
    if written:
        langs.add(written)
    result.languages = sorted(langs)
    result.confidence["languages"] = confidence_lang if langs else 0.0


def parse_cv(text, skill_finder, today=None, ocr_confidence=None):
    """Return a :class:`ParsedCV`. ``skill_finder(text)`` returns the skill ids found in a text."""
    norm = normalize(text)
    result = ParsedCV()
    if len(norm.strip()) < 30:
        result.warnings.append("empty_text")
        return result
    sections = split_sections(norm)
    result.sections = sorted(k for k, v in sections.items() if k != "header" and v.strip())

    _parse_skills(result, norm, sections, skill_finder)
    _parse_years(result, norm, sections, today)
    _parse_experiences(result, text, today)
    _parse_degree(result, sections, norm)
    _parse_languages(result, sections, norm)

    # reading quality (OCR) lowers every confidence ------------------------
    if ocr_confidence is not None:
        factor = max(0.0, min(1.0, ocr_confidence / 100.0))
        result.confidence = {k: round(v * factor, 2) for k, v in result.confidence.items()}
        if ocr_confidence < 70:
            result.warnings.append("low_ocr_quality")
    return result
