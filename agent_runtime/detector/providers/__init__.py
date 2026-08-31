"""Deterministic data adapters for the Event Detector.

Every provider returns ``(data, errors)`` and never raises for an ordinary
provider failure.  A scan that cannot reach a provider must find nothing and
leave its cursors untouched, not take the scan down — advancing a cursor past a
window that was never fetched silently loses the detections inside it.
"""
