"""Sparse, local YOLO inference for prerecorded driving videos."""

from __future__ import annotations

from typing import Any

from data.sensor_vision import RELEVANT_CLASSES, _MODEL_INFERENCE_LOCK


def analyze_video(
    model: Any,
    video_path: str,
    *,
    sample_count: int = 12,
    sample_interval_s: float = 2.0,
    max_width: int = 960,
) -> tuple[bytes, list[dict[str, Any]], dict[str, Any]]:
    """Detect objects in sampled frames and return an annotated contact sheet.

    Only sampled frames are retained in memory; the source video is never modified.
    """
    import cv2
    import numpy as np

    capture = cv2.VideoCapture(video_path)
    if not capture.isOpened():
        raise ValueError("영상 파일을 열 수 없습니다.")

    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration_s = frame_count / fps if fps > 0 and frame_count > 0 else 0.0
    if duration_s <= 0:
        capture.release()
        raise ValueError("영상 길이 정보를 읽을 수 없습니다.")

    usable_duration = min(duration_s, max(0.0, sample_interval_s * (sample_count - 1)))
    if sample_count <= 1 or usable_duration == 0:
        timestamps = [0.0]
    else:
        timestamps = [usable_duration * i / (sample_count - 1) for i in range(sample_count)]

    names = model.names
    if isinstance(names, list):
        names = dict(enumerate(names))
    target_ids = [i for i, name in names.items() if str(name).lower() in RELEVANT_CLASSES]
    annotated_frames: list[Any] = []
    detections: list[dict[str, Any]] = []
    try:
        for timestamp in timestamps:
            capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
            ok, frame = capture.read()
            if not ok:
                continue
            height, width = frame.shape[:2]
            if width > max_width:
                scale = max_width / width
                frame = cv2.resize(frame, (max_width, round(height * scale)))
            with _MODEL_INFERENCE_LOCK:
                result = model.predict(
                    source=frame,
                    classes=target_ids,
                    conf=0.45,
                    imgsz=640,
                    verbose=False,
                )[0]
            annotated = result.plot()
            cv2.putText(
                annotated,
                f"Video time: {timestamp:.1f}s",
                (18, 36),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
            annotated_frames.append(annotated)
            for box in result.boxes:
                class_id = int(box.cls[0].item())
                detections.append({
                    "영상 시각": f"{timestamp:.1f}초",
                    "객체": str(names[class_id]).lower(),
                    "신뢰도": float(box.conf[0].item()),
                })
    finally:
        capture.release()

    if not annotated_frames:
        raise ValueError("분석할 영상 프레임을 읽지 못했습니다.")

    tile_width, tile_height = 320, 180
    columns = 4
    rows = (len(annotated_frames) + columns - 1) // columns
    height, width = annotated_frames[0].shape[:2]
    contact_sheet = np.zeros((rows * tile_height, columns * tile_width, 3), dtype="uint8")
    for index, frame in enumerate(annotated_frames):
        tile = cv2.resize(frame, (tile_width, tile_height))
        row, column = divmod(index, columns)
        y, x = row * tile_height, column * tile_width
        contact_sheet[y : y + tile_height, x : x + tile_width] = tile
    ok, encoded = cv2.imencode(".png", contact_sheet)
    if not ok:
        raise RuntimeError("탐지 결과 이미지를 만들 수 없습니다.")

    return encoded.tobytes(), detections, {
        "sampled_frames": len(annotated_frames),
        "duration_s": duration_s,
        "width": width,
        "height": height,
        "preview_columns": columns,
        "preview_rows": rows,
    }
