// src/components/CameraCapture.jsx
import React, { useRef, useState, useEffect } from 'react';
import Webcam from 'react-webcam';

export default function CameraCapture({ onCapture, loading }) {
    const webcamRef = useRef(null);
    const [devicesReady, setDevicesReady] = useState(false);
    const [error, setError] = useState(null);
    const [facingMode, setFacingMode] = useState('user');

    useEffect(() => {
        setDevicesReady(false);
    }, [facingMode]);

    const capture = () => {
        const imageSrc = webcamRef.current?.getScreenshot();
        if (imageSrc) onCapture(imageSrc);
    };

    const handleCameraError = (cameraError) => {
        setDevicesReady(false);
        setError(cameraError?.message || 'Camera access was denied or no camera is available.');
    };

    if (error) {
        return (
            <div className="result-message error" style={{ display: 'block' }}>
                <div>Camera error: {error}</div>
                <button
                    className="btn btn-secondary"
                    onClick={() => {
                        setError(null);
                        setFacingMode(mode => mode === 'user' ? 'environment' : 'user');
                    }}
                >
                    Try the other camera
                </button>
            </div>
        );
    }

    return (
        <div className="camera-container">
            <Webcam
                key={facingMode}
                ref={webcamRef}
                audio={false}
                screenshotFormat="image/jpeg"
                videoConstraints={{
                    facingMode: { ideal: facingMode },
                    width: { ideal: 480 },
                    height: { ideal: 480 },
                }}
                onUserMedia={() => {
                    setError(null);
                    setDevicesReady(true);
                }}
                onUserMediaError={handleCameraError}
                mirrored={facingMode === 'user'}
            />
            <div className="camera-controls">
                <button
                    className="btn btn-secondary"
                    onClick={() => setFacingMode(mode => mode === 'user' ? 'environment' : 'user')}
                    disabled={loading}
                >
                    {facingMode === 'user' ? '🔄 Use back camera' : '🔄 Use front camera'}
                </button>
                <button className="btn btn-primary" onClick={capture} disabled={loading || !devicesReady}>
                    📸 Capture Face
                </button>
            </div>
        </div>
    );
}