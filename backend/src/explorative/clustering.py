"""Suggested clusters of the points of a 2D projection (POST /clusters/suggest).

The points are scaled by one common factor (their overall standard deviation), so the
geometry the user sees stays the same and distances (DBSCAN's eps) are scale-free.
Without a number of clusters, the partitioning methods pick k in 2..MAX_AUTO_K by the
silhouette score (on a sample of at most SILHOUETTE_SAMPLE points); DBSCAN without eps
takes the 95th percentile of the distances to the min_samples-th neighbour (the knee of
the k-distance plot). Labels are -1 for noise (DBSCAN, HDBSCAN), else 0..k-1, numbered
by decreasing cluster size.
"""

from __future__ import annotations

import enum

import numpy as np
from pydantic import BaseModel, Field

MAX_AUTO_K = 10
SILHOUETTE_SAMPLE = 2000


class ClusterMethod(str, enum.Enum):
    KMEANS = "kmeans"
    AGGLOMERATIVE = "agglomerative"
    DBSCAN = "dbscan"
    HDBSCAN = "hdbscan"
    GMM = "gmm"
    SPECTRAL = "spectral"


# methods with a number of clusters
PARTITIONING = {ClusterMethod.KMEANS, ClusterMethod.AGGLOMERATIVE, ClusterMethod.GMM, ClusterMethod.SPECTRAL}


class ClusterSuggestRequest(BaseModel):
    points: list[list[float]]
    method: ClusterMethod = ClusterMethod.KMEANS
    # partitioning methods: clusters, None to pick by the silhouette score
    n_clusters: int | None = Field(None, ge=1, le=100)
    # DBSCAN: neighbourhood radius in the points' units, None for the k-distance knee
    eps: float | None = Field(None, gt=0)
    # DBSCAN/HDBSCAN: neighbours of a core point / smallest cluster, None for a default
    min_samples: int | None = Field(None, ge=1)
    # agglomerative: ward, average, complete or single
    linkage: str = "ward"
    seed: int = 0


class ClusterSuggestion(BaseModel):
    labels: list[int]
    n_clusters: int
    method: ClusterMethod
    # the parameters used (also the automatically chosen ones)
    params: dict[str, float | int | str | None] = Field({})


def _fit(method: ClusterMethod, X: np.ndarray, k: int, request: ClusterSuggestRequest) -> np.ndarray:
    from sklearn.cluster import AgglomerativeClustering, KMeans, SpectralClustering
    from sklearn.mixture import GaussianMixture

    match method:
        case ClusterMethod.KMEANS:
            return KMeans(n_clusters=k, n_init=10, random_state=request.seed).fit_predict(X)
        case ClusterMethod.AGGLOMERATIVE:
            return AgglomerativeClustering(n_clusters=k, linkage=request.linkage).fit_predict(X)
        case ClusterMethod.GMM:
            return GaussianMixture(n_components=k, random_state=request.seed).fit(X).predict(X)
        case ClusterMethod.SPECTRAL:
            neighbors = max(2, min(10, len(X) - 1))
            return SpectralClustering(
                n_clusters=k, affinity="nearest_neighbors", n_neighbors=neighbors,
                random_state=request.seed, assign_labels="cluster_qr",
            ).fit_predict(X)
    raise ValueError(f"{method} is no partitioning method")


def _auto_k(method: ClusterMethod, X: np.ndarray, request: ClusterSuggestRequest) -> tuple[int, np.ndarray]:
    from sklearn.metrics import silhouette_score

    rng = np.random.default_rng(request.seed)
    sample = rng.choice(len(X), size=min(len(X), SILHOUETTE_SAMPLE), replace=False)
    best: tuple[float, int, np.ndarray] | None = None
    for k in range(2, min(MAX_AUTO_K, len(X) - 1) + 1):
        labels = _fit(method, X, k, request)
        if len(set(labels[sample])) < 2:
            continue
        score = silhouette_score(X[sample], labels[sample])
        if best is None or score > best[0]:
            best = (score, k, labels)
    if best is None:
        return 1, np.zeros(len(X), dtype=int)
    return best[1], best[2]


def _relabel(labels: np.ndarray) -> np.ndarray:
    """Clusters numbered by decreasing size, noise (-1) kept."""
    ids, counts = np.unique(labels[labels >= 0], return_counts=True)
    order = ids[np.argsort(-counts, kind="stable")]
    mapping = {int(old): new for new, old in enumerate(order)}
    return np.array([mapping.get(int(label), -1) for label in labels], dtype=int)


def suggest_clusters(request: ClusterSuggestRequest) -> ClusterSuggestion:
    from sklearn.cluster import DBSCAN, HDBSCAN
    from sklearn.neighbors import NearestNeighbors

    X = np.asarray(request.points, dtype=float)
    if X.ndim != 2 or len(X) == 0:
        return ClusterSuggestion(labels=[], n_clusters=0, method=request.method)
    finite = np.isfinite(X).all(axis=1)
    if not finite.all():
        raise ValueError("The points must be finite")
    scale = float(X.std()) or 1.0
    Xs = (X - X.mean(axis=0)) / scale
    method = request.method
    params: dict = {}
    if len(X) < 3:
        labels = np.zeros(len(X), dtype=int)
    elif method in PARTITIONING:
        if request.n_clusters is not None:
            k = min(request.n_clusters, len(X))
            labels = _fit(method, Xs, k, request)
        else:
            k, labels = _auto_k(method, Xs, request)
        params["n_clusters"] = k
        if method == ClusterMethod.AGGLOMERATIVE:
            params["linkage"] = request.linkage
    elif method == ClusterMethod.DBSCAN:
        min_samples = request.min_samples or max(3, min(10, len(X) // 50 + 3))
        min_samples = min(min_samples, len(X) - 1)
        if request.eps is not None:
            eps = request.eps / scale
        else:
            distances, _ = NearestNeighbors(n_neighbors=min_samples + 1).fit(Xs).kneighbors(Xs)
            eps = float(np.percentile(distances[:, -1], 95)) or 0.1
        labels = DBSCAN(eps=eps, min_samples=min_samples).fit_predict(Xs)
        params.update(eps=eps * scale, min_samples=min_samples)
    else:
        min_cluster_size = request.min_samples or max(5, len(X) // 50)
        min_cluster_size = max(2, min(min_cluster_size, len(X)))
        labels = HDBSCAN(min_cluster_size=min_cluster_size).fit_predict(Xs)
        params["min_samples"] = min_cluster_size
    labels = _relabel(np.asarray(labels))
    return ClusterSuggestion(
        labels=labels.tolist(),
        n_clusters=int(labels.max() + 1) if (labels >= 0).any() else 0,
        method=method,
        params=params,
    )
