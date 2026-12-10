import csv

def summarize(csv_path):
    out = {}
    with open(csv_path, newline='') as f:
        for row in csv.DictReader(f):
            for k, v in row.items():
                out[k] = out.get(k, 0) + int(v)
    return out
