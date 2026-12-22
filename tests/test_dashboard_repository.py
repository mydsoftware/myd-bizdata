import unittest

from myd_bizdata.api.repository import PostgresBusinessRepository


class SearchQueryTests(unittest.TestCase):
    def test_persian_digits_and_phone_are_normalized(self):
        where, params = PostgresBusinessRepository._where(q="۰۹۱۲-۱۲۳")
        self.assertIn("COALESCE(phone,'') LIKE %s", where)
        self.assertEqual(params, ["%0912-123%"] * 4 + ["%0912123%"])

    def test_filters_are_parameterized(self):
        where, params = PostgresBusinessRepository._where(
            category="shop", city="دزفول", active=True
        )
        self.assertIn("lower(category) = lower(%s)", where)
        self.assertIn("lower(city) = lower(%s)", where)
        self.assertEqual(params, ["shop", "دزفول", True])

    def test_partial_bbox_is_rejected(self):
        with self.assertRaises(ValueError):
            PostgresBusinessRepository._where(south=32.0, west=48.0)


if __name__ == "__main__":
    unittest.main()
