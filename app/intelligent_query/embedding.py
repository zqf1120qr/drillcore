from pathlib import Path
from threading import Lock

from . import config
from .llm import ModelUnavailable

_model = None
_lock = Lock()


def embed_many(texts: list[str]) -> list[list[float]]:
    """本地模型按需加载，串行复用实例，禁止自动下载模型。"""
    global _model
    if not texts:
        return []
    if any(not text.strip() for text in texts):
        raise ValueError("向量化文本不能为空")
    with _lock:
        try:
            if _model is None:
                if not config.EMBEDDING_PATH or not Path(config.EMBEDDING_PATH).is_dir():
                    raise ValueError("请设置有效的 QUERY_EMBEDDING_PATH 本地模型目录")
                from FlagEmbedding import BGEM3FlagModel

                _model = BGEM3FlagModel(
                    config.EMBEDDING_PATH, devices=[config.EMBEDDING_DEVICE], use_fp16=False,
                )
            import numpy as np

            vectors = np.asarray(_model.encode(
                texts, batch_size=config.EMBEDDING_BATCH_SIZE,
                max_length=config.EMBEDDING_MAX_LENGTH,
                return_dense=True, return_sparse=False, return_colbert_vecs=False,
            )["dense_vecs"])
            if (vectors.shape != (len(texts), config.EMBEDDING_DIMENSION)
                    or not np.isfinite(vectors).all()
                    or (np.linalg.norm(vectors, axis=1) == 0).any()):
                raise ValueError("模型返回无效的 1024 维稠密向量")
            return vectors.tolist()
        except Exception as exc:
            raise ModelUnavailable(f"BGE-M3 向量化失败：{exc}") from exc


def embed(text: str) -> list[float]:
    return embed_many([text])[0]
