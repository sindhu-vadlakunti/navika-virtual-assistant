"""Fine-tune NAVIKA's YOLO-World detector on an approved radar dataset.

Dataset annotations use standard YOLO detection format. Copy and edit
data/cv_dataset_template.yaml, then run this script while the API server is
stopped so training has exclusive access to the GPU.
"""

import argparse
from pathlib import Path

from ultralytics import YOLOWorld


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE = PROJECT_ROOT / "media" / "cv_models" / "yolov8s-worldv2.pt"
DEFAULT_OUTPUT = PROJECT_ROOT / "media" / "cv_models" / "navika-radar-detector.pt"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="Radar dataset YAML path")
    parser.add_argument("--base", default=str(DEFAULT_BASE))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    args = parser.parse_args()

    data_path = Path(args.data).resolve()
    base_path = Path(args.base).resolve()
    output_path = Path(args.output).resolve()
    if not data_path.exists():
        raise FileNotFoundError(f"Dataset YAML not found: {data_path}")
    if not base_path.exists():
        raise FileNotFoundError(f"Base YOLO-World weights not found: {base_path}")

    model = YOLOWorld(str(base_path))
    results = model.train(
        data=str(data_path),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=0,
        project=str(PROJECT_ROOT / "data" / "cv_training_runs"),
        name="navika_radar_detector",
    )
    best = Path(results.save_dir) / "weights" / "best.pt"
    if not best.exists():
        raise RuntimeError(f"Training completed without best.pt in {results.save_dir}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(best.read_bytes())
    print(f"Saved radar detector: {output_path}")


if __name__ == "__main__":
    main()
