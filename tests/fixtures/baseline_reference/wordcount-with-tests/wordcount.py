def count_words(text):
    out = {}
    for ch in '.,!?':
        text = text.replace(ch, ' ')
    for w in text.lower().split():
        out[w] = out.get(w, 0) + 1
    return out
