"""Tela Sigma Refiner — ComfyUI node.

Port of YCNodes-MiniMax-H3's "H3 Sigma Refiner" to Tela's native sigma interface.
It takes a base sigma ladder (Tela `--knots`), adds `extra_steps` refinement steps
in the low-sigma tail (first sigma <= start_at_sigma) and re-spaces that tail
with the chosen curve. The result is returned as a TELA_OPTS bundle (key:
"knots") that plugs straight into TelaVideoRender's `advanced` input, plus the
refined knots CSV as a plain string.

Tela core has no `--sigma-refiner` flag, but per-request `knots` (TELA_OPTS)
overrides the video sigma schedule — verified: log shows
"schedule source=explicit --knots steps=7".
"""

import math


def _parse_knots(text):
    out = []
    for piece in str(text).replace("\n", ",").split(","):
        piece = piece.strip()
        if piece:
            out.append(float(piece))
    return out


def _fmt(x):
    return "%.6g" % x


class TelaSigmaRefiner:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "extra_steps": ("INT", {"default": 1, "min": 0, "max": 15, "step": 1,
                                        "tooltip": "Number of extra refinement steps in the low-sigma tail (0 = off)."}),
                "start_at_sigma": ("FLOAT", {"default": 0.70, "min": 0.0, "max": 20.0, "step": 0.01,
                                             "tooltip": "Refinement begins at the first sigma <= this value."}),
                "end_at_sigma": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 5.0, "step": 0.01,
                                           "tooltip": "Lower sigma bound of the refined tail."}),
                "spacing": (["cosine", "linear", "exponential"], {"default": "cosine"}),
            },
            "optional": {
                "base_knots": ("STRING", {
                    "default": "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0",
                    "multiline": False,
                    "tooltip": "Base sigma ladder (comma separated, strictly decreasing, ending 0.0). "
                               "Default is the Pika H3 Flex Ref2VA 6-step ladder used by the current tela serve preset. "
                               "For other presets paste their --knots ladder here.",
                }),
            },
        }

    RETURN_TYPES = ("TELA_OPTS", "STRING")
    RETURN_NAMES = ("advanced", "refined_knots")
    FUNCTION = "refine"
    CATEGORY = "tela"

    def refine(self, extra_steps, start_at_sigma, end_at_sigma, spacing,
               base_knots="1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0"):
        sigmas = _parse_knots(base_knots)
        if len(sigmas) < 2:
            raise ValueError("Tela Sigma Refiner: base_knots needs at least 2 values")
        for i in range(1, len(sigmas)):
            if not sigmas[i] < sigmas[i - 1]:
                raise ValueError("Tela Sigma Refiner: base_knots must be strictly decreasing")
        if sigmas[-1] < 0.0 or sigmas[0] > 1.0:
            raise ValueError("Tela Sigma Refiner: every sigma must be in [0, 1]")

        refined = list(sigmas)
        extra = int(extra_steps)
        if extra > 0:
            idx = -1
            for i, s in enumerate(sigmas):
                if s <= start_at_sigma:
                    idx = i
                    break
            # No sigma at/below the threshold, or only the final 0.0 left -> unchanged.
            if idx != -1 and idx < len(sigmas) - 1:
                head = sigmas[:idx]
                A = sigmas[idx]
                B = max(float(end_at_sigma), sigmas[-1])
                tail_len = (len(sigmas) - idx) + extra
                t = [i / (tail_len - 1) for i in range(tail_len)]
                if spacing == "cosine":
                    factor = [(1.0 - math.cos(x * math.pi)) / 2.0 for x in t]
                elif spacing == "exponential":
                    alpha = 3.0
                    factor = [(math.exp(x * alpha) - 1.0) / (math.exp(alpha) - 1.0) for x in t]
                else:
                    factor = t
                new_tail = [A + (B - A) * f for f in factor]
                # Keep an absolute 0.0 convergence point when the original ended at 0.0.
                if sigmas[-1] == 0.0 and B > 0.0:
                    new_tail.append(0.0)
                refined = head + new_tail

        csv = ",".join(_fmt(x) for x in refined)
        return ({"knots": csv}, csv)


NODE_CLASS_MAPPINGS = {"TelaSigmaRefiner": TelaSigmaRefiner}
NODE_DISPLAY_NAME_MAPPINGS = {"TelaSigmaRefiner": "Tela Sigma Refiner"}
