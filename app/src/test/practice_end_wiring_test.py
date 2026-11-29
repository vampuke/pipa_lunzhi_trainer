from pathlib import Path
import re
import unittest


ACTIVITIES = Path(__file__).resolve().parents[1] / "main/java/com/vampuck/pipa_trainer"
METHOD = r"\bfun\s+(\w+)\s*\([^{}()]*\)(?:\s*:\s*[^=\n{]+)?\s*\{"
CALL = r"(?<![\w.])(\w+)\s*\("
DEFERRED = r"\b(?:setOn\w+Listener|set\w+Button|post(?:Delayed)?)\s*(?:\([^{}]*?\)\s*)?\{"
DIALOG = r"\b(?:MaterialAlertDialogBuilder|AlertDialog\s*\.\s*Builder)\s*\("


def block(code, opening):
    depth = 0
    for brace in re.finditer(r"[{}]", code[opening:]):
        depth += 1 if brace[0] == "{" else -1
        if depth == 0:
            closing = opening + brace.start()
            return code[opening + 1:closing], closing + 1
    raise AssertionError("Unclosed Kotlin block in source check")


class ActivitySource:
    def __init__(self, activity):
        source = (ACTIVITIES / f"{activity}.kt").read_text(encoding="utf-8")
        self.code = re.sub(r'''//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''',
                           " ", source, flags=re.VERBOSE)
        self.methods = {match[1]: block(self.code, match.end() - 1)[0]
                        for match in re.finditer(METHOD, self.code)}

    def body(self, pattern):
        match = re.search(pattern, self.code)
        if not match:
            raise AssertionError(f"Missing activity entry point: {pattern}")
        return block(self.code, match.end() - 1)[0]

    def click(self, view):
        return self.reachable(self.body(rf"\b{view}\s*\.\s*setOnClickListener\s*\(?\s*\{{"))

    def reachable(self, entry):
        pending, visited, bodies = [entry], set(), []
        while pending:
            immediate = pending.pop()
            while callback := re.search(DEFERRED, immediate):
                opening = callback.end() - 1
                immediate = immediate[:opening] + " " + immediate[block(immediate, opening)[1]:]
            bodies.append(immediate)
            for call in re.findall(CALL, immediate):
                if call in self.methods and call not in visited:
                    visited.add(call)
                    pending.append(self.methods[call])
        return "\n".join(bodies)


class PracticeEndWiringTest(unittest.TestCase):
    def assert_immediate_end(self, path):
        if re.search(DIALOG, path):
            self.fail("Ending opens a dialog instead of settling on the tap")
        self.assertNotRegex(path, r"\bfinish\s*\(", "Ending must stay on the page")
        for operation in ("elapsedRealtime", "stop", "removeCallbacks", "requestSync"):
            self.assertRegex(path, rf"\b{operation}\s*\(", f"Call {operation} synchronously")

    def assert_summary(self, path):
        self.assert_immediate_end(path)
        for detail in ("head", "early", "partial", "round", "short"):
            self.assertIn(f"R.string.strength_summary_{detail}", path)
        self.assertNotRegex(path, r"\btoast\s*\(", "Keep the summary on the page, not in a toast")
        for view in ("setupGroup", "btnStartTraining"):
            self.assertRegex(path, rf"\b{view}\s*\.\s*visibility\s*=\s*View\s*\.\s*VISIBLE\b")

    def test_free_end_settles_without_confirmation(self):
        path = ActivitySource("FreePracticeActivity").click("btnReset")
        self.assert_immediate_end(path)
        self.assertIn("R.string.free_finished_saved", path)

    def test_basics_end_settles_and_shows_summary(self):
        self.assert_summary(ActivitySource("StrengthTrainingActivity").click("btnEndTraining"))

    def test_basics_natural_completion_shows_summary(self):
        activity = ActivitySource("StrengthTrainingActivity")
        tick = activity.reachable(activity.body(r"\bfun\s+run\s*\(\s*\)\s*\{"))
        done = re.search(r"\bPhase\s*\.\s*DONE\s*->\s*(?:\{\s*)?(\w+\s*\()", tick)
        self.assertIsNotNone(done, "The ticker must reach a DONE handler")
        self.assert_summary(activity.reachable(done[1]))

    def test_system_back_keeps_the_separate_confirmation(self):
        for name in ("FreePracticeActivity", "StrengthTrainingActivity"):
            with self.subTest(activity=name):
                activity = ActivitySource(name)
                path = activity.reachable(activity.body(r"\bfun\s+handleOnBackPressed\s*\(\s*\)\s*\{"))
                self.assertRegex(path, DIALOG)
                self.assertRegex(path, r"\bfinish\s*\(", "Back must still leave the idle screen")


if __name__ == "__main__":
    unittest.main()
