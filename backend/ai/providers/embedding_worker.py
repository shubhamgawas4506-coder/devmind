"""Isolated CPU embedding inference."""

import json
import sys
from pathlib import Path


def run(model_dir, texts):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    root = Path(model_dir)

    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC

    session = ort.InferenceSession(
        str(root / "model.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )

    vectors = []

    for text in texts:
        encoded = tokenizer.encode(text)

        values = {
            "input_ids": np.array([encoded.ids], dtype=np.int64),
            "attention_mask": np.array([encoded.attention_mask], dtype=np.int64),
            "token_type_ids": np.array([encoded.type_ids], dtype=np.int64),
        }

        inputs = {item.name: values[item.name] for item in session.get_inputs()}

        hidden = session.run(None, inputs)[0]

        mask = values["attention_mask"][..., None].astype(np.float32)

        pooled = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1e-9)

        vector = pooled[0]

        if vector.shape != (384,):
            raise ValueError("Invalid dimensions")

        if not np.isfinite(vector).all():
            raise ValueError("Invalid embedding")

        norm = float(np.linalg.norm(vector))

        if norm <= 0:
            raise ValueError("Zero embedding")

        vectors.append((vector / norm).tolist())

    return vectors


def main():
    try:
        payload = json.loads(sys.stdin.read(65537))

        texts = payload["texts"]

        if (
            not isinstance(texts, list)
            or not 1 <= len(texts) <= 8
            or any(
                not isinstance(text, str) or not text.strip() or len(text) > 2000
                for text in texts
            )
            or sum(map(len, texts)) > 12000
        ):
            raise ValueError("Invalid input")

        vectors = run(sys.argv[1], texts)

        print(json.dumps(vectors, allow_nan=False))

    except Exception:
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
