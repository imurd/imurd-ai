import unittest
from shipping import delivery_cost


class Hidden(unittest.TestCase):
    def test_started_kilogram(self):
        self.assertEqual(delivery_cost(1000, 2.3, 'город'), 350)
        self.assertEqual(delivery_cost(1000, 3, 'город'), 350)
        self.assertEqual(delivery_cost(1000, 3.1, 'город'), 400)
        self.assertEqual(delivery_cost(1000, 2, 'город'), 300)

    def test_free_from_5000(self):
        self.assertEqual(delivery_cost(5000, 10, 'страна'), 0)
        self.assertEqual(delivery_cost(4999, 1, 'область'), 600)

    def test_express(self):
        self.assertEqual(delivery_cost(6000, 1, 'город', express=True), 500)
        self.assertEqual(delivery_cost(1000, 1, 'город', express=True), 450)

    def test_unknown_zone(self):
        with self.assertRaises(ValueError):
            delivery_cost(1000, 1, 'луна')


if __name__ == '__main__':
    unittest.main()
