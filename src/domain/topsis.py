import numpy as np

from src.domain.model import (
    CRITERIA_SPECS,
    CriteriaWeights,
    Laptop,
    TopsisRankedItem,
    TopsisResult,
)


def compute_pareto_mask(laptops: list[Laptop]) -> list[bool]:
    """
    Определяет множество Парето-оптимальных (недоминируемых) альтернатив.
    Альтернатива k доминирует i, если по всем критериям k не хуже i
    и хотя бы по одному критерию строго лучше (векторизованный расчёт).
    """
    n = len(laptops)
    if n == 0:
        return []
    if n == 1:
        return [True]

    matrix = np.array([laptop.criteria_vector() for laptop in laptops], dtype=float)
    # Приводим все критерии к направлению максимизации: cost (min) умножаем на -1
    signs = np.array(
        [1.0 if spec.direction == "max" else -1.0 for spec in CRITERIA_SPECS],
        dtype=float,
    )
    oriented = matrix * signs

    # Матрица доминирования dom[k, i] == True, если k доминирует i
    no_worse = np.all(oriented[:, None, :] >= oriented[None, :, :], axis=2)
    strictly_better = np.any(oriented[:, None, :] > oriented[None, :, :], axis=2)
    dominates = no_worse & strictly_better
    is_dominated = np.any(dominates, axis=0)
    return [bool(not flag) for flag in is_dominated]


def rank_laptops_topsis(
    laptops: list[Laptop],
    weights: CriteriaWeights,
) -> TopsisResult:
    """
    Классический 6-шаговый алгоритм TOPSIS с поддержкой критериев
    минимизации (cost), максимизации (benefit) и выделением множества Парето.
    """
    if not laptops:
        return TopsisResult(
            items=[],
            ideal_solution={},
            anti_ideal_solution={},
            ideal_raw_values={},
            anti_ideal_raw_values={},
            pareto_count=0,
        )

    matrix = np.array([laptop.criteria_vector() for laptop in laptops], dtype=float)
    w = np.array(weights.as_vector(), dtype=float)
    pareto_mask = compute_pareto_mask(laptops)

    # Шаг 1. Векторная нормализация матрицы решений
    # Масштабирование предотвращает переполнение при возведении в квадрат.
    matrix_scaled = matrix / np.max(matrix, axis=0)
    norms = np.sqrt(np.sum(matrix_scaled ** 2, axis=0))
    norms = np.where(norms == 0, 1.0, norms)
    norm_matrix = matrix_scaled / norms

    # Шаг 2. Взвешенная нормализованная матрица
    weighted = norm_matrix * w

    # Шаг 3. Определение идеального (A*) и анти-идеального (A-) решений
    ideal = np.zeros(len(CRITERIA_SPECS), dtype=float)
    anti_ideal = np.zeros(len(CRITERIA_SPECS), dtype=float)
    ideal_raw: dict[str, float] = {}
    anti_ideal_raw: dict[str, float] = {}

    for j, spec in enumerate(CRITERIA_SPECS):
        col = weighted[:, j]
        raw_col = matrix[:, j]
        if spec.direction == "max":
            ideal[j] = np.max(col)
            anti_ideal[j] = np.min(col)
            ideal_raw[spec.code] = round(float(np.max(raw_col)), 4)
            anti_ideal_raw[spec.code] = round(float(np.min(raw_col)), 4)
        else:  # direction == "min" (cost)
            ideal[j] = np.min(col)
            anti_ideal[j] = np.max(col)
            ideal_raw[spec.code] = round(float(np.min(raw_col)), 4)
            anti_ideal_raw[spec.code] = round(float(np.max(raw_col)), 4)

    # Шаг 4. Евклидовы расстояния до A* (D+) и до A- (D-)
    dist_ideal = np.sqrt(np.sum((weighted - ideal) ** 2, axis=1))
    dist_anti_ideal = np.sqrt(np.sum((weighted - anti_ideal) ** 2, axis=1))

    # Шаг 5. Коэффициент относительной близости C_i* (без деления на ноль)
    denom = dist_ideal + dist_anti_ideal
    closeness = np.divide(
        dist_anti_ideal,
        denom,
        out=np.full_like(denom, 0.5, dtype=float),
        where=denom != 0,
    )

    # Шаг 6. Ранжирование по убыванию C_i*
    order = np.argsort(-closeness, kind="stable")

    items: list[TopsisRankedItem] = []
    for rank_idx, idx in enumerate(order, start=1):
        items.append(
            TopsisRankedItem(
                rank=rank_idx,
                laptop=laptops[idx],
                distance_ideal=round(float(dist_ideal[idx]), 4),
                distance_anti_ideal=round(float(dist_anti_ideal[idx]), 4),
                closeness=round(float(closeness[idx]), 4),
                is_pareto=pareto_mask[idx],
            )
        )

    ideal_solution = {
        spec.code: round(float(ideal[j]), 4)
        for j, spec in enumerate(CRITERIA_SPECS)
    }
    anti_ideal_solution = {
        spec.code: round(float(anti_ideal[j]), 4)
        for j, spec in enumerate(CRITERIA_SPECS)
    }

    return TopsisResult(
        items=items,
        ideal_solution=ideal_solution,
        anti_ideal_solution=anti_ideal_solution,
        ideal_raw_values=ideal_raw,
        anti_ideal_raw_values=anti_ideal_raw,
        pareto_count=sum(1 for flag in pareto_mask if flag),
    )
