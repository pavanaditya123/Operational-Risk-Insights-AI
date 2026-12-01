from collections import deque
from itertools import islice
from multiprocessing import get_context

import spacy

# Only the tagger + parser are needed for noun chunks; skipping the rest
# roughly halves per-document cost.
_DISABLED = ["ner", "lemmatizer"]


class KeyphraseExtractor:
    def __init__(self, model_name="en_core_web_sm"):
        self.nlp = spacy.load(model_name, disable=_DISABLED)

    def extract(self, text):
        return self._phrases(self.nlp(text))

    def extract_many(self, records, batch_size=256, n_process=1):
        """Yield (record_id, phrases) for an iterable of {"record_id", "text"}.

        Input is consumed lazily, so this works on streams of any length.
        With n_process > 1, batches go to a pool of worker processes that each
        load the model once and send back only the phrase sets, not spaCy
        Doc objects (shipping Docs between processes costs more than parsing).
        Output order always matches input order.
        """
        if n_process <= 1:
            pairs = ((record["text"], record["record_id"]) for record in records)
            for doc, record_id in self.nlp.pipe(pairs, as_tuples=True, batch_size=batch_size):
                yield record_id, self._phrases(doc)
            return

        batches = _batched(((r["record_id"], r["text"]) for r in records), batch_size)
        ctx = get_context("spawn")  # safe with spaCy/torch threads on every OS
        model_name = self.nlp.meta["lang"] + "_" + self.nlp.meta["name"]
        max_in_flight = n_process * 2  # bounded: never reads far ahead of the workers
        with ctx.Pool(n_process, initializer=_init_worker, initargs=(model_name,)) as pool:
            in_flight = deque()
            for batch in batches:
                in_flight.append(pool.apply_async(_extract_batch, (batch,)))
                if len(in_flight) >= max_in_flight:
                    yield from in_flight.popleft().get()
            while in_flight:
                yield from in_flight.popleft().get()

    def _phrases(self, doc):
        phrases = set()
        for chunk in doc.noun_chunks:
            phrase = chunk.text.strip()
            if self._is_valid_phrase(phrase):
                phrases.add(phrase)
        return phrases

    @staticmethod
    def _is_valid_phrase(phrase):
        words = phrase.split()
        return 2 <= len(words) <= 8 and len(phrase) >= 5


def _batched(iterable, size):
    iterator = iter(iterable)
    while batch := list(islice(iterator, size)):
        yield batch


_WORKER = None


def _init_worker(model_name):
    global _WORKER
    _WORKER = KeyphraseExtractor(model_name)


def _extract_batch(batch):
    ids = [record_id for record_id, _ in batch]
    docs = _WORKER.nlp.pipe((text for _, text in batch), batch_size=len(batch))
    return [(record_id, _WORKER._phrases(doc)) for record_id, doc in zip(ids, docs)]
