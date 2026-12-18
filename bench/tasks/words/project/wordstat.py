"""Statistics of a text."""
import re


def words(text):
    """Lower-case words without punctuation."""
    return re.findall(r'\w+', text.lower())


def count_words(text):
    return len(words(text))
