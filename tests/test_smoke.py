import numpy as np

import sentinel


def test_package_imports():
    assert sentinel.__version__


def test_numpy_complex_baseband():
    # The simulator will build on complex64 baseband; check the toolchain handles it.
    x = np.exp(1j * 2 * np.pi * 0.1 * np.arange(64)).astype(np.complex64)
    assert x.dtype == np.complex64
    assert np.allclose(np.abs(x), 1.0, atol=1e-6)
