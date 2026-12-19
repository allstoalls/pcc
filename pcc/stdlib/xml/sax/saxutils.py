"""XML text and attribute escaping without parser or network dependencies."""


def _substitute(text, entities):
    for source, target in entities.items():
        text = text.replace(source, target)
    return text


def escape(data, entities={}):
    """Escape markup before applying additional substitutions in order."""
    text = data.replace("&", "&amp;").replace(">", "&gt;").replace("<", "&lt;")
    if entities:
        text = _substitute(text, entities)
    return text


def unescape(data, entities={}):
    """Decode ampersands last so that &amp;lt; stays literal &lt;."""
    text = data.replace("&lt;", "<").replace("&gt;", ">")
    if entities:
        text = _substitute(text, entities)
    return text.replace("&amp;", "&")


def quoteattr(data, entities={}):
    """Quote an attribute without losing whitespace to XML normalization."""
    replacements = {**entities, "\n": "&#10;", "\r": "&#13;", "\t": "&#9;"}
    text = escape(data, replacements)
    if '"' in text and "'" not in text:
        return "'" + text + "'"
    return '"' + text.replace('"', "&quot;") + '"'
