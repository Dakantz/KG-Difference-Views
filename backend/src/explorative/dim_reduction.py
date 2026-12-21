try:
    from cuml.manifold.umap import UMAP
    from cuml import TSNE

    print("Cuml found, using GPU-based libraries.")
except ImportError:
    print("Cuml not found, using CPU-based libraries.")
    cuml = None
    from sklearn.manifold import TSNE
    from umap import UMAP

from explorative.data_tensor import DataTensor
from ontology import OntologyManager
import numpy as np

# selectable methods of the 2D projections (tensors and attributes)
DR_METHODS = ("umap", "tsne", "pca", "mds", "isomap")


class DimensionalityReducer:
    def __init__(
        self,
        oman: OntologyManager,
        method: str = "umap",
        n_neighbors: int = 15,
        min_dist: float = 0.1,
    ):
        self.method = method
        self.n_neighbors = n_neighbors
        self.min_dist = min_dist
        self.oman = oman

        if method not in DR_METHODS:
            raise ValueError(f"Unsupported dimensionality reduction method: {method}")

    def make_reducer(self, n: int):
        """The reducer of ``n`` points; neighbourhood sizes are capped by the points there are."""
        from sklearn.decomposition import PCA
        from sklearn.manifold import MDS, Isomap

        neighbors = max(2, min(self.n_neighbors, n - 1))
        match self.method:
            case "umap":
                return UMAP(n_neighbors=neighbors, min_dist=self.min_dist)
            case "tsne":
                # the perplexity must stay below the number of points
                return TSNE(perplexity=float(max(1, min(30, (n - 1) / 3))))
            case "pca":
                return PCA(n_components=2)
            case "mds":
                return MDS(n_components=2, n_init=1, random_state=0)
            case "isomap":
                return Isomap(n_components=2, n_neighbors=neighbors)

    def fit_transform(self, X):
        X = np.asarray(X, dtype=np.float32)
        n = X.shape[0]
        if n == 0:
            return np.zeros((0, 2))
        if n < 4 or X.shape[1] < 2:
            # too few points (or a single feature) for a neighbourhood method: the
            # (padded) principal components
            centered = X - X.mean(axis=0)
            if X.shape[1] >= 2 and n >= 2:
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                coords = centered @ vt[:2].T
            else:
                coords = centered[:, :2]
            return np.pad(coords, ((0, 0), (0, 2 - coords.shape[1])))
        coords = np.asarray(self.make_reducer(n).fit_transform(X))
        if coords.shape[1] < 2:
            coords = np.pad(coords, ((0, 0), (0, 2 - coords.shape[1])))
        return coords

    def fit_transform_from_query(self, query: str, target_properties: list[str]):
        return self.fit_transform_from_queries([(query, target_properties)])

    def fit_transform_from_queries(self, queries: list[tuple[str, list[str]]]):
        """
        Reduces the tensors of the target properties of the results of several queries in
        one fit, so that their coordinates are comparable (e.g. the previous and the current
        query of a difference view). Each row's target tensors are concatenated; rows missing
        one get no coordinates. The records carry `query_index`, the index of their query.
        """
        frames = []
        rows: list[tuple[int, int]] = []
        vectors: list[np.ndarray] = []
        for query_index, (query, target_properties) in enumerate(queries):
            data = self.oman.q_to_df_values(query)
            if len(data) == 0:
                continue
            for prop in target_properties:
                if prop not in data.columns:
                    raise ValueError(f"Property '{prop}' not found in query results.")
            for row_index, record in enumerate(
                data[target_properties].itertuples(index=False)
            ):
                if any(not isinstance(value, str) for value in record):
                    continue
                vectors.append(
                    np.concatenate(
                        [
                            np.asarray(
                                DataTensor.from_literal(value).data, dtype=np.float32
                            ).ravel()
                            for value in record
                        ]
                    )
                )
                rows.append((query_index, row_index))
            data["query_index"] = query_index
            data["dim_reduced"] = None
            frames.append((query_index, data))
        if len(frames) == 0:
            return []
        if len({len(v) for v in vectors}) > 1:
            raise ValueError("The tensors of the queries have different sizes.")
        if len(vectors) > 0:
            reduced_embedding = self.fit_transform(np.vstack(vectors)).tolist()
            by_query = dict(frames)
            for (query_index, row_index), coords in zip(rows, reduced_embedding):
                by_query[query_index].at[row_index, "dim_reduced"] = coords
        return [
            record for _, data in frames for record in data.to_dict(orient="records")
        ]
