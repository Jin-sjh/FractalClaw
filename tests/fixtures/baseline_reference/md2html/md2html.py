def convert(text):
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith('## '):
            out.append(f'<h2>{line[3:]}</h2>')
        elif line.startswith('# '):
            out.append(f'<h1>{line[2:]}</h1>')
        else:
            out.append(f'<p>{line}</p>')
    return chr(10).join(out)
