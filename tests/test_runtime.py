"""Device selection and the fallback policy; no runtime import is needed."""
import unittest

from vanta.core.runtime import (
    CPU,
    available_devices,
    choose_device,
    device_for_provider,
    normalize_device,
)


class NormalizeTest(unittest.TestCase):
    def test_the_public_names_are_kept(self):
        for value in ("auto", "cpu", "dml", "cuda"):
            self.assertEqual(normalize_device(value), value)

    def test_directml_and_the_empty_value_are_useful_aliases(self):
        self.assertEqual(normalize_device("DirectML"), "dml")
        self.assertEqual(normalize_device(None), "auto")
        self.assertEqual(normalize_device("gpu"), "auto")

    def test_an_unknown_name_is_refused(self):
        with self.assertRaisesRegex(ValueError, "device must be"):
            normalize_device("metal")


class ChoiceTest(unittest.TestCase):
    def test_auto_prefers_cuda_then_directml(self):
        both = choose_device("auto", available=[
            CPU, "DmlExecutionProvider", "CUDAExecutionProvider"])
        self.assertEqual(both.device, "cuda")
        self.assertFalse(both.fallback)
        self.assertEqual(both.providers[0], "CUDAExecutionProvider")
        dml = choose_device("auto", available=[CPU, "DmlExecutionProvider"])
        self.assertEqual(dml.device, "dml")
        self.assertFalse(dml.fallback)

    def test_auto_falls_back_to_cpu_with_a_reason(self):
        choice = choose_device("auto", available=[CPU])
        self.assertEqual(choice.device, "cpu")
        self.assertTrue(choice.fallback)
        self.assertIn("CUDA", choice.reason)

    def test_an_explicit_provider_is_used_when_it_exists(self):
        choice = choose_device("dml", available=[CPU, "DmlExecutionProvider"])
        self.assertEqual(choice.device, "dml")
        self.assertEqual(choice.providers,
                         ("DmlExecutionProvider", CPU))

    def test_a_missing_provider_becomes_a_reported_cpu_fallback(self):
        choice = choose_device("cuda", available=[CPU])
        self.assertEqual(choice.device, "cpu")
        self.assertTrue(choice.fallback)
        self.assertIn("CUDAExecutionProvider", choice.reason)
        self.assertEqual(choice.providers, (CPU,))

    def test_cpu_is_always_available(self):
        choice = choose_device("cpu", available=[])
        self.assertEqual(choice.device, "cpu")
        self.assertEqual(choice.providers, (CPU,))
        self.assertFalse(choice.fallback)

    def test_a_missing_runtime_still_answers_cpu(self):
        choice = choose_device("auto", available=[])
        self.assertEqual(choice.device, "cpu")
        self.assertIn("not importable", choice.reason)

    def test_available_devices_are_reported_in_preference_order(self):
        self.assertEqual(
            available_devices([CPU, "DmlExecutionProvider",
                               "CUDAExecutionProvider"]),
            ("cuda", "dml", "cpu"))
        self.assertEqual(available_devices([CPU]), ("cpu",))
        self.assertEqual(available_devices([]), ("cpu",))

    def test_the_short_name_of_a_custom_provider_is_custom(self):
        self.assertEqual(device_for_provider("CPUExecutionProvider"), "cpu")
        self.assertEqual(device_for_provider("DmlExecutionProvider"), "dml")
        self.assertEqual(device_for_provider("SomethingElse"), "custom")


if __name__ == "__main__":
    unittest.main()
