# -*- coding: utf-8 -*-
"""Name, e-mail and phone number written in a CV, to show who the candidate is.

These facts are only displayed: they are never given to the scorer, so the ranking stays blind to them."""
import re

from .cvparse import _heading_of, normalize

LOCAL_PART = re.compile(r"[\w.%+\-]+")
DNS_LABEL = re.compile(r"[\w\-]+")
PHONE = re.compile(r"(?<![\w/@.])(\+|00)?\(?\d{1,4}\)?(?:[ .\-]?\(?\d{1,4}\)?){2,6}(?![\w/@])")
PHONE_LABEL = re.compile(r"(?:t[eé]l|phone|mobile|portable|cell|gsm|whatsapp|contact)", re.I)
# unseparated digits that look like a Cameroonian (237) or French (0X) number
PLAIN_NUMBER = re.compile(r"(?:\+?237)?[26]\d{8}|0\d{9}")
YEAR_LIKE = re.compile(r"(?:19|20)\d{2}")
YEAR_RANGE = re.compile(r"(?:19|20)\d{2}[ .\-]*(?:19|20)\d{2}")
HEADER_LINES = 25
MAX_NAME_WORDS = 6
NAME_WORD = re.compile(r"[^\W\d_]+(?:['’.\-][^\W\d_]+)*\.?")
SEPARATORS = {"-", "–", "—", "|", ":", "·", "•"}
CV_WORDS = {"cv", "curriculum", "resume", "résumé"}
NOT_A_NAME = {normalize(w) for w in """
cv curriculum vitae resume profile profil summary about contact contacts experience experiences education formation
skills competences langues languages objectif objective interests hobbies references certifications projects projets
download print pdf intern internship stage stagiaire ready boarding pass engineering
developpeur developer engineer ingenieur manager responsable comptable analyste analyst consultant technicien
technician designer architecte architect administrateur administrator directeur director chef assistant assistante
secretaire commercial infirmier enseignant teacher professeur specialiste specialist formateur coordinateur
coordinator superviseur supervisor agent juriste avocat medecin pharmacien student etudiant software full stack
web mobile data science computer informatique reseau systemes security cybersecurite junior senior lead
page of the and et de du des la le les for with candidate candidat poste emploi job
cameroon cameroun douala yaounde bafoussam garoua bamenda limbe kribi paris france lyon marseille canada
montreal senegal dakar gabon libreville nigeria lagos ghana accra benin cotonou togo lome ivoire abidjan
congo kinshasa brazzaville tchad chad niger mali burkina maroc morocco tunisie algerie usa london
""".split()}


def _trim(token):
    """The token without the symbols (icons, brackets, punctuation) around it."""
    start, end = 0, len(token)
    while start < end and not token[start].isalnum():
        start += 1
    while end > start and not token[end - 1].isalnum():
        end -= 1
    return token[start:end]


def _is_email(token):
    local, _, domain = token.partition("@")
    labels = domain.split(".")
    return (LOCAL_PART.fullmatch(local) is not None and len(labels) >= 2
            and all(DNS_LABEL.fullmatch(label) for label in labels))


def find_email(text):
    for word in (text or "").split():
        token = _trim(word.rsplit(":", 1)[-1])
        if token.count("@") == 1 and _is_email(token):
            return token.lower()
    return ""


def _phone_ok(raw, labelled):
    digits = re.sub(r"\D", "", raw)
    if not 8 <= len(digits) <= 15 or (len(digits) < 9 and not labelled):
        return False
    if YEAR_RANGE.fullmatch(raw.strip()):
        return False   # « 2019-2023 »
    international = raw.startswith(("+", "00"))
    if raw.strip().isdigit() and not international:
        return PLAIN_NUMBER.fullmatch(digits) is not None
    if not labelled and not international and YEAR_LIKE.match(raw) and not raw[4:5].isdigit():
        return False   # « 2026 1801259 » (a year followed by a reference)
    return True


def _phone_candidates(lines):
    """(labelled, number) of every phone-like text of the lines, in reading order."""
    for line in lines:
        labelled = bool(PHONE_LABEL.search(line))
        for match in PHONE.finditer(line):
            yield labelled, " ".join(match.group(0).strip(" .-").split())


def find_phone(text):
    """First phone number of the header (or of the whole text), a labelled one first."""
    lines = (text or "").split("\n")
    for scope in (lines[:HEADER_LINES], lines):
        found = [(labelled, raw) for labelled, raw in _phone_candidates(scope) if _phone_ok(raw, labelled)]
        labelled_numbers = [raw for labelled, raw in found if labelled]
        if labelled_numbers or found:
            return labelled_numbers[0] if labelled_numbers else found[0][1]
    return ""


def _without_cv_word(line):
    """« Awa Diallo – CV » -> « Awa Diallo »."""
    words = line.split()
    for index, word in enumerate(words):
        if index and words[index - 1] in SEPARATORS and word.lower().strip(".:") in CV_WORDS:
            return " ".join(words[:index - 1])
    return line


def _name_line(line):
    """Words of a line that is only a person's name, or None."""
    line = _without_cv_word(line).strip(" \t-–—|:·•*")
    words = line.split()
    if not 2 <= len(words) <= MAX_NAME_WORDS or _heading_of(normalize(line)):
        return None
    if not all(NAME_WORD.fullmatch(word) for word in words):
        return None
    if any(normalize(word).strip(".") in NOT_A_NAME for word in words):
        return None
    if sum(1 for word in words if len(word.strip(".")) >= 2) < 2:
        return None
    return words


def _second_part(lines, index):
    """Name words of the line after the name (a single word, such as a label, may sit between the two)."""
    for step in (1, 2):
        if index + step >= len(lines):
            return None
        words = _name_line(lines[index + step])
        if words:
            return words
        if len(lines[index + step].split()) != 1:
            return None
    return None


def find_name(text):
    """The name at the top of the CV (two name lines, « Surname » then « First name », are joined)."""
    lines = [line.strip() for line in (text or "").split("\n") if re.search(r"\w", line)][:HEADER_LINES]
    for index, line in enumerate(lines):
        words = _name_line(line)
        if not words:
            continue
        nxt = _second_part(lines, index)
        if nxt and len(words) + len(nxt) <= MAX_NAME_WORDS and len(words) <= 3 and len(nxt) <= 3:
            words = words + nxt
        name = " ".join(words)
        return name.title() if name.isupper() else name
    return ""


def extract_contact(text):
    """{'name', 'email', 'phone'} read in the CV text ('' when not found)."""
    return {"name": find_name(text), "email": find_email(text), "phone": find_phone(text)}
