"""The language model's prompt holds the description and lyrics; values the request gives
(duration, tempo, key, metre) are written into the plan as the model writes it, and the model
writes the fields after each from there."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from acemusic.lm import contract
from acemusic.lm.stages import LMStages
from acemusic.options import validate_options


class Characters:
    """A tokenizer with one id per character, enough to drive the stage protocol."""

    def encode(self, text, add_special_tokens=False):
        return [ord(c) for c in text]

    def decode(self, ids, skip_special_tokens=False):
        return "".join(chr(i) for i in ids)


class ScriptedLM(LMStages):
    """Writes a fixed plan (going on after the fields already written) and three music
    tokens; records the prompt of each stage and the plan text each plan pass starts from."""

    PLAN = ["bpm: 176", "caption: A song", "duration: 55", "keyscale: E major", "language: en", "timesignature: 4"]

    def __init__(self):
        self.tokenizer = Characters()
        self.first, self.last = 100_000, 100_010
        self.think_id = ord(">")
        self.prompts = []
        self.starts = []

    def sample(self, state, *, seed, limit, cancel, emit):
        self.prompts.append(self.decode(state["prefix"]))
        if state["stage"] == "plan":
            written = self.decode(state["ids"]) or "<think>\n"
            self.starts.append(written)
            keys = [line.split(":")[0] for line in written.splitlines()[1:]]
            rest = self.PLAN[[line.split(":")[0] for line in self.PLAN].index(keys[-1]) + 1 :] if keys else self.PLAN
            state["ids"] = self.encode(written + "".join(line + "\n" for line in rest) + "</think>")
            return "stop", self.think_id
        state["music_tokens"].extend([1, 2, 3])
        state["ids"].extend([self.first + 1, self.first + 2, self.first + 3])
        return "stop", None


class PromptTest(unittest.TestCase):
    def test_requested_values_set_the_plan(self):
        lm, events = ScriptedLM(), []
        options = validate_options(
            {
                "caption": "A song",
                "lyrics": "[Verse]\nla la",
                "duration": 30,
                "bpm": 120,
                "keyscale": "C major",
                "timesignature": 3,
                "abc": False,
            }
        )
        with TemporaryDirectory() as path:
            lm.run(
                {"options": options, "cancel": str(Path(path) / "cancel")}, lambda event, **v: events.append((event, v))
            )
        user = contract.prepare_user_prompt("A song", "[Verse]\nla la") + "\n\n# Reference\nnone\nuse_abc: false"
        self.assertEqual(lm.prompts[0], contract.build_chat_prompt(user))
        plan = next(v["metadata"] for e, v in events if e == "metadata")
        self.assertEqual(
            (plan["duration"], plan["bpm"], plan["keyscale"], str(plan["timesignature"])), (30, 120, "C major", "3")
        )
        # Each given value is in the plan before the model writes the fields after it.
        self.assertEqual(
            lm.starts,
            [
                "<think>\nbpm: 120\n",
                "<think>\nbpm: 120\ncaption: A song\nduration: 30\n",
                "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major\n",
                "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major\nlanguage: en\ntimesignature: 3\n",
            ],
        )
        # The music stage reads the plan with those values.
        self.assertIn("bpm: 120", lm.prompts[-1])

    def test_a_requested_length_under_30_seconds_stays_in_the_plan(self):
        """The DiT is told the length it renders: 20 s requested is 20 s in the plan and the condition."""
        lm, events = ScriptedLM(), []
        options = validate_options({"caption": "A song", "lyrics": "[Verse]\nla la", "duration": 20, "abc": False})
        with TemporaryDirectory() as path:
            lm.run(
                {"options": options, "cancel": str(Path(path) / "cancel")}, lambda event, **v: events.append((event, v))
            )
        metadata = next(v for e, v in events if e == "metadata")
        self.assertEqual(metadata["metadata"]["duration"], 20)
        self.assertEqual(metadata["condition"]["duration_seconds"], 20)

    def test_a_chosen_length_keeps_the_automatic_floor(self):
        """Without a requested length, a plan under 30 s is still raised to 30 s, as before."""
        lm, events = ScriptedLM(), []
        lm.PLAN = [line if not line.startswith("duration") else "duration: 12" for line in ScriptedLM.PLAN]
        options = validate_options({"caption": "A song", "lyrics": "[Verse]\nla la", "abc": False})
        with TemporaryDirectory() as path:
            lm.run(
                {"options": options, "cancel": str(Path(path) / "cancel")}, lambda event, **v: events.append((event, v))
            )
        metadata = next(v for e, v in events if e == "metadata")
        self.assertEqual(metadata["condition"]["duration_seconds"], 30)

    def test_system_message_as_trained(self):
        # Training strips trailing whitespace from the system message (Swift qwen3_5 template).
        self.assertTrue(
            contract.build_chat_prompt("u").startswith(
                "<|im_start|>system\n# Instruction\nGenerate audio semantic tokens based on the given conditions:"
                "<|im_end|>\n<|im_start|>user\nu<|im_end|>\n"
            )
        )

    def test_validate_options_vocal_language(self):
        import json
        import re
        from acemusic.options import LANGUAGE_NAMES, OFFICIAL_LANGUAGES, supported_languages

        for value in (None, "", "   ", "auto", " Auto "):
            opts = validate_options({"caption": "A song", "language": value})
            self.assertIsNone(opts.get("language"))

        self.assertEqual(len(OFFICIAL_LANGUAGES), 30)
        for code in OFFICIAL_LANGUAGES:
            self.assertIn(code, LANGUAGE_NAMES)
            opts = validate_options({"caption": "A song", "language": f" {code.upper()} "})
            self.assertEqual(opts["language"], code)

        # Hugging Face metadata / examples.json tag Norwegian as "no"; model uses "nb".
        self.assertEqual(validate_options({"caption": "A song", "language": "no"})["language"], "nb")

        supported = supported_languages()
        self.assertEqual(len(supported), 30)
        self.assertEqual([item["name"] for item in supported], sorted(item["name"] for item in supported))

        # Keep Web UI VOCAL_LANGUAGES synced with Python OFFICIAL_LANGUAGES and LANGUAGE_NAMES.
        app_js = (Path(__file__).resolve().parents[2] / "src/web/app.js").read_text(encoding="utf-8")
        match = re.search(r"const VOCAL_LANGUAGES = (\[[\s\S]*?\n\]);", app_js)
        self.assertIsNotNone(match)
        pairs = json.loads(re.sub(r",(\s*\])", r"\1", match.group(1)))
        self.assertEqual(dict(pairs), LANGUAGE_NAMES)

        with self.assertRaisesRegex(ValueError, "language must be a string"):
            validate_options({"caption": "A song", "language": 123})
        for unsupported in ("te", "xx"):
            with self.assertRaisesRegex(ValueError, f"Unsupported language '{unsupported}'"):
                validate_options({"caption": "A song", "language": unsupported})

    def test_given_plan_prefix_language_cases(self):
        from acemusic.lm.stages import given_plan_prefix

        # Missing language with no trailing newline before </think>
        omitted = "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major</think>"
        self.assertEqual(
            given_plan_prefix(omitted, {"language": "hi"}),
            "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major\nlanguage: hi\n",
        )
        # Wrong language emitted
        wrong = "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major\nlanguage: en\ntimesignature: 4\n</think>"
        self.assertEqual(
            given_plan_prefix(wrong, {"language": "hi"}),
            "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major\nlanguage: hi\n",
        )
        # Matching language returns None
        matching = "<think>\nbpm: 120\ncaption: A song\nduration: 30\nkeyscale: C major\nlanguage: hi\ntimesignature: 4\n</think>"
        self.assertIsNone(given_plan_prefix(matching, {"language": "hi"}))

    def test_vocal_language_forced_on_omitted_and_wrong_plan_but_not_instrumental(self):
        from acemusic.lm.conditions import dit_language
        from acemusic.lm.stages import PLAN_FIELDS

        class OmittingLanguageLM(ScriptedLM):
            PLAN = ["bpm: 120", "caption: Hindi pop", "duration: 30", "keyscale: C major", "timesignature: 4"]

            def sample(self, state, *, seed, limit, cancel, emit):
                self.prompts.append(self.decode(state["prefix"]))
                if state["stage"] == "plan":
                    written = self.decode(state["ids"]) or "<think>\n"
                    self.starts.append(written)
                    keys = [line.split(":")[0] for line in written.splitlines()[1:]]
                    if not keys:
                        # Simulate Plan LM omitting language and closing right after keyscale
                        rest = [line for line in self.PLAN if not line.startswith("timesignature:")]
                    else:
                        last_idx = PLAN_FIELDS.index(keys[-1])
                        rest = [line for line in self.PLAN if PLAN_FIELDS.index(line.split(":")[0]) > last_idx]
                    state["ids"] = self.encode(written + "".join(line + "\n" for line in rest) + "</think>")
                    return "stop", self.think_id
                return super().sample(state, seed=seed, limit=limit, cancel=cancel, emit=emit)

        # 1. Plan LM omits language completely (closes right after keyscale) -> forced to hi
        lm, events = OmittingLanguageLM(), []
        options = validate_options(
            {
                "caption": "Hindi pop",
                "lyrics": "[Verse]\nTere bina jeena nahi\nDil yeh mera maane nahi",
                "language": "hi",
                "abc": False,
            }
        )
        with TemporaryDirectory() as path:
            lm.run(
                {"options": options, "cancel": str(Path(path) / "cancel")}, lambda event, **v: events.append((event, v))
            )
        meta_event = next(v for e, v in events if e == "metadata")
        self.assertEqual(meta_event["metadata"]["language"], "hi")
        self.assertEqual(meta_event["condition"]["vocal_language"], "hi")
        self.assertEqual(dit_language(meta_event["condition"]["vocal_language"], options["lyrics"]), "hi")
        self.assertIn("language: hi", lm.prompts[-1])

        # 2. Plan LM emits wrong language (en) alongside bpm/keyscale overrides -> converges to hi
        lm2, events2 = ScriptedLM(), []
        options2 = validate_options(
            {
                "caption": "Hindi pop",
                "lyrics": "[Verse]\nTere bina jeena nahi",
                "bpm": 120,
                "keyscale": "C major",
                "duration": 30,
                "language": "hi",
                "abc": False,
            }
        )
        with TemporaryDirectory() as path:
            lm2.run(
                {"options": options2, "cancel": str(Path(path) / "cancel")}, lambda event, **v: events2.append((event, v))
            )
        meta_event2 = next(v for e, v in events2 if e == "metadata")
        self.assertEqual(meta_event2["metadata"]["language"], "hi")
        self.assertEqual(meta_event2["condition"]["vocal_language"], "hi")
        self.assertEqual(dit_language(meta_event2["condition"]["vocal_language"], options2["lyrics"]), "hi")
        self.assertIn("language: hi", lm2.prompts[-1])

        # 3. Instrumental lyrics -> language is NOT forced, dit_language returns zxx
        lm3, events3 = OmittingLanguageLM(), []
        options3 = validate_options(
            {
                "caption": "Instrumental",
                "lyrics": "[Intro]\n[Outro]",
                "language": "hi",
                "abc": False,
            }
        )
        with TemporaryDirectory() as path:
            lm3.run(
                {"options": options3, "cancel": str(Path(path) / "cancel")}, lambda event, **v: events3.append((event, v))
            )
        meta_event3 = next(v for e, v in events3 if e == "metadata")
        self.assertNotIn("language", meta_event3["metadata"])
        self.assertIsNone(meta_event3["condition"]["vocal_language"])
        self.assertEqual(dit_language(meta_event3["condition"]["vocal_language"], options3["lyrics"]), "zxx")


if __name__ == "__main__":
    unittest.main()
