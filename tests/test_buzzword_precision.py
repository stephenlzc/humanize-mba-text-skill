# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Guard against mechanical over-firing on ordinary MBA/academic vocabulary.

The original complaint was that the detector is "机械" — it flags perfectly
normal thesis words like 转型/优化/挑战/机制 as "AI vocabulary". These words are
legitimate management-research terms and must NOT alone drive the score to
high risk. Genuine internet-jargon buzzwords (赋能/抓手/闭环/痛点) must still fire.
"""

import unittest

from scripts.detect_ai_patterns import AIPatternDetector
from scripts.multi_detector import RuleBasedDetector


class BuzzwordPrecisionTest(unittest.TestCase):
    def setUp(self):
        self.detector = AIPatternDetector()

    def score(self, text):
        matches = self.detector.detect_patterns(text)
        return self.detector.generate_report(text, matches)["summary"]["ai_score"]

    def buzzword_hits(self, text):
        return [m.content for m in self.detector.detect_patterns(text) if m.pattern_type == "ai_buzzwords"]

    def test_ordinary_mba_vocabulary_is_not_flagged_as_ai_buzzword(self):
        text = "本文分析该公司数字化转型过程中的流程优化与风险机制，探讨其面临的挑战。"
        self.assertEqual(self.buzzword_hits(text), [])
        self.assertLess(self.score(text), 40.0)

    def test_genuine_internet_jargon_still_flagged(self):
        text = "该平台通过赋能业务、打通闭环、抓住痛点实现增长。"
        self.assertTrue(self.buzzword_hits(text))

    def test_multi_detector_shares_same_buzzword_precision(self):
        legit = "本文研究企业转型与流程优化的机制。"
        jargon = "赋能闭环抓手痛点。"
        legit_types = {i["type"] for i in RuleBasedDetector().detect(legit).issues}
        jargon_types = {i["type"] for i in RuleBasedDetector().detect(jargon).issues}
        self.assertNotIn("ai_buzzwords", legit_types)
        self.assertIn("ai_buzzwords", jargon_types)


if __name__ == "__main__":
    unittest.main()
