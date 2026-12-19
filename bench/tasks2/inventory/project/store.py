from models import Item


class Store:
    def __init__(self):
        self.items = {}

    def add(self, item: Item):
        if item.sku in self.items:
            self.items[item.sku].qty += item.qty
        else:
            self.items[item.sku] = item

    def remove(self, sku, qty):
        item = self.items.get(sku)
        if item is None or item.qty < qty:
            raise ValueError('not enough ' + sku)
        item.qty -= qty
        if item.qty == 0:
            del self.items[sku]

    def total_value(self):
        return sum(i.qty * i.price for i in self.items.values())
