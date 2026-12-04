import re

# Format: "<prefix> Art. <number>" with zero or more parenthesised suffixes,
# e.g. "GDPR Art. 17", "GDPR Art. 17(1)", "GDPR Art. 5(1)(e)".
VALID_CITATION_RE = re.compile(
    r"^(GDPR|MiFID II|\d?AMLD) Art\. \d+(\([0-9a-z]+\))*$"
)
