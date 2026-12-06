"""Pluggable roof segmenters.

* DsmPlaneSegmenter – default; segments roof planes from the DMP OK elevation model
  (see segmentation.py). Works without any trained model.
* TorchOrthoSegmenter – extension point for a neural segmentation model working on
  orthophoto tiles (e.g. a U-Net trained on roof outlines). No model weights are shipped
  with RoofIQ; it activates only if ROOFIQ_TORCH_MODEL points to a TorchScript file
  that maps an RGB tensor [1,3,H,W] to a roof-probability mask [1,1,H,W].
"""
import logging
import os

from django.conf import settings

from roof_analysis.segmentation import segment_roof

log = logging.getLogger("roofiq.segmenters")


class DsmPlaneSegmenter:
    name = "DSM – rovinná segmentace (DMP OK)"

    def segment(self, dsm_raster, footprint):
        cfg = settings.ROOFIQ
        return segment_roof(dsm_raster, footprint, flat_max_slope=cfg["FLAT_ROOF_MAX_SLOPE"],
                            min_area_m2=cfg["MIN_SEGMENT_AREA_M2"])


class TorchOrthoSegmenter:
    """Refines the roof outline from the orthophoto using a TorchScript model."""

    name = "Neuronová segmentace ortofota (TorchScript)"

    def __init__(self, model_path):
        import torch

        self.torch = torch
        self.model = torch.jit.load(model_path, map_location="cpu").eval()

    def roof_mask(self, rgb_uint8):
        import numpy as np

        t = self.torch.from_numpy(rgb_uint8.astype("float32") / 255.0).permute(2, 0, 1)[None]
        with self.torch.no_grad():
            prob = self.model(t)[0, 0].numpy()
        return np.asarray(prob) > 0.5


def get_ortho_segmenter():
    path = os.environ.get("ROOFIQ_TORCH_MODEL")
    if not path or not os.path.exists(path):
        return None
    try:
        return TorchOrthoSegmenter(path)
    except Exception as exc:  # optional component – never break the analysis
        log.warning("TorchScript model could not be loaded: %s", exc)
        return None
