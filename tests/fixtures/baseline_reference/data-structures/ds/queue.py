class Queue:
    def __init__(self):
        self._d = []
    def enqueue(self, x):
        self._d.append(x)
    def dequeue(self):
        return self._d.pop(0)
    def __len__(self):
        return len(self._d)
