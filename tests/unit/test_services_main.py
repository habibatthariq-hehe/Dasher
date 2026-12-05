import unittest


class ServicesMainTest(unittest.TestCase):
    def test_module_imports(self):
        import backend.app.services.main  # noqa
        # `bearer` must exist for Depends(bearer)
        from backend.app.services.main import bearer, router  # noqa
        self.assertTrue(bearer is not None)
        self.assertEqual(router.prefix, "/services")
