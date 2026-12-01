import unittest

from src.keyphrase_extractor import KeyphraseExtractor


class ParallelExtractionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extractor = KeyphraseExtractor()
        texts = ["Recurring tight hole on connections", "Mud pump failure while circulating",
                 "Daily report updated", "Severe lost circulation at the casing shoe"]
        cls.records = [{"record_id": str(i), "text": texts[i % len(texts)]} for i in range(300)]

    def test_multiprocess_output_matches_single_process_in_order(self):
        single = list(self.extractor.extract_many(self.records, batch_size=16, n_process=1))
        multi = list(self.extractor.extract_many(self.records, batch_size=16, n_process=2))
        self.assertEqual(single, multi)
        self.assertEqual([rid for rid, _ in multi], [r["record_id"] for r in self.records])

    def test_batch_matches_one_by_one(self):
        batch = dict(self.extractor.extract_many(self.records[:8]))
        for record in self.records[:8]:
            self.assertEqual(batch[record["record_id"]], self.extractor.extract(record["text"]))


if __name__ == "__main__":
    unittest.main()
