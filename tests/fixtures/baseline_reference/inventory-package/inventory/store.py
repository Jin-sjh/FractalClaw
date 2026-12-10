class Inventory:
    def __init__(self):
        self.items = {}
    def add(self, item):
        self.items[item.name] = item
    def remove(self, name):
        del self.items[name]
    def total_value(self):
        return sum(i.price * i.quantity for i in self.items.values())
