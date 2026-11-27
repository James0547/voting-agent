// src/components/CameraCapture.jsx
import React, { useRef, useState, useEffect } from 'react';
import Webcam from 'react-webcam';

export default function CameraCapture({ onCapture, loading }) {
    const webcamRef = useRef(null);
    const [devicesReady, setDevicesReady] = useState(false);
    const [error, setError] = useState(null);

    useEffect(() => {
        // Check camera permission first
        navigator.mediaDevices?.getUserMedia({ video: true })
            .then(() => setDevicesReady(true))
            .catch((err) => setError(err.message || 'Camera access denied'));
    }, []);

    const capture = () => {
        const imageSrc = webcamRef.current?.getScreenshot();
        if (imageSrc) onCapture(imageSrc);
    };

    if (error) {
        return (
            <div className="result-message error" style={{ display: 'block' }}>
                📷 Camera error: {error}. Please allow camera access.
            </div>
        );
    }

    return (
        <div className="camera-container">
            <Webcam
                ref={webcamRef}
                audio={false}
                screenshotFormat="image/jpeg"
                videoConstraints={{ facingMode: 'user', width: 480, height: 480 }}
                mirrored
            />
            <div className="camera-controls">
                <button className="btn btn-primary" onClick={capture} disabled={loading || !devicesReady}>
                    📸 Capture Face
                </button>
            </div>
        </div>
    );
}