// src/components/VoterPage.jsx
import React, { useState, useEffect, useRef } from 'react';
import { api } from '../api/client';
import CameraCapture from './CameraCapture';

export default function VoterPage() {
    const [step, setStep] = useState('verify'); // verify → confirm → vote → complete
    const [voterId, setVoterId] = useState('');
    const [voterName, setVoterName] = useState('');
    const [voterInfo, setVoterInfo] = useState(null);
    const [candidates, setCandidates] = useState([]);
    const [votesUsed, setVotesUsed] = useState(0);
    const [maxVotes, setMaxVotes] = useState(3);
    const [votedFor, setVotedFor] = useState([]);
    const [fingerprintVerified, setFingerprintVerified] = useState(false);
    const [fingerprintProgress, setFingerprintProgress] = useState(0);
    const [faceVerified, setFaceVerified] = useState(false);
    const [faceImage, setFaceImage] = useState(null);
    const [facePreview, setFacePreview] = useState(null);
    const [showCamera, setShowCamera] = useState(false);
    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState({ text: '', type: '' });
    const [electionOpen, setElectionOpen] = useState(true);
    const [isHolding, setIsHolding] = useState(false);
    const [cryptoKey, setCryptoKey] = useState(null);
    const [voterPin, setVoterPin] = useState('');

    const fingerprintInterval = useRef(null);

    useEffect(() => {
        loadData();
        initCryptoKeys();
        return () => {
            if (fingerprintInterval.current) clearInterval(fingerprintInterval.current);
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const loadData = async () => {
        try {
            const settings = await api.getSettings();
            setMaxVotes(settings.max_votes_per_voter || 3);
            const start = new Date(settings.voting_start);
            const end = new Date(settings.voting_end);
            const now = new Date();
            setElectionOpen(now >= start && now <= end);

            const candidatesData = await api.getCandidates();
            setCandidates(candidatesData);
        } catch {
            setMessage({ text: 'Failed to load election data', type: 'error' });
        }
    };

    // ===== CRYPTO HELPERS =====
    const initCryptoKeys = async () => {
        try {
            if (!window.crypto?.subtle) {
                console.warn('Web Crypto API not available');
                return;
            }
            const keyPair = await window.crypto.subtle.generateKey(
                { name: 'ECDSA', namedCurve: 'P-256' },
                true,
                ['sign', 'verify']
            );
            setCryptoKey(keyPair);
        } catch (err) {
            console.error('Crypto init error:', err);
        }
    };

    const getFingerprintChallenge = async (id) => {
        const result = await api.getChallenge(id);
        return result;
    };

    const signChallenge = async (challenge) => {
        if (!cryptoKey) throw new Error('Crypto key not available');
        const data = new TextEncoder().encode(challenge);
        const signature = await window.crypto.subtle.sign(
            { name: 'ECDSA', hash: { name: 'SHA-256' } },
            cryptoKey.privateKey,
            data
        );
        return btoa(String.fromCharCode(...new Uint8Array(signature)));
    };

    // ===== FINGERPRINT HOLD =====
    const startFingerprintVerification = () => {
        if (fingerprintVerified || isHolding) return;
        if (!voterId) {
            setMessage({ text: 'Please enter Voter ID first', type: 'error' });
            return;
        }
        setIsHolding(true);
        setFingerprintProgress(0);

        let progress = 0;
        fingerprintInterval.current = setInterval(() => {
            progress += 2;
            setFingerprintProgress(progress);
            if (progress >= 100) {
                clearInterval(fingerprintInterval.current);
                fingerprintInterval.current = null;
                performFingerprintVerification();
            }
        }, 100);
    };

    const cancelFingerprintVerification = () => {
        if (fingerprintInterval.current) {
            clearInterval(fingerprintInterval.current);
            fingerprintInterval.current = null;
        }
        if (fingerprintProgress < 100 && !fingerprintVerified) {
            setFingerprintProgress(0);
            setIsHolding(false);
        }
    };

    const performFingerprintVerification = async () => {
        try {
            const challengeData = await getFingerprintChallenge(voterId);
            const signature = await signChallenge(challengeData.challenge);

            const result = await api.verifyVoter({
                voter_id: voterId,
                challenge: challengeData.challenge,
                signature: signature,
                selfie: faceImage || 'placeholder',
                voter_pin: voterPin || undefined
            });

            if (result.verified) {
                setFingerprintVerified(true);
                setIsHolding(false);
                setMessage({ text: '✅ Fingerprint verified!', type: 'success' });
                setTimeout(() => setMessage({ text: '', type: '' }), 3000);
            } else {
                throw new Error('Verification failed');
            }
        } catch (err) {
            setMessage({ text: err.message || 'Fingerprint verification failed', type: 'error' });
            setIsHolding(false);
            setFingerprintProgress(0);
        }
    };

    // ===== CAMERA CAPTURE =====
    const handleCameraCapture = (dataUrl) => {
        setFaceImage(dataUrl);
        setFacePreview(dataUrl);
        setFaceVerified(true);
        setShowCamera(false);
        setMessage({ text: '✅ Face captured!', type: 'success' });
        setTimeout(() => setMessage({ text: '', type: '' }), 3000);
    };

    const removePhoto = () => {
        setFaceImage(null);
        setFacePreview(null);
        setFaceVerified(false);
    };

    // ===== VERIFY → CONFIRM =====
    const verifyVoter = async () => {
        if (!voterId) {
            setMessage({ text: 'Please enter your Voter ID', type: 'error' });
            return;
        }
        if (!fingerprintVerified) {
            setMessage({ text: 'Please verify your fingerprint first', type: 'error' });
            return;
        }
        if (!faceVerified) {
            setMessage({ text: 'Please capture your face first', type: 'error' });
            return;
        }

        setLoading(true);
        try {
            const info = await api.getVoter(voterId);
            setVoterName(info.name);
            setVoterInfo(info);
            setStep('confirm');
        } catch (err) {
            setMessage({ text: err.message || 'Verification failed', type: 'error' });
        }
        setLoading(false);
    };

    // ===== CAST VOTE =====
    const castVote = async (candidateId) => {
        if (votesUsed >= maxVotes) {
            setMessage({ text: 'You have used all your votes!', type: 'error' });
            return;
        }
        if (votedFor.includes(candidateId)) {
            setMessage({ text: 'Already voted for this candidate', type: 'error' });
            return;
        }

        setLoading(true);
        try {
            const challengeData = await getFingerprintChallenge(voterId);
            const signature = await signChallenge(challengeData.challenge);

            const result = await api.castVote({
                voter_id: voterId,
                candidate_id: candidateId,
                challenge: challengeData.challenge,
                signature: signature,
                selfie: faceImage,
                voter_pin: voterPin || undefined
            });

            setVotesUsed(prev => prev + 1);
            setVotedFor(prev => [...prev, candidateId]);
            setMessage({ text: `✅ Vote cast! Remaining: ${result.remaining}`, type: 'success' });

            if (votesUsed + 1 >= maxVotes) {
                setTimeout(() => setStep('complete'), 1500);
            }
            setTimeout(() => setMessage({ text: '', type: '' }), 3000);
        } catch (err) {
            setMessage({ text: err.message || 'Vote failed', type: 'error' });
        }
        setLoading(false);
    };

    // ============ RENDER: VERIFY ============
    if (step === 'verify') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🔐</span>
                    <h2>Verify Your Identity</h2>
                </div>
                <p className="card-subtitle">Enter your Voter ID, hold to verify, then capture your face</p>

                <div className="form-group">
                    <label htmlFor="voter-id">Voter ID</label>
                    <input
                        id="voter-id"
                        type="text"
                        placeholder="e.g. VOT-0001"
                        value={voterId}
                        onChange={(e) => setVoterId(e.target.value.toUpperCase())}
                    />
                </div>

                <div className="form-group">
                    <label htmlFor="voter-pin">6-digit PIN</label>
                    <input
                        id="voter-pin"
                        type="password"
                        maxLength="6"
                        inputMode="numeric"
                        placeholder="Enter your 6-digit PIN"
                        value={voterPin}
                        onChange={(e) => setVoterPin(e.target.value.replace(/\D/g, ''))}
                    />
                </div>

                <div className="biometric-section">
                    {/* Fingerprint hold */}
                    <div className="biometric-row">
                        <button
                            className={`fingerprint-btn ${fingerprintVerified ? 'verified' : ''}`}
                            onMouseDown={startFingerprintVerification}
                            onMouseUp={cancelFingerprintVerification}
                            onMouseLeave={cancelFingerprintVerification}
                            onTouchStart={startFingerprintVerification}
                            onTouchEnd={cancelFingerprintVerification}
                            onTouchCancel={cancelFingerprintVerification}
                            disabled={loading || fingerprintVerified || !voterId}
                        >
                            <span style={{ fontSize: '2rem' }}>
                                {fingerprintVerified ? '✅' : '👆'}
                            </span>
                            <span>
                                {fingerprintVerified
                                    ? 'Fingerprint Verified!'
                                    : fingerprintProgress > 0 && fingerprintProgress < 100
                                        ? `Scanning... ${fingerprintProgress}%`
                                        : 'Hold Your Finger on Screen (5s)'}
                            </span>
                            {!fingerprintVerified && fingerprintProgress > 0 && (
                                <div style={{ width: '100%', height: 8, background: 'rgba(255,255,255,0.3)', borderRadius: 4, overflow: 'hidden', marginTop: 4 }}>
                                    <div style={{ width: `${fingerprintProgress}%`, height: '100%', background: fingerprintProgress >= 100 ? '#48bb78' : '#f6e05e', transition: 'width 0.1s linear' }} />
                                </div>
                            )}
                        </button>
                    </div>

                    {/* Camera */}
                    <div className="biometric-row">
                        <div style={{ width: '100%' }}>
                            <label style={{ display: 'block', marginBottom: 8, fontWeight: 500 }}>
                                Capture Your Face
                            </label>
                            {!showCamera && !facePreview && (
                                <button
                                    className="btn btn-secondary btn-large"
                                    style={{ width: '100%' }}
                                    onClick={() => setShowCamera(true)}
                                    disabled={loading}
                                >
                                    📷 Open Camera
                                </button>
                            )}
                            {showCamera && (
                                <CameraCapture onCapture={handleCameraCapture} loading={loading} />
                            )}
                            {facePreview && !showCamera && (
                                <div style={{ textAlign: 'center' }}>
                                    <div className="face-preview">
                                        <img src={facePreview} alt="Captured face" />
                                    </div>
                                    <button
                                        className="btn btn-secondary"
                                        onClick={removePhoto}
                                        style={{ marginTop: 8, fontSize: '0.8rem', padding: '4px 12px' }}
                                    >
                                        🔄 Retake
                                    </button>
                                    <div style={{ marginTop: 8, fontSize: '0.85rem', color: '#38a169' }}>
                                        ✅ Face captured!
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>
                </div>

                {message.text && (
                    <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                        {message.text}
                    </div>
                )}

                <button
                    className="btn btn-success btn-large"
                    onClick={verifyVoter}
                    disabled={loading || !fingerprintVerified || !faceVerified}
                >
                    {loading ? '⏳ Verifying...' : '✅ Verify & Continue'}
                </button>

                {!electionOpen && (
                    <div className="result-message error" style={{ display: 'block' }}>
                        ⛔ Election is currently closed
                    </div>
                )}
            </div>
        );
    }

    // ============ RENDER: CONFIRM ============
    if (step === 'confirm') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🪪</span>
                    <h2>Confirm Your Details</h2>
                </div>
                <p className="card-subtitle">Please verify this is you before proceeding to vote.</p>

                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16, padding: 16, background: '#f7fafc', borderRadius: 12 }}>
                    {voterInfo?.face_image && (
                        <img
                            src={voterInfo.face_image}
                            alt="Registered"
                            style={{ width: 140, height: 140, borderRadius: '50%', objectFit: 'cover', border: '3px solid #3182ce' }}
                        />
                    )}
                    <div style={{ textAlign: 'center' }}>
                        <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{voterInfo?.name}</div>
                        <div style={{ color: '#718096' }}>Voter ID: {voterInfo?.id}</div>
                        <div style={{ fontSize: '0.85rem', marginTop: 8 }}>
                            {voterInfo?.has_voted ? '⚠️ Already voted' : '✅ Not yet voted'}
                        </div>
                    </div>
                </div>

                {message.text && (
                    <div className={`result-message ${message.type}`} style={{ display: 'block', marginTop: 16 }}>
                        {message.text}
                    </div>
                )}

                <div style={{ display: 'flex', gap: 12, marginTop: 20, flexWrap: 'wrap' }}>
                    <button
                        className="btn btn-success btn-large"
                        style={{ flex: 1 }}
                        onClick={() => setStep('vote')}
                        disabled={voterInfo?.has_voted}
                    >
                        ✅ Yes, this is me — Proceed
                    </button>
                    <button
                        className="btn btn-secondary"
                        onClick={() => {
                            setStep('verify');
                            setVoterInfo(null);
                        }}
                    >
                        ❌ Not me
                    </button>
                </div>
            </div>
        );
    }

    // ============ RENDER: VOTE ============
    if (step === 'vote') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🗳️</span>
                    <h2>Cast Your Vote</h2>
                </div>

                <div className="voter-info">
                    {facePreview && (
                        <img
                            src={facePreview}
                            alt="Voter"
                            style={{ width: 60, height: 60, borderRadius: '50%', objectFit: 'cover', border: '2px solid #3182ce' }}
                        />
                    )}
                    <div>
                        <div><strong>{voterName}</strong></div>
                        <div>Voter ID: {voterId}</div>
                    </div>
                    <span style={{ marginLeft: 'auto' }}>
                        Votes: <strong>{votesUsed}</strong> / {maxVotes}
                    </span>
                    <span className={`status-badge ${electionOpen ? 'status-success' : 'status-error'}`}>
                        {electionOpen ? '✅ Open' : '⛔ Closed'}
                    </span>
                </div>

                {message.text && (
                    <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                        {message.text}
                    </div>
                )}

                <div className="candidates-grid">
                    {candidates.map(candidate => {
                        const isVoted = votedFor.includes(candidate.id);
                        const isDisabled = votesUsed >= maxVotes || !electionOpen || loading || isVoted;
                        return (
                            <div
                                key={candidate.id}
                                className={`candidate-card ${isDisabled ? 'disabled' : ''}`}
                                onClick={() => !isDisabled && castVote(candidate.id)}
                            >
                                <div className="candidate-image">
                                    {candidate.image_url ? (
                                        <img src={candidate.image_url} alt={candidate.name} />
                                    ) : (
                                        <span>👤</span>
                                    )}
                                </div>
                                <div className="candidate-name">{candidate.name}</div>
                                <div className="candidate-role">{candidate.role}</div>
                                {isVoted && <div className="vote-count">✅ Voted</div>}
                            </div>
                        );
                    })}
                </div>

                {votesUsed >= maxVotes && (
                    <div className="result-message success" style={{ display: 'block' }}>
                        🎉 You have used all your votes!
                    </div>
                )}
            </div>
        );
    }

    // ============ RENDER: COMPLETE ============
    return (
        <div className="card animate-in text-center">
            <div className="complete-icon">🎉</div>
            <h2>You Have Voted!</h2>
            <p>Thank you for participating in the election.</p>
            <div className="vote-summary">
                <p>You voted for <strong>{votedFor.length}</strong> candidates</p>
                <p style={{ fontSize: '0.9rem', color: '#718096' }}>
                    Your votes have been recorded securely.
                </p>
            </div>
            <button className="btn btn-primary" onClick={() => window.location.reload()}>
                🔄 Start Over
            </button>
        </div>
    );
}