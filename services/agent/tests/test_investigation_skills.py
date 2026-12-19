"""The agent's investigation playbooks (services/agent/skills, ADR-0006) load as Agent Framework skills: valid names and
descriptions."""

import asyncio
import unittest

from agent_framework import FileSkillsSource, SkillsSourceContext

from investigator import SKILLS_FOLDER


def load_skills() -> dict:
    source = FileSkillsSource(SKILLS_FOLDER, script_extensions=())
    skills = asyncio.run(source.get_skills(SkillsSourceContext(agent=None)))
    return {skill.frontmatter.name: skill for skill in skills}


class InvestigationSkillsTests(unittest.TestCase):
    def test_both_playbooks_load_with_a_description(self):
        skills = load_skills()

        self.assertEqual(sorted(skills), ["account-activity", "malicious-execution", "unknown-incident-type"])
        for skill in skills.values():
            self.assertTrue(skill.frontmatter.description)


if __name__ == "__main__":
    unittest.main()
