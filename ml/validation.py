"""Cross-validation splits shared by the models in ml/."""
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold


def make_folds(X, y, groups, n_splits: int, seed: int):
    """Train/test index pairs. With groups (for example customers), no group is on both sides of a split."""
    if groups is None:
        return list(StratifiedKFold(n_splits, shuffle=True, random_state=seed).split(X, y))
    return list(StratifiedGroupKFold(n_splits, shuffle=True, random_state=seed).split(X, y, groups))
