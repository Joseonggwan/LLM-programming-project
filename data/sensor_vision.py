"""Local webcam object detection and conservative route-risk adaptation."""

from __future__ import annotations

import threading
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Callable


RELEVANT_CLASSES = {
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "bus",
    "truck",
    "traffic light",
}
INFERENCE_EVERY_N_FRAMES = 4
_MODEL_INFERENCE_LOCK = threading.Lock()


def build_webcam_callback(model: Any, sensor_state: dict[str, Any]) -> Callable:
    """Create a streamlit-webrtc callback that detects relevant COCO objects.

    Frames are inferred locally. Only the latest labels, confidence values and
    normalized boxes are kept in the per-session state; raw frames are not saved.
    """
    import av

    model_names = model.names
    if isinstance(model_names, list):
        model_names = dict(enumerate(model_names))
    target_class_ids = [
        class_id
        for class_id, name in model_names.items()
        if str(name).lower() in RELEVANT_CLASSES
    ]
    callback_state = {"frame_index": 0, "last_annotated": None}

    def video_frame_callback(frame: Any) -> Any:
        image = frame.to_ndarray(format="bgr24")
        callback_state["frame_index"] += 1
        last_annotated = callback_state["last_annotated"]
        if (
            callback_state["frame_index"] % INFERENCE_EVERY_N_FRAMES != 0
            and last_annotated is not None
        ):
            return av.VideoFrame.from_ndarray(last_annotated, format="bgr24")

        with _MODEL_INFERENCE_LOCK:
            result = model.predict(
                source=image,
                classes=target_class_ids,
                conf=0.45,
                imgsz=640,
                verbose=False,
            )[0]

        height, width = image.shape[:2]
        detections = []
        for box in result.boxes:
            class_id = int(box.cls[0].item())
            class_name = str(model_names[class_id]).lower()
            confidence = float(box.conf[0].item())
            x1, y1, x2, y2 = [float(value) for value in box.xyxy[0].tolist()]
            detections.append(
                {
                    "class_name": class_name,
                    "confidence": round(confidence, 3),
                    "box_normalized": [
                        round(max(0.0, min(1.0, x1 / width)), 4),
                        round(max(0.0, min(1.0, y1 / height)), 4),
                        round(max(0.0, min(1.0, x2 / width)), 4),
                        round(max(0.0, min(1.0, y2 / height)), 4),
                    ],
                }
            )

        annotated = result.plot()
        callback_state["last_annotated"] = annotated.copy()
        with sensor_state["lock"]:
            sensor_state["latest"] = {
                "detections": detections,
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "frame_index": callback_state["frame_index"],
                "frame_size": {"width": width, "height": height},
            }
        return av.VideoFrame.from_ndarray(annotated, format="bgr24")

    return video_frame_callback


def add_webcam_observations(
    scenario: dict[str, Any], snapshot: dict[str, Any]
) -> dict[str, Any]:
    """Attach one webcam snapshot to every candidate as unverified context.

    Camera-to-route localization is not available, so this never marks a route
    as clear. Positive detections are preserved as review-level observations.
    """
    enriched = deepcopy(scenario)
    detections = snapshot.get("detections", [])
    hazards_by_route: dict[str, list[dict[str, Any]]] = {}

    for route in enriched.get("route_data", {}).get("routes", []):
        route_hazards = [
            {
                "type": "sensor_coverage",
                "state": "incomplete",
                "source": "webcam_object_detection",
                "observed_at": snapshot.get("observed_at"),
            }
        ]
        for detection in detections:
            class_name = detection.get("class_name")
            evidence = {
                "source": "webcam_object_detection",
                "confidence": detection.get("confidence"),
                "box_normalized": detection.get("box_normalized"),
                "observed_at": snapshot.get("observed_at"),
            }
            if class_name == "person":
                route_hazards.append(
                    {
                        "type": "pedestrian",
                        "state": "present",
                        "crossing": None,
                        **evidence,
                    }
                )
            elif class_name == "traffic light":
                route_hazards.append(
                    {"type": "traffic_signal", "state": "unknown", **evidence}
                )
            elif class_name in RELEVANT_CLASSES:
                route_hazards.append(
                    {"type": "vehicle", "state": "present", **evidence}
                )
        hazards_by_route[route["route_id"]] = route_hazards

    enriched.setdefault("environment", {})["route_hazards"] = hazards_by_route
    enriched["environment"]["sensor_source"] = "webcam_object_detection"
    enriched["environment"]["sensor_observed_at"] = snapshot.get("observed_at")
    enriched["environment"]["sensor_detection_count"] = len(detections)
    return enriched
