"""Pin the Stage 6C arm to the Stage 6B arm.

`stage6c_arm.py` is a deliberate copy, made because the prefix check lives
inside the Stage 6B entry point and editing that module would invalidate
`protocol_stage6b.json` and leave the executed Stage 6B study unverifiable.
A copy can drift, so this test asserts the two files differ only in the ways
the Stage 6C docstring declares. Any other difference is a failure, which is
what makes the duplication safe rather than merely convenient.
"""
import difflib
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def normalise(text: str) -> list[str]:
    """Strip each file's module docstring, then apply the declared renames."""
    first = text.index('"""')
    second = text.index('"""', first + 3) + 3
    body = text[second:]
    body = (body.replace("TS6C-", "<PREFIX>").replace("TS6B-", "<PREFIX>")
                .replace("Stage 6C", "<STAGE>").replace("Stage 6B", "<STAGE>")
                .replace("stage6c/", "<SCHEMA>/").replace("stage6b/", "<SCHEMA>/")
                .replace("run_arm_6c", "<ENTRY>").replace("run_arm_6b", "<ENTRY>"))
    return body.splitlines(keepends=True)


class TestStage6cArmIsAPinnedCopy(unittest.TestCase):
    def test_bodies_identical_after_declared_renames(self):
        b = normalise((HERE / "stage6b_arm.py").read_text())
        c = normalise((HERE / "stage6c_arm.py").read_text())
        if b != c:
            diff = "".join(difflib.unified_diff(b, c, "stage6b_arm.py", "stage6c_arm.py"))
            self.fail("stage6c_arm.py has drifted from stage6b_arm.py beyond the "
                      f"declared divergence:\n{diff}")

    def test_prefixes_are_what_each_study_registers(self):
        import stage6b_arm
        import stage6c_arm
        self.assertEqual(stage6b_arm.PREFIX, "TS6B-")
        self.assertEqual(stage6c_arm.PREFIX, "TS6C-")

    def test_entry_points_exist_and_are_distinct(self):
        import stage6b_arm
        import stage6c_arm
        self.assertTrue(callable(stage6c_arm.run_arm_6c))
        self.assertFalse(hasattr(stage6c_arm, "run_arm_6b"))
        self.assertFalse(hasattr(stage6b_arm, "run_arm_6c"))

    def test_stage6c_arm_refuses_a_stage6b_configuration(self):
        import stage6c_arm
        with self.assertRaises(ValueError):
            stage6c_arm.run_arm_6c({"configuration_id": "TS6B-001", "incident_class": "logic"},
                                   "monitor_only", "as_configured", 0, base_port=39000)

    def test_stage6b_arm_refuses_a_stage6c_configuration(self):
        import stage6b_arm
        with self.assertRaises(ValueError):
            stage6b_arm.run_arm_6b({"configuration_id": "TS6C-001", "incident_class": "logic"},
                                   "monitor_only", "as_configured", 0, base_port=39100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
