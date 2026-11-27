"""0.69.4.1: a mixin method with the same name as one of DesktopApp's own was silently replaced by it
(_credit_tick: the bank's trust vs the receiver's bonus) and crashed 20 s after the start. Never again."""
import inspect
import unittest

from companion.desktop_ui import DesktopApp


class MixinNameTests(unittest.TestCase):
    def test_no_method_is_defined_twice_along_the_app(self):
        seen, clashes = {}, []
        for cls in DesktopApp.__mro__:
            if cls is object:
                continue
            for name, obj in vars(cls).items():
                if not inspect.isfunction(obj) or name.startswith("__"):
                    continue
                if name in seen and seen[name] is not cls:
                    clashes.append(f"{name}: {seen[name].__name__} hides {cls.__name__}")
                else:
                    seen.setdefault(name, cls)
        self.assertEqual(clashes, [])


if __name__ == "__main__":
    unittest.main()
