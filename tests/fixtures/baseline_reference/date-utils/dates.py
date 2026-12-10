from datetime import date

def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days

def is_weekend(d):
    return date.fromisoformat(d).weekday() >= 5
