import numpy as np


def clip_unit_interval(u: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    """Clip probabilities away from 0 and 1 so norm.ppf remains finite."""
    return np.clip(u, eps, 1.0 - eps)


def stabilize_correlation_matrix(
    corr: np.ndarray,
    min_eigenvalue: float = 1e-6,
) -> np.ndarray:
    """Ensure a correlation matrix is symmetric, finite, and positive-definite."""
    mat = np.asarray(corr, dtype=float)
    if mat.ndim == 0:
        return np.array([[1.0]], dtype=float)
    if mat.shape == (1, 1):
        return np.array([[1.0]], dtype=float)

    mat = np.nan_to_num(mat, nan=0.0, posinf=1.0, neginf=-1.0)
    mat = (mat + mat.T) / 2.0
    np.fill_diagonal(mat, 1.0)

    eigenvalues, eigenvectors = np.linalg.eigh(mat)
    if np.min(eigenvalues) < min_eigenvalue:
        clipped = np.maximum(eigenvalues, min_eigenvalue)
        mat = (eigenvectors * clipped) @ eigenvectors.T
        mat = (mat + mat.T) / 2.0
        diag = np.sqrt(np.maximum(np.diag(mat), min_eigenvalue))
        mat = mat / np.outer(diag, diag)
        np.fill_diagonal(mat, 1.0)

    return np.clip(mat, -1.0, 1.0)
