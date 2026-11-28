"""Count-vector representation and baseline detectors (Isolation Forest & PCA) for log anomalies."""

import numpy as np
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest


class TemplateCountVectorizer:
    """Transforms template occurrences into fixed-length numerical frequency vectors."""

    def __init__(
        self,
        normalize: str = "ratio",  # 'ratio', 'count', or 'l2'
    ) -> None:
        """Initialize template count vectorizer.

        Args:
            normalize: Normalization mode ('ratio', 'count', 'l2').
        """
        self.normalize = normalize
        self.vocabulary_: dict[int, int] = {}
        self.reverse_vocabulary_: dict[int, int] = {}
        self.is_fitted = False

    def fit(self, template_id_lists: list[list[int]]) -> "TemplateCountVectorizer":
        """Learn unique template vocabulary from training window clusters.

        Args:
            template_id_lists: List of windows, where each window is a list of template cluster IDs.

        Returns:
            self
        """
        unique_ids = sorted({tid for window in template_id_lists for tid in window})
        self.vocabulary_ = {tid: idx for idx, tid in enumerate(unique_ids)}
        self.reverse_vocabulary_ = {idx: tid for tid, idx in self.vocabulary_.items()}
        self.is_fitted = True
        return self

    def transform(self, template_id_lists: list[list[int]]) -> np.ndarray:
        """Convert list of template occurrences into a 2D count matrix.

        Args:
            template_id_lists: List of windows containing cluster IDs.

        Returns:
            numpy array of shape (N, len(vocabulary_)).
        """
        n_samples = len(template_id_lists)
        vocab_size = len(self.vocabulary_)
        matrix = np.zeros((n_samples, vocab_size), dtype=np.float32)

        for i, window in enumerate(template_id_lists):
            total_tokens = len(window)
            for tid in window:
                if tid in self.vocabulary_:
                    matrix[i, self.vocabulary_[tid]] += 1.0

            if self.normalize == "ratio" and total_tokens > 0:
                matrix[i] /= float(total_tokens)
            elif self.normalize == "l2":
                norm = np.linalg.norm(matrix[i])
                if norm > 0:
                    matrix[i] /= norm

        return matrix

    def fit_transform(self, template_id_lists: list[list[int]]) -> np.ndarray:
        """Fit and transform in one step."""
        return self.fit(template_id_lists).transform(template_id_lists)


class IsolationForestLogDetector:
    """Baseline Model: Isolation Forest trained on template count vectors."""

    def __init__(
        self,
        n_estimators: int = 100,
        contamination: float = 0.05,
        random_state: int = 42,
    ) -> None:
        """Initialize Isolation Forest baseline."""
        self.model = IsolationForest(
            n_estimators=n_estimators,
            contamination=contamination,
            random_state=random_state,
        )
        self.is_trained = False
        self._min_dec = -0.5
        self._max_dec = 0.5

    def fit(self, X: np.ndarray) -> None:
        """Fit the Isolation Forest on normal count vectors.

        Args:
            X: Matrix of shape (N, vocab_size).
        """
        if len(X) == 0:
            raise ValueError("Cannot fit Isolation Forest on empty matrix")

        self.model.fit(X)
        decisions = self.model.decision_function(X)
        self._min_dec = float(np.min(decisions))
        self._max_dec = float(np.max(decisions))
        self.is_trained = True

    def score_vector(self, vec: np.ndarray) -> float:
        """Score a single count vector and return calibrated anomaly score in [0.0, 1.0].

        Args:
            vec: 1D array of shape (vocab_size,) or 2D array (1, vocab_size).

        Returns:
            Anomaly score between 0.0 (completely nominal) and 1.0 (anomalous).
        """
        if not self.is_trained:
            return 0.0

        if vec.ndim == 1:
            vec_2d = vec.reshape(1, -1)
        else:
            vec_2d = vec

        # Decision function: positive for inliers, negative for outliers
        dec = float(self.model.decision_function(vec_2d)[0])

        # Smooth sigmoidal inversion centered at 0.0:
        # dec > 0 -> score < 0.5; dec < 0 -> score > 0.5
        score = 1.0 / (1.0 + np.exp(8.0 * dec))
        return float(np.clip(score, 0.0, 1.0))


class PCALogDetector:
    """Baseline Model: Subspace PCA reconstruction error detector for log frequencies."""

    def __init__(
        self,
        n_components: int | None = None,
        variance_ratio: float = 0.95,
        random_state: int = 42,
    ) -> None:
        """Initialize PCA log anomaly detector."""
        self.n_components = n_components
        self.variance_ratio = variance_ratio
        self.random_state = random_state
        self.pca: PCA | None = None
        self.is_trained = False
        self._max_rec_error: float = 1.0

    def fit(self, X: np.ndarray) -> None:
        """Fit PCA on normal log count vectors."""
        if len(X) < 2 or X.shape[1] == 0 or float(np.var(X, axis=0).sum()) < 1e-9:
            # Need at least 2 samples with column variance to compute PCA components
            self.is_trained = False
            return

        max_comp = min(X.shape[0] - 1, X.shape[1])
        n_comp = self.n_components or min(10, max_comp)
        n_comp = max(1, min(n_comp, max_comp))

        self.pca = PCA(n_components=n_comp, random_state=self.random_state)
        self.pca.fit(X)

        # Compute training reconstruction errors
        reconstructed = self.pca.inverse_transform(self.pca.transform(X))
        rec_errors = np.mean((X - reconstructed) ** 2, axis=1)
        self._max_rec_error = float(np.percentile(rec_errors, 99)) if len(rec_errors) > 0 else 1.0
        self._max_rec_error = max(1e-6, self._max_rec_error)
        self.is_trained = True

    def score_vector(self, vec: np.ndarray) -> float:
        """Score count vector using reconstruction error, normalized to [0.0, 1.0]."""
        if not self.is_trained or self.pca is None:
            return 0.0

        if vec.ndim == 1:
            vec_2d = vec.reshape(1, -1)
        else:
            vec_2d = vec

        reconstructed = self.pca.inverse_transform(self.pca.transform(vec_2d))
        rec_error = float(np.mean((vec_2d - reconstructed) ** 2))

        score = rec_error / (self._max_rec_error * 2.0)
        return float(np.clip(score, 0.0, 1.0))
