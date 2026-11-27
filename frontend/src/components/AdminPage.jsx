// src/components/AdminPage.jsx
import React, { useState, useEffect } from 'react';
import { api } from '../api/client';
import { createPlatformPasskey, getPasskeyErrorMessage } from '../api/passkeys';
import ResultsTable from './ResultsTable';
import CameraCapture from './CameraCapture';

function asUtcDate(value) {
    if (!value) return '';
    const hasTimezone = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value);
    return new Date(hasTimezone ? value : `${value}Z`);
}

function toLocalDateTime(value) {
    const date = asUtcDate(value);
    if (Number.isNaN(date.getTime())) return '';
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    return date.toISOString().slice(0, 16);
}

function dateTimeToIso(value) {
    return new Date(value).toISOString();
}

export default function AdminPage() {
    const [activeTab, setActiveTab] = useState('voters');
    const [voters, setVoters] = useState([]);
    const [candidates, setCandidates] = useState([]);
    const [results, setResults] = useState([]);
    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState({ text: '', type: '' });
    const [expandedVoterId, setExpandedVoterId] = useState(null);
    const [voterDetails, setVoterDetails] = useState(null);
    const [adminToken, setAdminToken] = useState(null);
    const [adminUsername, setAdminUsername] = useState('adminvote');
    const [adminPassword, setAdminPassword] = useState('');
    const [isAdminAuthenticated, setIsAdminAuthenticated] = useState(false);
    const [checkingAdminSession, setCheckingAdminSession] = useState(true);
    const [registrationSettings, setRegistrationSettings] = useState(null);
    const [currentTime, setCurrentTime] = useState(Date.now());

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
    const [voterRegistrationEnd, setVoterRegistrationEnd] = useState('');
    const [candidateRegistrationEnd, setCandidateRegistrationEnd] = useState('');

    const voterRegistrationOpen = Boolean(
        registrationSettings?.voter_registration_end
        && new Date(registrationSettings.voter_registration_end).getTime() > currentTime
    );
    const candidateRegistrationOpen = Boolean(
        registrationSettings?.candidate_registration_end
        && new Date(registrationSettings.candidate_registration_end).getTime() > currentTime
    );

    useEffect(() => {
        const interval = setInterval(() => setCurrentTime(Date.now()), 30000);
        return () => clearInterval(interval);
    }, []);

    useEffect(() => {
        const storedToken = sessionStorage.getItem('adminSessionToken');
        if (!storedToken) {
            setCheckingAdminSession(false);
            return;
        }
        api.verifyAdminSession(storedToken)
            .then(() => {
                setAdminToken(storedToken);
                setIsAdminAuthenticated(true);
            })
            .catch(() => sessionStorage.removeItem('adminSessionToken'))
            .finally(() => setCheckingAdminSession(false));
    }, []);

    useEffect(() => {
        if (!isAdminAuthenticated) return;
        loadVoters();
        loadCandidates();
        loadResults();
        loadSettings();
        loadRegistrationSettings();
    }, [isAdminAuthenticated]);

    const loadVoters = async () => {
        try {
            const data = await api.getVoters(adminToken);
            setVoters(Array.isArray(data) ? data : []);
        } catch (err) {
            console.error('Load voters error:', err);
            setVoters([]);
        }
    };

    const loadCandidates = async () => {
        try {
            const data = await api.getAdminCandidates(adminToken);
            setCandidates(Array.isArray(data) ? data : []);
        } catch (err) {
            console.error('Load candidates error:', err);
            setCandidates([]);
        }
    };

    const loadResults = async () => {
        try {
            const data = await api.getResults(adminToken);
            setResults(data.results || []);
        } catch (err) {
            console.error('Load results error:', err);
            setResults([]);
        }
    };

    const loadSettings = async () => {
        try {
            const data = await api.getSettings();
            if (data.voting_start) setTimerStart(toLocalDateTime(data.voting_start));
            if (data.voting_end) setTimerEnd(toLocalDateTime(data.voting_end));
        } catch (err) {
            console.error('Load settings error:', err);
        }
    };

    const loadRegistrationSettings = async () => {
        try {
            const data = await api.getRegistrationSettings(adminToken);
            setRegistrationSettings(data);
            setVoterRegistrationEnd(toLocalDateTime(data.voter_registration_end));
            setCandidateRegistrationEnd(toLocalDateTime(data.candidate_registration_end));
        } catch (err) {
            console.error('Load registration settings error:', err);
        }
    };

    const showMessage = (text, type = 'success') => {
        setMessage({ text, type });
        setTimeout(() => setMessage({ text: '', type: '' }), 6000);
    };

    const loginAdmin = async (event) => {
        event.preventDefault();
        setLoading(true);
        setMessage({ text: '', type: '' });
        try {
            const session = await api.loginAdmin({
                username: adminUsername.trim(),
                password: adminPassword,
            });
            sessionStorage.setItem('adminSessionToken', session.token);
            setAdminToken(session.token);
            setIsAdminAuthenticated(true);
            setAdminPassword('');
        } catch (error) {
            setMessage({ text: error.message || 'Admin sign-in failed.', type: 'error' });
        } finally {
            setLoading(false);
        }
    };

    const logoutAdmin = () => {
        sessionStorage.removeItem('adminSessionToken');
        setAdminToken(null);
        setIsAdminAuthenticated(false);
        setExpandedVoterId(null);
        setVoterDetails(null);
        setVoters([]);
        setCandidates([]);
        setResults([]);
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

    // ===== Register Voter and enroll a device passkey =====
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
            const passkeyOptions = await api.getVoterPasskeyOptions(voterName.trim(), adminToken);
            const passkeyResponse = await createPlatformPasskey(passkeyOptions.options);

            const result = await api.registerVoter({
                name: voterName.trim(),
                face_image: faceImage,
                registration_id: passkeyOptions.registration_id,
                passkey_response: passkeyResponse,
            }, adminToken);

            showMessage(
                `Voter ${result.status}. ID: ${result.voter_id} | PIN: ${result.voter_pin}. Keep these credentials private.`,
                'success'
            );
            setVoterName('');
            setFaceImage(null);
            setFacePreview(null);
            await loadVoters();
        } catch (err) {
            showMessage(`❌ ${getPasskeyErrorMessage(err)}`, 'error');
        }
        setLoading(false);
    };

    const toggleVoterDetails = async (voterId) => {
        if (expandedVoterId === voterId) {
            setExpandedVoterId(null);
            setVoterDetails(null);
            return;
        }
        try {
            const details = await api.getVoter(voterId, adminToken);
            setVoterDetails(details);
            setExpandedVoterId(voterId);
        } catch (err) {
            showMessage(`Unable to load voter credentials: ${err.message}`, 'error');
        }
    };

    const deleteVoter = async (voter) => {
        if (!voterRegistrationOpen || voter.has_voted) return;
        if (!window.confirm(`Delete voter ${voter.name} (${voter.id}) and their registration details?`)) return;
        setLoading(true);
        try {
            await api.deleteVoter(voter.id, adminToken);
            setExpandedVoterId(null);
            setVoterDetails(null);
            await loadVoters();
            showMessage(`Voter ${voter.name} was deleted.`, 'success');
        } catch (error) {
            showMessage(error.message || 'Could not delete voter.', 'error');
        } finally {
            setLoading(false);
        }
    };

    const deleteCandidate = async (candidate) => {
        if (!candidateRegistrationOpen || candidate.has_votes) return;
        if (!window.confirm(`Delete candidate ${candidate.name} (${candidate.role})?`)) return;
        setLoading(true);
        try {
            await api.deleteCandidate(candidate.id, adminToken);
            await loadCandidates();
            showMessage(`Candidate ${candidate.name} was deleted.`, 'success');
        } catch (error) {
            showMessage(error.message || 'Could not delete candidate.', 'error');
        } finally {
            setLoading(false);
        }
    };

    const printVoterNames = () => {
        const clearPrintMode = () => document.body.classList.remove('voter-roster-printing');
        document.body.classList.add('voter-roster-printing');
        window.addEventListener('afterprint', clearPrintMode, { once: true });
        window.print();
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
            }, adminToken);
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
            await api.setSettings({
                start: dateTimeToIso(timerStart),
                end: dateTimeToIso(timerEnd),
            }, adminToken);
            showMessage('✅ Election timer set successfully!', 'success');
            await loadSettings();
            await loadRegistrationSettings();
        } catch (err) {
            showMessage(`❌ ${err.message || 'Failed to set timer'}`, 'error');
        }
        setLoading(false);
    };

    const saveRegistrationDeadlines = async () => {
        if (!voterRegistrationEnd || !candidateRegistrationEnd) {
            showMessage('Set both registration closing dates and times.', 'error');
            return;
        }
        setLoading(true);
        try {
            await api.setRegistrationSettings({
                voter_registration_end: dateTimeToIso(voterRegistrationEnd),
                candidate_registration_end: dateTimeToIso(candidateRegistrationEnd),
            }, adminToken);
            await loadRegistrationSettings();
            showMessage('Registration deadlines saved.', 'success');
        } catch (error) {
            showMessage(error.message || 'Could not save registration deadlines.', 'error');
        } finally {
            setLoading(false);
        }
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

    if (checkingAdminSession) {
        return <div className="card">Checking administrator session…</div>;
    }

    if (!isAdminAuthenticated) {
        return (
            <div className="card animate-in admin-login-card">
                <div className="card-header">
                    <span className="card-icon">🔐</span>
                    <h2>Administrator Sign In</h2>
                </div>
                <p className="card-subtitle">
                    Sign in to manage voters, candidates, election settings, and voter credentials.
                </p>
                <form onSubmit={loginAdmin}>
                    <div className="form-group">
                        <label htmlFor="admin-username">Username</label>
                        <input
                            id="admin-username"
                            type="text"
                            autoComplete="username"
                            value={adminUsername}
                            onChange={event => setAdminUsername(event.target.value)}
                            required
                        />
                    </div>
                    <div className="form-group">
                        <label htmlFor="admin-login-password">Password</label>
                        <input
                            id="admin-login-password"
                            type="password"
                            autoComplete="current-password"
                            value={adminPassword}
                            onChange={event => setAdminPassword(event.target.value)}
                            required
                        />
                    </div>
                    {message.text && (
                        <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                            {message.text}
                        </div>
                    )}
                    <button className="btn btn-primary" type="submit" disabled={loading}>
                        {loading ? 'Signing in…' : 'Sign in'}
                    </button>
                </form>
            </div>
        );
    }

    return (
        <div>
            <div className="admin-summary">
                <div className="summary-card">
                    <span>Total registered voters</span>
                    <strong>{voters.length}</strong>
                </div>
                <div className="summary-card">
                    <span>Registered candidates</span>
                    <strong>{candidates.length}</strong>
                </div>
                <button className="btn btn-secondary admin-logout" onClick={logoutAdmin}>
                    Sign out
                </button>
            </div>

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
                                <label>Face Capture (Required)</label>
                                <div className="face-capture-area">
                                    {!showVoterCamera && !facePreview && (
                                        <button
                                            className="btn btn-secondary"
                                            onClick={() => setShowVoterCamera(true)}
                                            disabled={loading || !voterRegistrationOpen}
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
                        <p className="card-subtitle">
                            During registration, the voter must complete the device passkey prompt. The device may use a fingerprint, face unlock, or its configured screen lock.
                        </p>
                        <p className={`registration-status ${voterRegistrationOpen ? 'open' : 'closed'}`}>
                            {voterRegistrationOpen
                                ? `Voter registration closes ${asUtcDate(registrationSettings.voter_registration_end).toLocaleString()}.`
                                : 'Voter registration is closed. Set a future deadline in the Timer tab.'}
                        </p>

                        <button
                            className="btn btn-success"
                            onClick={registerVoter}
                            disabled={loading || !voterRegistrationOpen || !facePreview || !voterName.trim()}
                        >
                            {loading ? '⏳ Registering...' : voterRegistrationOpen ? '✅ Register Voter' : 'Registration Closed'}
                        </button>
                    </div>

                    <div className="card">
                        <div className="roster-heading">
                            <h3>Registered Voters ({voters.length})</h3>
                            <button
                                className="btn btn-secondary"
                                onClick={printVoterNames}
                                disabled={voters.length === 0}
                            >
                                🖨️ Print voter names / Save as PDF
                            </button>
                        </div>
                        <div className="data-list">
                            {voters.length === 0 ? (
                                <p className="text-muted">No voters registered yet.</p>
                            ) : (
                                voters.map(v => (
                                    <div key={v.id} className="data-item">
                                        <div>
                                            <span className="name">{v.name}</span>
                                            {expandedVoterId === v.id && voterDetails && (
                                                <div className="voter-credentials">
                                                    <span>Voter ID: <strong>{voterDetails.id}</strong></span>
                                                    <span>PIN: <strong>{voterDetails.voter_pin}</strong></span>
                                                    <span>{voterDetails.has_voted ? 'Already voted' : 'Not yet voted'}</span>
                                                    <span>{voterDetails.fingerprint_enrolled ? 'Device passkey enrolled' : 'No device passkey'}</span>
                                                </div>
                                            )}
                                        </div>
                                        <div className="record-actions">
                                            <button
                                                className="btn btn-secondary credential-toggle"
                                                onClick={() => toggleVoterDetails(v.id)}
                                                aria-expanded={expandedVoterId === v.id}
                                            >
                                                {expandedVoterId === v.id ? 'Hide credentials' : 'View ID & PIN'}
                                            </button>
                                            <button
                                                className="btn btn-danger credential-toggle"
                                                onClick={() => deleteVoter(v)}
                                                disabled={loading || !voterRegistrationOpen || v.has_voted}
                                                title={v.has_voted ? 'Voters with recorded votes cannot be deleted' : ''}
                                            >
                                                Delete
                                            </button>
                                        </div>
                                    </div>
                                ))
                            )}
                        </div>
                    </div>
                    <div className="voter-print-sheet" aria-hidden="true">
                        {voters.map(v => <div key={v.id}>{v.name}</div>)}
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
                                        disabled={loading || !candidateRegistrationOpen}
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
                            disabled={loading || !candidateRegistrationOpen || !candidateName.trim() || !candidateRole.trim()}
                        >
                            {loading ? '⏳ Adding...' : candidateRegistrationOpen ? '➕ Add Candidate' : 'Registration Closed'}
                        </button>
                        <p className={`registration-status ${candidateRegistrationOpen ? 'open' : 'closed'}`}>
                            {candidateRegistrationOpen
                                ? `Candidate registration closes ${asUtcDate(registrationSettings.candidate_registration_end).toLocaleString()}.`
                                : 'Candidate registration is closed. Set a future deadline in the Timer tab.'}
                        </p>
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
                                        <div className="record-actions">
                                            <span className="meta">{c.role}</span>
                                            <button
                                                className="btn btn-danger credential-toggle"
                                                onClick={() => deleteCandidate(c)}
                                                disabled={loading || !candidateRegistrationOpen || c.has_votes}
                                                title={c.has_votes ? 'Candidates with recorded votes cannot be deleted' : ''}
                                            >
                                                Delete
                                            </button>
                                        </div>
                                    </div>
                                ))
                            )}
                        </div>
                    </div>
                </>
            )}

            {/* ===== TAB: TIMER ===== */}
            {activeTab === 'timer' && (
                <>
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

                    <div className="card">
                        <div className="card-header">
                            <span className="card-icon">🗓️</span>
                            <h2>Registration Deadlines</h2>
                        </div>
                        <p className="card-subtitle">
                            Set separate closing dates for voter and candidate registration. Registration and manual deletion lock when each deadline passes.
                        </p>
                        <div className="form-row">
                            <div className="form-group">
                                <label htmlFor="voter-registration-end">Voter registration closes</label>
                                <input
                                    id="voter-registration-end"
                                    type="datetime-local"
                                    value={voterRegistrationEnd}
                                    onChange={(e) => setVoterRegistrationEnd(e.target.value)}
                                    disabled={loading || Boolean(registrationSettings?.voter_registration_end && !voterRegistrationOpen)}
                                />
                            </div>
                            <div className="form-group">
                                <label htmlFor="candidate-registration-end">Candidate registration closes</label>
                                <input
                                    id="candidate-registration-end"
                                    type="datetime-local"
                                    value={candidateRegistrationEnd}
                                    onChange={(e) => setCandidateRegistrationEnd(e.target.value)}
                                    disabled={loading || Boolean(registrationSettings?.candidate_registration_end && !candidateRegistrationOpen)}
                                />
                            </div>
                        </div>
                        <button
                            className="btn btn-success"
                            onClick={saveRegistrationDeadlines}
                            disabled={loading || !voterRegistrationEnd || !candidateRegistrationEnd
                                || Boolean(
                                    registrationSettings?.voter_registration_end && !voterRegistrationOpen
                                    && registrationSettings?.candidate_registration_end && !candidateRegistrationOpen
                                )}
                        >
                            {loading ? '⏳ Saving...' : 'Save registration deadlines'}
                        </button>
                        <p className="registration-retention-note">
                            Voter and candidate registrations are automatically removed 14 days after the election ends. Vote and audit records are retained.
                            {registrationSettings?.cleanup_at && (
                                <> Scheduled for {asUtcDate(registrationSettings.cleanup_at).toLocaleString()}.</>
                            )}
                            {registrationSettings?.cleanup_completed_at && ' Registration cleanup has completed.'}
                        </p>
                    </div>
                </>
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