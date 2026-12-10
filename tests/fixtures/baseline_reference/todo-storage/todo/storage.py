import json, os

def list_items(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return json.load(f)

def add_item(path, text):
    items = list_items(path) + [text]
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(items, f)
