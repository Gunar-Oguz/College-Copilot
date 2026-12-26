"""
Review safety checks, decided in code before a review is saved.

Reviews are public and many writers are teenagers, so a review is refused when it has contact
details (emails, phone numbers, links, @handles) or offensive words, and held for the admin page
(status 'pending') when it names a person with a title ("Mr. Smith", "Coach Lee").
"""

import re

# Kept short on purpose: obvious profanity and slurs. Reports and the admin page catch the rest.
BLOCKED_WORDS = (
    "fuck", "fucking", "fucker", "motherfucker", "shit", "bullshit", "bitch", "asshole", "bastard", "cunt",
    "whore", "slut", "fag", "faggot", "nigger", "nigga", "retard", "retarded", "kike", "spic", "chink",
    "tranny", "dyke", "wetback",
)

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
URL_RE = re.compile(r"(?i:\bhttps?://|\bwww\.)|\b[\w-]+\.(?:com|net|org|edu|gov|io|co|gg|ly|me|app|info|us|tv|link)\b")
HANDLE_RE = re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{2,}")
BLOCKED_RE = re.compile(r"\b(?:" + "|".join(BLOCKED_WORDS) + r")(?:s|es|ed|ing)?\b", re.IGNORECASE)
PERSON_RE = re.compile(r"\b(?i:mr|mrs|ms|miss|dr|coach|professor|prof)\.?\s+[A-Z][a-z'-]+")

CONTACT_MESSAGE = ("Reviews are public, so please remove contact details (emails, phone numbers, links or "
                   "@handles) and try again.")
LANGUAGE_MESSAGE = "Please keep reviews respectful: remove the offensive language and try again."


def check_review(text: str) -> tuple[str | None, str]:
    """(error message or None, status to save: 'published' or 'pending')."""
    if EMAIL_RE.search(text) or PHONE_RE.search(text) or URL_RE.search(text) or HANDLE_RE.search(text):
        return CONTACT_MESSAGE, "pending"
    if BLOCKED_RE.search(text):
        return LANGUAGE_MESSAGE, "pending"
    return None, "pending" if PERSON_RE.search(text) else "published"
