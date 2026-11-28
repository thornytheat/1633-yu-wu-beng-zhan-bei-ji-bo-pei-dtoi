from math import sqrt

from rainrelay.pump_subspace.estimator import principal_axis


def test_power_iteration_retains_joint_hydraulic_axis():
    vector, variance = principal_axis([[4, 4, 0], [4, 4, 0], [0, 0, 0.1]])
    assert abs(variance - 8) < 1e-7
    assert abs(vector[0] - 1 / sqrt(2)) < 1e-7 and abs(vector[0] - vector[1]) < 1e-7
