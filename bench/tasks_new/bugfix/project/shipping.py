"""Delivery cost for an online shop."""

ZONES = {'город': 300, 'область': 600, 'страна': 1200}
FREE_FROM = 5000


def weight_fee(kg):
    # 50 рублей за каждый начатый килограмм сверх первых двух
    if kg <= 2:
        return 0
    return int(kg - 2) * 50


def delivery_cost(order_sum, kg, zone, express=False):
    if zone not in ZONES:
        return 0
    cost = ZONES[zone] + weight_fee(kg)
    if order_sum > FREE_FROM:
        cost = 0
    if express:
        cost = cost * 1.5
    return round(cost)
