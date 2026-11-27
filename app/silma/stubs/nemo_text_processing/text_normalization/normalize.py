# Stub: the real package needs pynini, which has no Windows build. We pass already-vowelled
# text and disable normalisation, so this is never called for real work.
class Normalizer:
    def __init__(self, *a, **k):
        pass

    def normalize(self, text, *a, **k):
        return text
