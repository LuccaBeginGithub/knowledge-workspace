"""Versioned preprocessing applied only to input sent to Qdrant BM25."""

import re
from functools import partial

PHASE_ZERO_PREPROCESSING = {"name": "han_bigrams_dotted_firmware", "version": 1}
FIRMWARE = re.compile(r"\bV\d+(?:\.\d+){3}\b", re.IGNORECASE)
HAN_RUN = re.compile(r"[\u3400-\u9fff]+")


def sparse_text(text: str) -> str:
    def han_bigrams(match):
        word = match[0]
        return " " + (" ".join(word[i:i + 2] for i in range(len(word) - 1)) or word) + " "

    text = FIRMWARE.sub(lambda match: match[0].replace(".", "_"), text)
    return HAN_RUN.sub(han_bigrams, text)


def sparse_encoder(model: str, preprocessing: dict, *, encoder=None):
    if preprocessing != PHASE_ZERO_PREPROCESSING:
        raise ValueError("Unsupported sparse preprocessing configuration")
    if encoder is None:
        from llama_index.vector_stores.qdrant.utils import fastembed_sparse_encoder
        encoder = fastembed_sparse_encoder(model_name=model)
    return partial(_encode, encoder)


def _encode(encoder, texts):
    return encoder([sparse_text(text) for text in texts])
