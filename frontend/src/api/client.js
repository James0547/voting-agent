// src/api/client.js
const API_BASE = import.meta.env.VITE_API_URL
    ? `${import.meta.env.VITE_API_URL}/api`
    : '/api';

async function fetchJSON(url, options = {}) {
    const response = await fetch(url, options);
    if (!response.ok) {
        let errorMessage = `HTTP ${response.status}`;
        try {
            const data = await response.json();
            errorMessage = data.detail || data.message || errorMessage;
        } catch {
            errorMessage = response.statusText || errorMessage;
        }
        throw new Error(errorMessage);
    }
    return response.json();
}

export const api = {
    getSettings: () => fetchJSON(`${API_BASE}/settings`),
    setSettings: (data) => fetchJSON(`${API_BASE}/admin/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }),
    registerVoter: (data) => fetchJSON(`${API_BASE}/admin/voter`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }),
    getVoterPasskeyOptions: (name) => fetchJSON(`${API_BASE}/admin/voter/passkey-options`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name })
    }),
    getVoters: () => fetchJSON(`${API_BASE}/admin/voters`),
    getVoter: (id, adminPassword) => fetchJSON(`${API_BASE}/admin/voters/${id}`, {
        headers: { 'X-Admin-Password': adminPassword }
    }),
    registerCandidate: (data) => fetchJSON(`${API_BASE}/admin/candidate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }),
    getCandidates: () => fetchJSON(`${API_BASE}/admin/candidates`),
    deleteCandidate: (id) => fetchJSON(`${API_BASE}/admin/candidates/${id}`, {
        method: 'DELETE'
    }),
    getPasskeyAuthenticationOptions: (voter_id, voter_pin) => fetchJSON(`${API_BASE}/auth/passkey-options`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ voter_id, voter_pin })
    }),
    verifyVoter: (data) => fetchJSON(`${API_BASE}/auth/verify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }),
    castVote: (data) => fetchJSON(`${API_BASE}/auth/vote`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }),
    getResults: () => fetchJSON(`${API_BASE}/admin/results`),
    getAuditLogs: () => fetchJSON(`${API_BASE}/admin/audit`),
};