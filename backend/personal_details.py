"""
Personal details typed into the chat, especially by teenagers: never stored, never sent to the AI, and answered
kindly instead of with a flat refusal.

Two cases, both handled in code before any AI call (so they cost nothing and use no question):
1. Identifiers (an email, phone number, street address, Social Security number, birth date, or "my name is ...")
   are cut from the question. If what remains is a normal college question, it is answered as usual with a note
   that the details were removed and not saved; if it was about a personal list, case 2 applies.
2. "What are my chances" / "can I get into" / "which schools should I apply to" style questions about one
   student point to the list builder (/lists), which places schools as reach, match or safety from scores and
   budget without keeping what is typed, plus factual questions about any school named.

The query log already scrubs identifiers (app_logs.scrub_personal); this module makes sure the AI never sees them.
"""

import re

from app_logs import scrub_personal

_BIRTH_DATE = re.compile(
    r"\b(?:born|birthday|birth date|date of birth|dob)\b[^.?!]{0,20}?"
    r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2}"
    r"(?:,? \d{4})?|\d{4})", re.IGNORECASE)
_NAME = re.compile(r"\b(?:my name is|my (?:son|daughter|child|kid|student)'?s? name is|i am called)\s+"
                   r"[A-Z][a-z'-]+(?:\s+[A-Z][a-z'-]+)?", re.IGNORECASE)
# Introductions without "my name is": "Hi, I'm Emma Johnson", "my daughter Maya wants...". Case-sensitive (names are
# capitalized), two capitalized words after "I'm"/"I am" so "I'm Hispanic" or "I'm Looking for..." are left alone.
_NOT_NAMES = (r"(?!(?:Interested|Looking|Applying|Planning|Thinking|Trying|Wondering|Curious|Going|Not|Also|Just|"
              r"Currently|Really|Very|From|In|At|An|The|Pre|Hispanic|Latino|Latina|Black|Asian|White|Native|"
              r"International|Undecided|Jewish|Catholic|Christian|Muslim|First|Junior|Senior|Sophomore|Freshman|"
              r"Is|Was|Has|Had|Wants|Will|Would|Can|Could|And|Who|Got|Gets|Needs|Plans|Likes|Loves)\b)")
_NAME_WORD = r"[A-Z][a-z'-]+"
_PLACE_WORDS = r"(?!(?:State|University|College|Tech|Institute|Community)\b)"
_INTRO_NAME = re.compile(
    rf"(\b(?:[Ii]'?m|I am)\s+){_NOT_NAMES}{_NAME_WORD}\s+{_PLACE_WORDS}{_NAME_WORD}"
    rf"|(\b[Mm]y (?:son|daughter|child|kid)\s+){_NOT_NAMES}{_NAME_WORD}(?:\s+{_PLACE_WORDS}{_NAME_WORD})?")
# Words left over once identifiers are cut that ask nothing ("... and I was"): such a message gets the kind
# "we removed your details" reply instead of going to the AI.
_FILLER = {"a", "and", "am", "an", "at", "born", "but", "call", "contact", "dob", "email", "hello", "hey", "hi",
           "i", "im", "is", "it", "its", "me", "my", "name", "number", "of", "on", "or", "phone", "so", "text",
           "the", "this", "was", "address", "birthday", "birth", "date", "live", "here", "there", "thanks"}

_PERSONAL_LIST = re.compile(
    r"\b(?:(?:what|whats|what's)\s+(?:are|is)\s+(?:my|our|his|her|their)\s+chances?"
    r"|my chances|chances? of (?:me|my|him|her|getting in)"
    r"|(?:can|could|will|would)\s+(?:i|he|she|they|my \w+)\s+(?:get|be)\s+(?:in|into|accepted|admitted)"
    r"|(?:should|can)\s+(?:i|we)\s+apply"
    r"|(?:where|which (?:colleges|schools|universities))\s+(?:should|can|could|would)\s+(?:i|we|he|she|my \w+)\s+"
    r"(?:apply|go|get in|get into|be accepted)"
    r"|(?:reach|match|safety)\s+schools?\s+for\s+(?:me|us|him|her|my)"
    r"|(?:colleges|schools)\s+(?:that\s+)?(?:fit|match)\s+(?:me|us|my))\b", re.IGNORECASE)

REMOVED_NOTE = ("We removed the personal details you typed (like a name, phone number, email, address or birth date) "
                "and didn't save them. You never need them to ask about colleges.")
LIST_BUILDER_MESSAGE = (
    "That's a question about one student, and the best tool for it is the list builder: enter scores, budget and "
    "home state, and it sorts schools into reach, match and safety with the reason for each. It doesn't keep what "
    "you type. Here, I can answer factual questions about any college.")
LIST_BUILDER_LINK = {"label": "Open the list builder", "url": "/lists"}


def remove_identifiers(question: str) -> tuple[str, bool]:
    """The question without identifiers, and whether anything was removed."""
    cleaned = scrub_personal(question) or ""
    cleaned = _BIRTH_DATE.sub("[birth date removed]", cleaned)
    cleaned = _NAME.sub("[name removed]", cleaned)
    cleaned = _INTRO_NAME.sub(lambda m: (m.group(1) or m.group(2)) + "[name removed]", cleaned)
    return cleaned, cleaned != question


def asks_for_personal_list(question: str) -> bool:
    return bool(_PERSONAL_LIST.search(question))


def without_placeholders(question: str) -> str:
    """The cleaned question with the [... removed] markers taken out, for the AI."""
    text = re.sub(r"\[(?:number|email|phone|address|birth date|name) removed\]", " ", question)
    return re.sub(r"\s+([,.?!])", r"\1", re.sub(r"\s{2,}", " ", text)).strip(" ,;")


def asks_nothing(text: str) -> bool:
    """True when only filler words remain (e.g. "and I was" after a name and birth date were cut)."""
    words = [w.replace("'", "") for w in re.findall(r"[a-z']+", text.lower())]
    return not [w for w in words if w not in _FILLER]
