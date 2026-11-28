from math import fsum, sqrt
from statistics import mean, median


def _dot(a, b):
    return fsum(x * y for x, y in zip(a, b))


def _magnitude(seq):
    return sqrt(max(0.0, _dot(seq, seq)))


def principal_axis(covariance):
    seed = max(range(len(covariance)), key=lambda i: covariance[i][i])
    axis = tuple(float(i == seed) for i in range(len(covariance)))
    for _ in range(100):
        product = tuple(_dot(row, axis) for row in covariance)
        magnitude = _magnitude(product)
        if magnitude < 1e-10:
            return axis, 0.0
        updated = tuple(v / magnitude for v in product)
        if _magnitude(tuple(a - b for a, b in zip(axis, updated))) < 1e-9:
            axis = updated
            break
        axis = updated
    return axis, max(0.0, _dot(axis, tuple(_dot(row, axis) for row in covariance)))


def _miss(state, vector):
    pressure = tuple(x - center for x, center in zip(vector, state["common_profile"]))
    energy = _dot(pressure, pressure)
    return sqrt(
        max(
            0.0,
            energy - fsum(_dot(axis, pressure) ** 2 for axis in state["components"]),
        )
    )


def train(rows):
    profile = tuple(mean(column) for column in zip(*(row.x for row in rows)))
    history = [tuple(x - center for x, center in zip(row.x, profile)) for row in rows]
    axes = list(zip(*history))
    covariance = [[_dot(x, y) / (len(rows) - 1) for y in axes] for x in axes]
    total = fsum(covariance[i][i] for i in range(len(covariance)))
    accepted, energy = [], []
    for _ in range(2):
        axis, value = principal_axis(covariance)
        if value < 1e-10:
            break
        accepted.append(axis)
        energy.append(value)
        covariance = [
            [v - value * axis[i] * axis[j] for j, v in enumerate(row)]
            for i, row in enumerate(covariance)
        ]
    data = {
        "common_profile": profile,
        "components": accepted,
        "variance_kept": fsum(energy) / max(total, 1e-8),
    }
    distances = [_miss(data, row.x) for row in rows]
    typical = median(distances)
    data.update(
        typical=typical,
        spread=max(0.10, 1.4826 * median([abs(v - typical) for v in distances])),
    )
    return data


def infer(state, signal):
    excess = max(0, _miss(state, signal.normalized) - state["typical"])
    return excess / (excess + state["spread"] * 1.7)


def explain(state):
    return {**state, "component_count": len(state["components"])}
