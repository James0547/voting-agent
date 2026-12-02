// src/components/VoterPage.jsx
import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import CameraCapture from './CameraCapture';

export default function VoterPage() {
    const [step, setStep] = useState('pin'); // pin → face → vote → complete
    const [voterId, setVoterId] = useState('');
    const [voterPin, setVoterPin] = useState('');
    const [pinToken, setPinToken] = useState('');
    const [votingToken, setVotingToken] = useState('');
    const [voterInfo, setVoterInfo] = useState(null);
    const [candidates, setCandidates] = useState([]);
    const [showCamera, setShowCamera] = useState(false);
    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState({ text: '', type: '' });
    const [electionOpen, setElectionOpen] = useState(false);

    useEffect(() => {
        (async () => {
            try {
                const [settings, cs] = await Promise.all([api.getSettings(), api.getCandidates()]);
                const now = new Date();
                setElectionOpen(Boolean(
                    settings.voting_start && settings.voting_end
                    && now >= new Date(settings.voting_start)
                    && now <= new Date(settings.voting_end)
                ));
                setCandidates(cs);
            } catch (err) {
                setMessage({ text: err.message, type: 'error' });
            }
        })();
    }, []);

    const submitPin = async () => {
        if (!voterId.trim() || !voterPin.trim()) {
            setMessage({ text: 'Enter both Voter ID and PIN.', type: 'error' });
            return;
        }
        setLoading(true);
        try {
            const r = await api.verifyPin(voterId.trim().toUpperCase(), voterPin);
            setPinToken(r.pin_token);
            setStep('face');
            setMessage({ text: r.message, type: 'success' });
        } catch (err) {
            setMessage({ text: err.message, type: 'error' });
        } finally { setLoading(false); }
    };

    const submitSelfie = async (dataUrl) => {
        setShowCamera(false);
        setLoading(true);
        try {
            const r = await api.verifyFace(pinToken, dataUrl);
            setVotingToken(r.voting_token);
            setVoterInfo({ id: r.voter_id, name: r.voter_name });
            setStep('vote');
            setMessage({ text: r.message, type: 'success' });
        } catch (err) {
            setMessage({ text: err.message, type: 'error' });
            setStep('pin'); // must restart
            setPinToken('');
        } finally { setLoading(false); }
    };

    const vote = async (candidate) => {
        if (!electionOpen) { setMessage({ text: 'Voting is closed.', type: 'error' }); return; }
        setLoading(true);
        try {
            await api.castVote({
                voter_id: voterInfo.id,
                candidate_id: candidate.id,
                voting_token: votingToken,
            });
            setStep('complete');
        } catch (err) {
            setMessage({ text: err.message, type: 'error' });
        } finally { setLoading(false); }
    };

    if (step === 'pin') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🔐</span>
                    <h2>Step 1 — Voter ID &amp; PIN</h2>
                </div>
                <div className="form-group">
                    <label>Voter ID</label>
                    <input value={voterId} onChange={e => setVoterId(e.target.value.toUpperCase())}
                           placeholder="VOT-0001" />
                </div>
                <div className="form-group">
                    <label>6-digit PIN</label>
                    <input type="password" inputMode="numeric" maxLength={6}
                           value={voterPin} onChange={e => setVoterPin(e.target.value.replace(/\D/g, ''))}
                           placeholder="••••••" />
                </div>
                {message.text && <div className={`result-message ${message.type}`} style={{ display: 'block' }}>{message.text}</div>}
                <button className="btn btn-primary btn-large" onClick={submitPin}
                        disabled={loading || !voterId.trim() || voterPin.length !== 6}>
                    {loading ? 'Checking…' : 'Continue'}
                </button>
            </div>
        );
    }

    if (step === 'face') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">📷</span>
                    <h2>Step 2 — Verify Your Face</h2>
                </div>
                <p className="card-subtitle">Look straight at the camera in good lighting.</p>
                {!showCamera ? (
                    <button className="btn btn-secondary btn-large" style={{ width: '100%' }}
                            onClick={() => setShowCamera(true)} disabled={loading}>
                        📷 Open Camera
                    </button>
                ) : (
                    <CameraCapture onCapture={submitSelfie} loading={loading} />
                )}
                {message.text && <div className={`result-message ${message.type}`} style={{ display: 'block' }}>{message.text}</div>}
            </div>
        );
    }

    if (step === 'vote') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🗳️</span>
                    <h2>Step 3 — Cast Your Vote</h2>
                </div>
                <div className="voter-info">
                    <div>
                        <strong>{voterInfo?.name}</strong>
                        <div>ID: {voterInfo?.id}</div>
                    </div>
                    <span className={`status-badge ${electionOpen ? 'status-success' : 'status-error'}`}>
                        {electionOpen ? 'Election open' : 'Election closed'}
                    </span>
                </div>
                {message.text && <div className={`result-message ${message.type}`} style={{ display: 'block' }}>{message.text}</div>}
                {candidates.length === 0 ? (
                    <p className="text-muted">No candidates registered.</p>
                ) : (
                    <div className="candidates-grid">
                        {candidates.map(c => (
                            <button key={c.id} className={`candidate-card ${!electionOpen || loading ? 'disabled' : ''}`}
                                    onClick={() => vote(c)} disabled={!electionOpen || loading}>
                                <span className="candidate-image">
                                    {c.image_url ? <img src={c.image_url} alt="" /> : <span>👤</span>}
                                </span>
                                <span className="candidate-name">{c.name}</span>
                                <span className="candidate-role">{c.role}</span>
                            </button>
                        ))}
                    </div>
                )}
            </div>
        );
    }

    return (
        <div className="card animate-in text-center">
            <div className="complete-icon">🎉</div>
            <h2>Vote Recorded</h2>
            <p>Thank you for voting.</p>
            <button className="btn btn-primary" onClick={() => window.location.reload()}>Start Over</button>
        </div>
    );
}