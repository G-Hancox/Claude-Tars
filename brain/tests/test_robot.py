"""Which robot the brain is for: TARS keeps his folder, CASE gets his own, the PC's are shared."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def paths(robot):
    home = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if not k.startswith("TARS_")}
    env.update(HOME=home, USERPROFILE=home, TARS_ROBOT=robot)
    out = subprocess.run([sys.executable, "-c",
                          "import tars_robot as r, tars_memory as m, tars_gaming as g, tars_people as p;"
                          "print(r.NAME, m.FOLDER, g.FILE, p.DATA, sep='|')"],
                         cwd=HERE, env=env, capture_output=True, text=True, check=True)
    return home, out.stdout.strip().split("|")


class RobotTests(unittest.TestCase):
    def test_tars_keeps_his_folder(self):
        home, (name, memory, gaming, people) = paths("tars")
        self.assertEqual(name, "TARS")
        self.assertEqual(memory, os.path.join(home, ".claude_tars"))
        self.assertEqual(gaming, os.path.join(home, ".claude_tars", "gaming.json"))

    def test_case_has_his_own_and_shares_the_pcs(self):
        home, (name, memory, gaming, people) = paths("case")
        self.assertEqual(name, "CASE")
        self.assertEqual(memory, os.path.join(home, ".claude_case"))        # his own notebook
        self.assertEqual(gaming, os.path.join(home, ".claude_tars", "gaming.json"))   # one graphics card
        self.assertEqual(people, os.path.join(home, ".claude_tars"))        # they both know G


class CaseCharacterTests(unittest.TestCase):
    def test_case_gets_his_own_claude_folder_and_character(self):
        home = tempfile.mkdtemp()
        env = {k: v for k, v in os.environ.items() if not k.startswith("TARS_")}
        env.update(HOME=home, USERPROFILE=home, TARS_ROBOT="case", TARS_DATA_DIR=home)
        code = ("import tars_robot as r, tars_voice as v, os, json;"
                "h = r.claude_home(); c = open(os.path.join(h, 'CLAUDE.md'), encoding='utf-8').read();"
                "m = json.load(open(os.path.join(h, '.mcp.json')));"
                "print(h.endswith(os.path.join('robots', 'case')), 'in a CASE body' in c, 'Hey CASE' in c,"
                "'Hey TARS' not in c, 'earnest' in c, 'TARS is the other robot' in c,"
                "m['mcpServers']['tars']['env']['TARS_ROBOT'], 'CASE' in v.PERSONAS['tars'],"
                "v.LOCK_PORT, r.in_character('CASE mode'), r.in_character('claude'))")
        out = subprocess.run([sys.executable, "-c", code], cwd=HERE, env=env,
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["True"] * 6 + ["case", "True", "47821", "tars", "claude"])


if __name__ == "__main__":
    unittest.main()
