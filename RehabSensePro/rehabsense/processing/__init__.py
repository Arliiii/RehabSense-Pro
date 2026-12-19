"""Per-sample signal processing (pure NumPy/SciPy, no I/O).

buffers        ring buffers
filters        streaming Butterworth low-pass
orientation    accelerometer tilt and complementary filter
calibration    gyro bias, neutral position, grip rest/max
pipeline       ties everything together: SensorPacket -> ProcessedSample
"""
