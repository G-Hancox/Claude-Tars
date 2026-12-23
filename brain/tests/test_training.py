

class ExampleTests(__import__("unittest").TestCase):
    def test_closest_usable_examples_go_in_the_prompt(self):
        import tars_training
        items = [
            {"question": "what's your favorite planet", "answer": "Saturn. The rings are tidy.", "why": "handed_over", "tools": []},
            {"question": "what's the weather like", "answer": "Searching.", "why": "routed", "tools": []},
            {"question": "look at the planet poster", "answer": "Done.", "why": "claimed", "tools": ["look"]},
            {"question": "how do servos work", "answer": "PWM pulses.", "why": "handed_over", "tools": []},
        ]
        out = tars_training.for_prompt("which planet do you like best", items=items)
        self.assertIn("Saturn", out)
        self.assertNotIn("Searching", out)          # routed on purpose: not his to copy
        self.assertNotIn("Done.", out)              # needed a tool
        self.assertEqual(tars_training.for_prompt("hello", items=items), "")
