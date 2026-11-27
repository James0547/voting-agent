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

function authenticatedOptions(token, options = {}) {
    return {
        ...options,
        headers: {
            ...options.headers,
            Authorization: `Bearer ${token}`,
        },
    };
}

export const api = {
    getSettings: () => fetchJSON(`${API_BASE}/settings`),
    loginAdmin: (data) => fetchJSON(`${API_BASE}/admin/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }),
    verifyAdminSession: (token) => fetchJSON(
        `${API_BASE}/admin/session`,
        authenticatedOptions(token)
    ),
    setSettings: (data, token) => fetchJSON(`${API_BASE}/admin/settings`, authenticatedOptions(token, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })),
    registerVoter: (data, token) => fetchJSON(`${API_BASE}/admin/voter`, authenticatedOptions(token, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })),
    getVoterPasskeyOptions: (name, token) => fetchJSON(`${API_BASE}/admin/voter/passkey-options`, authenticatedOptions(token, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name })
    })),
    getVoters: (token) => fetchJSON(`${API_BASE}/admin/voters`, authenticatedOptions(token)),
    getVoter: (id, token) => fetchJSON(
        `${API_BASE}/admin/voters/${id}`,
        authenticatedOptions(token)
    ),
    deleteVoter: (id, token) => fetchJSON(
        `${API_BASE}/admin/voters/${id}`,
        authenticatedOptions(token, { method: 'DELETE' })
    ),
    registerCandidate: (data, token) => fetchJSON(`${API_BASE}/admin/candidate`, authenticatedOptions(token, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })),
    getCandidates: () => fetchJSON(`${API_BASE}/candidates`),
    getAdminCandidates: (token) => fetchJSON(
        `${API_BASE}/admin/candidates`,
        authenticatedOptions(token)
    ),
    getRegistrationSettings: (token) => fetchJSON(
        `${API_BASE}/admin/registration-settings`,
        authenticatedOptions(token)
    ),
    setRegistrationSettings: (data, token) => fetchJSON(
        `${API_BASE}/admin/registration-settings`,
        authenticatedOptions(token, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        })
    ),
    deleteCandidate: (id, token) => fetchJSON(`${API_BASE}/admin/candidates/${id}`, authenticatedOptions(token, {
        method: 'DELETE'
    })),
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
    getResults: (token) => fetchJSON(`${API_BASE}/admin/results`, authenticatedOptions(token)),
    getAuditLogs: (token) => fetchJSON(`${API_BASE}/admin/audit`, authenticatedOptions(token)),
};