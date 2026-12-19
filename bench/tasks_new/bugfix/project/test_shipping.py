import unittest
from shipping import delivery_cost


class Shipping(unittest.TestCase):
    def test_city(self):
        self.assertEqual(delivery_cost(1000, 1, 'город'), 300)


if __name__ == '__main__':
    unittest.main()
