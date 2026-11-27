// src/components/AdminPage.jsx
import React, { useState, useEffect } from 'react';
import { api } from '../api/client';
import ResultsTable from './ResultsTable';
import CameraCapture from './CameraCapture';

export default function AdminPage() {
    const [activeTab, setActiveTab] = useState('voters');
    const [voters, setVoters] = useState([]);
    const [candidates, setCandidates] = useState([]);
    const [results, setResults] = useState([]);
    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState({ text: '', type: '' });

    // Voter form
    const [voterName, setVoterName] = useState('');
    const [faceImage, setFaceImage] = useState(null);
    const [facePreview, setFacePreview] = useState(null);
    const [showVoterCamera, setShowVoterCamera] = useState(false);

    // Candidate form
    const [candidateName, setCandidateName] = useState('');
    const [candidateRole, setCandidateRole] = useState('');
    const [candidateImage, setCandidateImage] = useState(null);
    const [candidatePreview, setCandidatePreview] = useState(null);

    // Timer form
    const [timerStart, setTimerStart] = useState('');
    const [timerEnd, setTimerEnd] = useState('');

    useEffect(() => {
        loadVoters();
        loadCandidates();
        loadResults();
        loadSettings();
    }, []);

    const loadVoters = async () => {
        try {
            const data = await api.getVoters();
            setVoters(Array.isArray(data) ? data : []);
        } catch (err) {
            console.error('Load voters error:', err);
            setVoters([]);
        }
    };

    const loadCandidates = async () => {
        try {
            const data = await api.getCandidates();
            setCandidates(Array.isArray(data) ? data : []);
        } catch (err) {
            console.error('Load candidates error:', err);
            setCandidates([]);
        }
    };

    const loadResults = async () => {
        try {
            const data = await api.getResults();
            setResults(data.results || []);
        } catch (err) {
            console.error('Load results error:', err);
            setResults([]);
        }
    };

    const loadSettings = async () => {
        try {
            const data = await api.getSettings();
            if (data.voting_start) setTimerStart(data.voting_start.slice(0, 16));
            if (data.voting_end) setTimerEnd(data.voting_end.slice(0, 16));
        } catch (err) {
            console.error('Load settings error:', err);
        }
    };

    const showMessage = (text, type = 'success') => {
        setMessage({ text, type });
        setTimeout(() => setMessage({ text: '', type: '' }), 6000);
    };

    // ===== Voter camera capture =====
    const handleVoterCameraCapture = (dataUrl) => {
        setFaceImage(dataUrl);
        setFacePreview(dataUrl);
        setShowVoterCamera(false);
        showMessage('✅ Face captured!', 'success');
    };

    const removeVoterPhoto = () => {
        setFaceImage(null);
        setFacePreview(null);
        setShowVoterCamera(false);
    };

    // ===== Register Voter (with camera + generated fingerprint key) =====
    const registerVoter = async () => {
        if (!voterName.trim()) {
            showMessage('Please enter a voter name.', 'error');
            return;
        }
        if (!faceImage) {
            showMessage('Please capture the voter face.', 'error');
            return;
        }

        setLoading(true);
        try {
            // Generate ECDSA keypair (the "fingerprint" credential)
            let publicKeyPem = null;
            if (window.crypto?.subtle) {
                const keyPair = await window.crypto.subtle.generateKey(
                    { name: 'ECDSA', namedCurve: 'P-256' },
                    true,
                    ['sign', 'verify']
                );
                const spki = await window.crypto.subtle.exportKey('spki', keyPair.publicKey);
                const b64 = btoa(String.fromCharCode(...new Uint8Array(spki)));
                publicKeyPem = `-----BEGIN PUBLIC KEY-----\n${b64.match(/.{1,64}/g).join('\n')}\n-----END PUBLIC KEY-----`;
            }

            const result = await api.registerVoter({
                name: voterName.trim(),
                face_image: faceImage,
                public_key: publicKeyPem
            });

            showMessage(
                `✅ Voter "${voterName}" registered! ID: ${result.voter_id} | PIN: ${result.voter_pin}`,
                'success'
            );
            setVoterName('');
            setFaceImage(null);
            setFacePreview(null);
            await loadVoters();
        } catch (err) {
            showMessage(`❌ ${err.message || 'Registration failed'}`, 'error');
        }
        setLoading(false);
    };

    // ===== Candidate image upload (file — kept as-is) =====
    const handleCandidateImageUpload = () => {
        const fileInput = document.createElement('input');
        fileInput.type = 'file';
        fileInput.accept = 'image/*';
        fileInput.onchange = (e) => {
            const file = e.target.files[0];
            if (!file) return;
            if (file.size > 5 * 1024 * 1024) {
                showMessage('❌ Image too large. Maximum 5MB.', 'error');
                return;
            }
            const reader = new FileReader();
            reader.onload = (event) => {
                setCandidateImage(event.target.result);
                setCandidatePreview(event.target.result);
                showMessage('✅ Candidate image uploaded!', 'success');
            };
            reader.readAsDataURL(file);
        };
        fileInput.click();
    };

    const removeCandidateImage = () => {
        setCandidateImage(null);
        setCandidatePreview(null);
    };

    // ===== Register Candidate =====
    const registerCandidate = async () => {
        if (!candidateName.trim()) {
            showMessage('Please enter a candidate name.', 'error');
            return;
        }
        if (!candidateRole.trim()) {
            showMessage('Please enter a role/position.', 'error');
            return;
        }

        setLoading(true);
        try {
            await api.registerCandidate({
                name: candidateName.trim(),
                role: candidateRole.trim(),
                image: candidateImage || ''
            });
            showMessage(`✅ Candidate "${candidateName}" added for "${candidateRole}"!`, 'success');
            setCandidateName('');
            setCandidateRole('');
            setCandidateImage(null);
            setCandidatePreview(null);
            await loadCandidates();
        } catch (err) {
            showMessage(`❌ ${err.message || 'Failed to add candidate'}`, 'error');
        }
        setLoading(false);
    };

    // ===== Set Timer =====
    const setTimer = async () => {
        if (!timerStart || !timerEnd) {
            showMessage('Please select both start and end times.', 'error');
            return;
        }
        setLoading(true);
        try {
            await api.setSettings({ start: timerStart, end: timerEnd });
            showMessage('✅ Election timer set successfully!', 'success');
        } catch (err) {
            showMessage(`❌ ${err.message || 'Failed to set timer'}`, 'error');
        }
        setLoading(false);
    };

    // ===== Refresh Results =====
    const refreshResults = async () => {
        setLoading(true);
        try {
            await loadResults();
            showMessage('✅ Results refreshed!', 'success');
        } catch {
            showMessage('❌ Failed to fetch results', 'error');
        }
        setLoading(false);
    };

    return (
        <div>
            {/* Admin Tabs */}
            <div className="admin-tabs">
                <button
                    className={`tab-btn ${activeTab === 'voters' ? 'active' : ''}`}
                    onClick={() => setActiveTab('voters')}
                >
                    👤 Voters ({voters.length})
                </button>
                <button
                    className={`tab-btn ${activeTab === 'candidates' ? 'active' : ''}`}
                    onClick={() => setActiveTab('candidates')}
                >
                    🏆 Candidates ({candidates.length})
                </button>
                <button
                    className={`tab-btn ${activeTab === 'timer' ? 'active' : ''}`}
                    onClick={() => setActiveTab('timer')}
                >
                    ⏰ Timer
                </button>
                <button
                    className={`tab-btn ${activeTab === 'results' ? 'active' : ''}`}
                    onClick={() => setActiveTab('results')}
                >
                    📊 Results
                </button>
            </div>

            {/* Message */}
            {message.text && (
                <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                    {message.text}
                </div>
            )}

            {/* ===== TAB: VOTERS ===== */}
            {activeTab === 'voters' && (
                <>
                    <div className="card">
                        <div className="card-header">
                            <span className="card-icon">👤</span>
                            <h2>Register New Voter</h2>
                        </div>
                        <div className="form-row">
                            <div className="form-group">
                                <label htmlFor="voter-name">Full Name</label>
                                <input
                                    id="voter-name"
                                    type="text"
                                    placeholder="Enter full name"
                                    value={voterName}
                                    onChange={(e) => setVoterName(e.target.value)}
                                    disabled={loading}
                                />
                            </div>

                            <div className="form-group">
                                <label>Face Capture (Camera Required)</label>
                                <div className="face-capture-area">
                                    {!showVoterCamera && !facePreview && (
                                        <button
                                            className="btn btn-secondary"
                                            onClick={() => setShowVoterCamera(true)}
                                            disabled={loading}
                                        >
                                            📷 Open Camera
                                        </button>
                                    )}
                                    {showVoterCamera && (
                                        <CameraCapture
                                            onCapture={handleVoterCameraCapture}
                                            loading={loading}
                                        />
                                    )}
                                    {facePreview && !showVoterCamera && (
                                        <div style={{ textAlign: 'center' }}>
                                            <div className="face-preview">
                                                <img src={facePreview} alt="Face preview" />
                                            </div>
                                            <button
                                                className="btn btn-secondary"
                                                onClick={removeVoterPhoto}
                                                style={{ marginTop: '8px', fontSize: '0.8rem', padding: '4px 12px' }}
                                            >
                                                🔄 Retake
                                            </button>
                                        </div>
                                    )}
                                    {!facePreview && !showVoterCamera && (
                                        <p className="text-muted" style={{ fontSize: '0.85rem', marginTop: '8px' }}>
                                            Capture a clear photo of the voter's face
                                        </p>
                                    )}
                                </div>
                            </div>
                        </div>

                        <button
                            className="btn btn-success"
                            onClick={registerVoter}
                            disabled={loading || !facePreview || !voterName.trim()}
                        >
                            {loading ? '⏳ Registering...' : '✅ Register Voter'}
                        </button>
                    </div>

                    <div className="card">
                        <h3>Registered Voters ({voters.length})</h3>
                        <div className="data-list">
                            {voters.length === 0 ? (
                                <p className="text-muted">No voters registered yet.</p>
                            ) : (
                                voters.map(v => (
                                    <div key={v.id} className="data-item">
                                        <span className="name">{v.name}</span>
                                        <span className="meta">
                                            ID: {v.id} {v.has_voted && '✅ Voted'}
                                            {v.fingerprint_enrolled && ' 🔐'}
                                            {v.has_pin && ' 🔑'}
                                        </span>
                                    </div>
                                ))
                            )}
                        </div>
                    </div>
                </>
            )}

            {/* ===== TAB: CANDIDATES ===== */}
            {activeTab === 'candidates' && (
                <>
                    <div className="card">
                        <div className="card-header">
                            <span className="card-icon">🏆</span>
                            <h2>Register Candidate</h2>
                        </div>
                        <div className="form-row">
                            <div className="form-group">
                                <label htmlFor="candidate-name">Candidate Name</label>
                                <input
                                    id="candidate-name"
                                    type="text"
                                    placeholder="Enter full name"
                                    value={candidateName}
                                    onChange={(e) => setCandidateName(e.target.value)}
                                    disabled={loading}
                                />
                            </div>
                            <div className="form-group">
                                <label htmlFor="candidate-role">Role / Position</label>
                                <input
                                    id="candidate-role"
                                    type="text"
                                    placeholder="e.g. President"
                                    value={candidateRole}
                                    onChange={(e) => setCandidateRole(e.target.value)}
                                    disabled={loading}
                                />
                            </div>
                        </div>

                        <div className="form-group">
                            <label>Candidate Image (Optional)</label>
                            <div className="face-capture-area">
                                {candidatePreview && (
                                    <div className="face-preview">
                                        <img src={candidatePreview} alt="Candidate preview" />
                                        <button
                                            className="btn btn-secondary"
                                            onClick={removeCandidateImage}
                                            style={{ marginTop: '8px', fontSize: '0.8rem', padding: '4px 12px' }}
                                        >
                                            ❌ Remove
                                        </button>
                                    </div>
                                )}
                                <div className="face-controls">
                                    <button
                                        className="btn btn-secondary"
                                        onClick={handleCandidateImageUpload}
                                        disabled={loading}
                                    >
                                        📤 Upload Image
                                    </button>
                                    <span style={{ fontSize: '0.8rem', color: '#718096', marginLeft: '8px' }}>
                                        (JPG, PNG - Max 5MB)
                                    </span>
                                </div>
                                {!candidatePreview && (
                                    <p className="text-muted" style={{ fontSize: '0.85rem', marginTop: '8px' }}>
                                        Upload a photo for the candidate (optional)
                                    </p>
                                )}
                            </div>
                        </div>

                        <button
                            className="btn btn-success"
                            onClick={registerCandidate}
                            disabled={loading || !candidateName.trim() || !candidateRole.trim()}
                        >
                            {loading ? '⏳ Adding...' : '➕ Add Candidate'}
                        </button>
                    </div>

                    <div className="card">
                        <h3>Candidates ({candidates.length})</h3>
                        <div className="data-list">
                            {candidates.length === 0 ? (
                                <p className="text-muted">No candidates registered yet.</p>
                            ) : (
                                candidates.map(c => (
                                    <div key={c.id} className="data-item">
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                            {c.image_url && (
                                                <img
                                                    src={c.image_url}
                                                    alt={c.name}
                                                    style={{
                                                        width: '40px',
                                                        height: '40px',
                                                        borderRadius: '50%',
                                                        objectFit: 'cover',
                                                        background: '#e2e8f0'
                                                    }}
                                                />
                                            )}
                                            <span className="name">{c.name}</span>
                                        </div>
                                        <span className="meta">{c.role}</span>
                                    </div>
                                ))
                            )}
                        </div>
                    </div>
                </>
            )}

            {/* ===== TAB: TIMER ===== */}
            {activeTab === 'timer' && (
                <div className="card">
                    <div className="card-header">
                        <span className="card-icon">⏰</span>
                        <h2>Set Election Timer</h2>
                    </div>
                    <p className="card-subtitle">
                        Set the start and end time for the election. Voting will only be allowed during this period.
                    </p>
                    <div className="form-row">
                        <div className="form-group">
                            <label htmlFor="timer-start">Start Date &amp; Time</label>
                            <input
                                id="timer-start"
                                type="datetime-local"
                                value={timerStart}
                                onChange={(e) => setTimerStart(e.target.value)}
                                disabled={loading}
                            />
                        </div>
                        <div className="form-group">
                            <label htmlFor="timer-end">End Date &amp; Time</label>
                            <input
                                id="timer-end"
                                type="datetime-local"
                                value={timerEnd}
                                onChange={(e) => setTimerEnd(e.target.value)}
                                disabled={loading}
                            />
                        </div>
                    </div>
                    <button
                        className="btn btn-success"
                        onClick={setTimer}
                        disabled={loading || !timerStart || !timerEnd}
                    >
                        {loading ? '⏳ Setting...' : '✅ Set Election Timer'}
                    </button>
                </div>
            )}

            {/* ===== TAB: RESULTS ===== */}
            {activeTab === 'results' && (
                <div className="card">
                    <div className="card-header">
                        <span className="card-icon">📊</span>
                        <h2>Election Results</h2>
                    </div>
                    <div className="card-actions">
                        <button
                            className="btn btn-secondary"
                            onClick={refreshResults}
                            disabled={loading}
                        >
                            {loading ? '⏳ Loading...' : '🔄 Refresh Results'}
                        </button>
                    </div>

                    <ResultsTable
                        results={results}
                        totalBallots={results.reduce((sum, r) => sum + r.votes, 0)}
                    />
                </div>
            )}
        </div>
    );
}