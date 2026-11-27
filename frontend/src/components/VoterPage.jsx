import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { authenticatePlatformPasskey, getPasskeyErrorMessage } from '../api/passkeys';

export default function VoterPage() {
    const [step, setStep] = useState('verify');
    const [voterId, setVoterId] = useState('');
    const [voterPin, setVoterPin] = useState('');
    const [voterInfo, setVoterInfo] = useState(null);
    const [verificationToken, setVerificationToken] = useState('');
    const [candidates, setCandidates] = useState([]);
    const [countdown, setCountdown] = useState(30);
    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState({ text: '', type: '' });
    const [electionOpen, setElectionOpen] = useState(false);
    const [votedCandidate, setVotedCandidate] = useState(null);

    useEffect(() => {
        const loadData = async () => {
            try {
                const [settings, candidateData] = await Promise.all([
                    api.getSettings(),
                    api.getCandidates(),
                ]);
                const start = settings.voting_start ? new Date(settings.voting_start) : null;
                const end = settings.voting_end ? new Date(settings.voting_end) : null;
                const now = new Date();
                setElectionOpen(Boolean(start && end && now >= start && now <= end));
                setCandidates(candidateData);
            } catch (error) {
                setMessage({ text: `Could not load election details: ${error.message}`, type: 'error' });
            }
        };
        loadData();
    }, []);

    useEffect(() => {
        if (step !== 'confirm') return undefined;
        const timer = setInterval(() => {
            setCountdown(seconds => {
                if (seconds <= 1) {
                    clearInterval(timer);
                    setStep('vote');
                    return 0;
                }
                return seconds - 1;
            });
        }, 1000);
        return () => clearInterval(timer);
    }, [step]);

    const verifyVoter = async () => {
        if (!voterId.trim() || !voterPin.trim()) {
            setMessage({ text: 'Enter your voter ID and 6-digit PIN to continue.', type: 'error' });
            return;
        }

        setLoading(true);
        setMessage({ text: '', type: '' });
        try {
            const passkeyOptions = await api.getPasskeyAuthenticationOptions(
                voterId.trim().toUpperCase(),
                voterPin
            );
            const credential = await authenticatePlatformPasskey(passkeyOptions.options);
            const result = await api.verifyVoter({
                voter_id: voterId.trim().toUpperCase(),
                voter_pin: voterPin,
                challenge_id: passkeyOptions.challenge_id,
                credential,
            });
            setVoterInfo(result);
            setVerificationToken(result.verification_token);
            setCountdown(30);
            setStep('confirm');
        } catch (error) {
            setMessage({
                text: getPasskeyErrorMessage(error),
                type: 'error',
            });
        } finally {
            setLoading(false);
        }
    };

    const castVote = async (candidate) => {
        if (!electionOpen) {
            setMessage({ text: 'Voting is currently closed.', type: 'error' });
            return;
        }

        setLoading(true);
        setMessage({ text: '', type: '' });
        try {
            await api.castVote({
                voter_id: voterInfo.voter_id,
                candidate_id: candidate.id,
                verification_token: verificationToken,
            });
            setVotedCandidate(candidate);
            setStep('complete');
        } catch (error) {
            setMessage({ text: error.message || 'Your vote could not be recorded.', type: 'error' });
        } finally {
            setLoading(false);
        }
    };

    const startOver = () => {
        setStep('verify');
        setVoterId('');
        setVoterPin('');
        setVoterInfo(null);
        setVerificationToken('');
        setVotedCandidate(null);
        setMessage({ text: '', type: '' });
    };

    if (step === 'verify') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🔐</span>
                    <h2>Verify Your Identity</h2>
                </div>
                <p className="card-subtitle">
                    Enter your voter ID and PIN, then confirm with the passkey registered for this voter.
                </p>

                <div className="form-group">
                    <label htmlFor="voter-id">Voter ID</label>
                    <input
                        id="voter-id"
                        type="text"
                        autoComplete="username"
                        placeholder="e.g. VOT-0001"
                        value={voterId}
                        onChange={event => setVoterId(event.target.value.toUpperCase())}
                    />
                </div>
                <div className="form-group">
                    <label htmlFor="voter-pin">6-digit PIN</label>
                    <input
                        id="voter-pin"
                        type="password"
                        autoComplete="current-password"
                        maxLength={6}
                        inputMode="numeric"
                        placeholder="Enter your 6-digit PIN"
                        value={voterPin}
                        onChange={event => setVoterPin(event.target.value.replace(/\D/g, ''))}
                    />
                </div>

                <div className="biometric-section">
                    <button
                        className="btn btn-primary btn-large"
                        onClick={verifyVoter}
                        disabled={loading || !voterId.trim() || voterPin.length !== 6}
                    >
                        {loading ? 'Waiting for device verification…' : '🔐 Verify with registered device'}
                    </button>
                    <p className="text-muted">
                        Your device will request its enrolled biometric or screen-lock verification. No face photo is taken while voting.
                    </p>
                </div>

                {message.text && (
                    <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                        {message.text}
                    </div>
                )}
                {!electionOpen && (
                    <div className="result-message error" style={{ display: 'block' }}>
                        Voting is currently closed. Identity verification is still available.
                    </div>
                )}
            </div>
        );
    }

    if (step === 'confirm') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🪪</span>
                    <h2>Identity Verified</h2>
                </div>
                <p className="card-subtitle">
                    Check these details. The ballot will open automatically in {countdown} seconds.
                </p>
                <div className="verified-voter-card">
                    {voterInfo?.face_image && (
                        <img src={voterInfo.face_image} alt="Registered voter" />
                    )}
                    <div className="verified-voter-details">
                        <strong className="verified-voter-name">{voterInfo?.voter_name}</strong>
                        <span>Voter ID: <strong>{voterInfo?.voter_id}</strong></span>
                        <span>PIN: <strong>{voterInfo?.voter_pin}</strong></span>
                        <span className="verified-status">✓ Registered device passkey verified</span>
                    </div>
                </div>
                {message.text && (
                    <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                        {message.text}
                    </div>
                )}
                <div className="card-actions">
                    <button className="btn btn-success" onClick={() => setStep('vote')}>
                        Continue to ballot
                    </button>
                    <button className="btn btn-secondary" onClick={startOver}>
                        This is not me
                    </button>
                </div>
            </div>
        );
    }

    if (step === 'vote') {
        return (
            <div className="card animate-in">
                <div className="card-header">
                    <span className="card-icon">🗳️</span>
                    <h2>Cast Your Vote</h2>
                </div>
                <div className="voter-info">
                    {voterInfo?.face_image && (
                        <img src={voterInfo.face_image} alt="Registered voter" />
                    )}
                    <div>
                        <strong>{voterInfo?.voter_name}</strong>
                        <div>Voter ID: {voterInfo?.voter_id}</div>
                    </div>
                    <span className={`status-badge ${electionOpen ? 'status-success' : 'status-error'}`}>
                        {electionOpen ? 'Election open' : 'Election closed'}
                    </span>
                </div>

                {message.text && (
                    <div className={`result-message ${message.type}`} style={{ display: 'block' }}>
                        {message.text}
                    </div>
                )}
                {candidates.length === 0 ? (
                    <p className="text-muted">No candidates have been registered.</p>
                ) : (
                    <div className="candidates-grid">
                        {candidates.map(candidate => (
                            <button
                                type="button"
                                key={candidate.id}
                                className={`candidate-card ${!electionOpen || loading ? 'disabled' : ''}`}
                                onClick={() => castVote(candidate)}
                                disabled={!electionOpen || loading}
                            >
                                <span className="candidate-image">
                                    {candidate.image_url
                                        ? <img src={candidate.image_url} alt="" />
                                        : <span aria-hidden="true">👤</span>}
                                </span>
                                <span className="candidate-name">{candidate.name}</span>
                                <span className="candidate-role">{candidate.role}</span>
                                <span className="candidate-vote-action">Select this candidate</span>
                            </button>
                        ))}
                    </div>
                )}
                <p className="text-muted">You may cast one vote. Your choice cannot be changed after submission.</p>
            </div>
        );
    }

    return (
        <div className="card animate-in text-center">
            <div className="complete-icon">🎉</div>
            <h2>Your vote has been recorded</h2>
            <p>Thank you for participating in the election.</p>
            {votedCandidate && (
                <p className="vote-confirmation">
                    Your selection for <strong>{votedCandidate.name}</strong> was submitted.
                </p>
            )}
            <p className="vote-summary">Your vote is recorded securely. You cannot vote again.</p>
            <button className="btn btn-primary" onClick={startOver}>
                Return to start
            </button>
        </div>
    );
}
