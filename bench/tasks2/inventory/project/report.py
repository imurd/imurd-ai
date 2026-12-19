def report(store):
    lines = []
    for sku in sorted(store.items):
        item = store.items[sku]
        lines.append(f'{item.sku} {item.name} {item.qty} {item.price:.2f}')
    lines.append(f'Итого: {store.total_value():.2f}')
    return '\n'.join(lines)
