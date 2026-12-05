"""End-to-end InstantTensor dispatch test on a miniature checkpoint."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch
from safetensors.torch import save_file


MODEL_PATH = Path(os.environ.get("MODEL_PATH", ""))


@unittest.skipUnless(
    os.name == "posix"
    and torch.cuda.is_available()
    and os.environ.get("MODEL_PATH")
    and (MODEL_PATH / "config.json").is_file(),
    "requires Linux, CUDA and MODEL_PATH for engine geometry",
)
class InstantTensorWeightLoaderTests(unittest.TestCase):
    def test_miniature_checkpoint_uses_direct_loader_and_preserves_weights(self):
        from sash import engine

        hidden = 16
        vocab = 32
        intermediate = 32

        def matrix(rows=16, cols=16):
            return torch.randn(rows, cols, dtype=torch.float32).to(torch.bfloat16)

        layer = "model.language_model.layers.0."
        mtp = "mtp."
        tensors = {
            "model.language_model.embed_tokens.weight": matrix(vocab, hidden),
            "model.language_model.norm.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            "lm_head.weight": matrix(vocab, hidden),
            layer + "input_layernorm.weight": torch.ones(hidden, dtype=torch.bfloat16),
            layer + "post_attention_layernorm.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            layer + "mlp.gate_proj.weight": matrix(intermediate, hidden),
            layer + "mlp.up_proj.weight": matrix(intermediate, hidden),
            layer + "mlp.down_proj.weight": matrix(hidden, intermediate),
            layer + "self_attn.q_proj.weight": matrix(hidden, hidden),
            layer + "self_attn.k_proj.weight": matrix(hidden, hidden),
            layer + "self_attn.v_proj.weight": matrix(hidden, hidden),
            layer + "self_attn.o_proj.weight": matrix(hidden, hidden),
            layer + "self_attn.q_norm.weight": torch.ones(hidden, dtype=torch.bfloat16),
            layer + "self_attn.k_norm.weight": torch.ones(hidden, dtype=torch.bfloat16),
            mtp + "pre_fc_norm_hidden.weight": torch.ones(hidden, dtype=torch.bfloat16),
            mtp + "pre_fc_norm_embedding.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            mtp + "fc.weight": matrix(hidden, hidden),
            mtp + "layers.0.input_layernorm.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            mtp + "layers.0.post_attention_layernorm.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            mtp + "layers.0.self_attn.q_proj.weight": matrix(hidden, hidden),
            mtp + "layers.0.self_attn.k_proj.weight": matrix(hidden, hidden),
            mtp + "layers.0.self_attn.v_proj.weight": matrix(hidden, hidden),
            mtp + "layers.0.self_attn.o_proj.weight": matrix(hidden, hidden),
            mtp + "layers.0.self_attn.q_norm.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            mtp + "layers.0.self_attn.k_norm.weight": torch.ones(
                hidden, dtype=torch.bfloat16
            ),
            mtp + "layers.0.mlp.gate_proj.weight": matrix(intermediate, hidden),
            mtp + "layers.0.mlp.up_proj.weight": matrix(intermediate, hidden),
            mtp + "layers.0.mlp.down_proj.weight": matrix(hidden, intermediate),
            mtp + "norm.weight": torch.ones(hidden, dtype=torch.bfloat16),
        }
        expected_lm = engine.fp8_quant_w(tensors["lm_head.weight"].cuda())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_file(tensors, str(root / "model.safetensors"))
            with (
                patch.object(engine, "N_LAYERS", 1),
                patch.object(engine, "ATTN_LAYERS", frozenset({0})),
                patch.object(engine, "VOCAB", vocab),
                patch.object(engine, "HIDDEN", hidden),
                patch.object(engine, "INTER", intermediate),
            ):
                weights = engine._load_weights_instanttensor(str(root), 0, 1)

        self.assertEqual(tuple(weights.embed.shape), (vocab, hidden))
        self.assertTrue(
            torch.equal(
                weights.embed.cpu().view(torch.uint8),
                tensors["model.language_model.embed_tokens.weight"].view(torch.uint8),
            )
        )
        self.assertTrue(
            torch.equal(
                weights.lm_fp8.view(torch.uint8),
                expected_lm[0].view(torch.uint8),
            )
        )
        self.assertTrue(torch.equal(weights.lm_s, expected_lm[1]))
        self.assertEqual(len(weights.layers), 1)
        self.assertIsNone(weights.vit)


if __name__ == "__main__":
    unittest.main()
