from orakion.inference.planner import HardwareBudget, kv_cache_gib, plan_launch

GIB = 1024**3
QWEN3_14B = {"n_layers": 40, "n_head": 40, "n_head_kv": 8, "key_length": 128, "value_length": 128, "n_embd": 5120}
GPT_OSS = {"n_layers": 24, "n_head": 64, "n_head_kv": 8, "key_length": 64, "value_length": 64, "expert_count": 32,
           "expert_used_count": 4}
QWEN35_9B = {"n_layers": 32, "n_head_kv": 4, "key_length": 256, "value_length": 256, "full_attention_interval": 4}
QWEN3_32B = {"n_layers": 64, "n_head_kv": 8, "key_length": 128, "value_length": 128}


def test_kv_cache_formula():
    # 40 camadas * 8 cabeças * (128+128) * 8192 * 2 bytes = 1.25 GiB
    assert abs(kv_cache_gib(QWEN3_14B, 8192) - 1.25) < 1e-6
    # híbrido SSM: só 1/4 das camadas tem KV
    assert abs(kv_cache_gib(QWEN35_9B, 8192) - 32 / 4 * 4 * 512 * 8192 * 2 / GIB) < 1e-9


def test_cpu_plan_on_16gb_without_gpu():
    p = plan_launch(int(9.0e9), QWEN3_14B, HardwareBudget(15.0), 8192)
    assert p.feasible and p.device == "cpu" and p.ctx_size == 8192


def test_reduces_kv_then_context_before_refusing():
    p = plan_launch(int(11.0e9), QWEN3_14B, HardwareBudget(14.0), 16384)
    assert p.feasible and (p.kv_cache_type == "q8_0" or p.ctx_size < 16384) and p.notes


def test_32b_refused_on_16gb():
    p = plan_launch(int(19.76e9), QWEN3_32B, HardwareBudget(15.0), 8192)
    assert not p.feasible and "GiB" in p.reason


def test_full_gpu_on_24gb():
    p = plan_launch(int(19.76e9), QWEN3_32B, HardwareBudget(48.0, [24.0], "cuda"), 8192)
    assert p.feasible and p.device == "gpu" and p.n_gpu_layers == 999
    assert "-ngl" in p.extra_args() and "999" in p.extra_args()


def test_dense_hybrid_on_12gb_gpu():
    p = plan_launch(int(19.76e9), QWEN3_32B, HardwareBudget(48.0, [12.0], "cuda"), 8192)
    assert p.feasible and p.device == "hybrid" and 0 < p.n_gpu_layers < 64


def test_moe_hybrid_keeps_experts_on_cpu():
    p = plan_launch(int(18.56e9), {**GPT_OSS, "n_layers": 48}, HardwareBudget(32.0, [8.0], "cuda"), 8192)
    assert p.feasible and p.device == "hybrid" and p.n_cpu_moe > 0
    assert "--n-cpu-moe" in p.extra_args()


def test_gpu_ignored_when_engine_built_for_cpu():
    p = plan_launch(int(9.0e9), QWEN3_14B, HardwareBudget(15.0, [24.0], None), 8192)
    assert p.device == "cpu"


def test_mmproj_counts_in_memory_and_args():
    p = plan_launch(int(5.68e9), QWEN35_9B, HardwareBudget(15.0), 8192, extra_weights_bytes=int(0.92e9))
    assert p.weights_gib > 6.0
    assert p.extra_args("/m/mmproj.gguf")[-3:] == ["--mmproj", "/m/mmproj.gguf", "--no-mmproj-offload"]
