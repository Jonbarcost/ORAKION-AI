import pytest

from orakion.errors import InsufficientResources
from orakion.inference.router import route
from tests.conftest import make_gguf


def test_fallback_to_smaller_model(ctx_factory, tmp_path):
    ctx = ctx_factory()
    big = ctx.catalog.import_file(make_gguf(tmp_path / "big.gguf", name="big", n=4096), license="MIT", source="x")
    ctx.catalog.select(big.id)
    from orakion.hardware.profiles import fits_in_memory

    small = [m for m in ctx.catalog.ready_models() if m.name == "tiny-test"][0]
    _, need_small = fits_in_memory(small.size_bytes, 4096, 0)
    _, need_big = fits_in_memory(big.size_bytes, 4096, 0)
    assert need_small <= need_big
    avail = 0.5 + 4096 * 0.00012 + small.size_bytes / 1024**3 * 1.1 + 1e-9
    d = route(ctx.catalog, 4096, avail_gib=avail)
    assert d.fallback and d.model.name == "tiny-test" and "capacidade reduzida" in d.notice


def test_no_model_fits(ctx_factory):
    ctx = ctx_factory()
    with pytest.raises(InsufficientResources):
        route(ctx.catalog, 4096, avail_gib=0.1)


def test_preferred_when_fits(ctx_factory):
    ctx = ctx_factory()
    d = route(ctx.catalog, 4096, avail_gib=64)
    assert not d.fallback and d.notice is None
