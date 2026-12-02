// src/api/client.js
const API_BASE = import.meta.env.VITE_API_URL
    ? `${import.meta.env.VITE_API_URL}/api`
    : '/api';

async function fetchJSON(url, options = {}) {
    const response = await fetch(url, options);
    if (response.status === 401) {
        // Auto-logout on expired admin session
        sessionStorage.removeItem('adminSessionToken');
        if (window.location.pathname.startsWith('/admin')) {
            window.location.reload();
        }
        throw new Error('Session expired. Please sign in again.');
    }
    if (!response.ok) {
        let msg = `HTTP ${response.status}`;
        try {
            const data = await response.json();
            msg = data.detail || data.message || msg;
        } catch { msg = response.statusText || msg; }
        throw new Error(msg);
    }
    return response.json();
}

function authHeaders(token) {
    return token ? { 'Authorization': `Bearer ${token}` } : {};
}

export const api = {
    // Admin
    loginAdmin: (creds) => fetchJSON(`${API_BASE}/admin/login`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(creds),
    }),
    verifyAdminSession: (token) => fetchJSON(`${API_BASE}/admin/session`, {
        headers: authHeaders(token),
    }),

    // Settings
    getSettings: () => fetchJSON(`${API_BASE}/settings`),
    setSettings: (data, token) => fetchJSON(`${API_BASE}/admin/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
        body: JSON.stringify(data),
    }),
    getRegistrationSettings: (token) => fetchJSON(`${API_BASE}/admin/registration-settings`, {
        headers: authHeaders(token),
    }),
    setRegistrationSettings: (data, token) => fetchJSON(`${API_BASE}/admin/registration-settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
        body: JSON.stringify(data),
    }),

    // Voters
    registerVoter: (data, token) => fetchJSON(`${API_BASE}/admin/voter`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
        body: JSON.stringify(data),
    }),
    getVoters: (token) => fetchJSON(`${API_BASE}/admin/voters`, { headers: authHeaders(token) }),
    getVoter: (id, token) => fetchJSON(`${API_BASE}/admin/voters/${id}`, { headers: authHeaders(token) }),
    deleteVoter: (id, token) => fetchJSON(`${API_BASE}/admin/voters/${id}`, {
        method: 'DELETE', headers: authHeaders(token),
    }),
    unlockVoter: (id, token) => fetchJSON(`${API_BASE}/admin/voters/${id}/unlock`, {
        method: 'POST', headers: authHeaders(token),
    }),

    // Candidates
    registerCandidate: (data, token) => fetchJSON(`${API_BASE}/admin/candidate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
        body: JSON.stringify(data),
    }),
    getAdminCandidates: (token) => fetchJSON(`${API_BASE}/admin/candidates`, { headers: authHeaders(token) }),
    getCandidates: () => fetchJSON(`${API_BASE}/candidates`),
    deleteCandidate: (id, token) => fetchJSON(`${API_BASE}/admin/candidates/${id}`, {
        method: 'DELETE', headers: authHeaders(token),
    }),

    // Results
    getResults: (token) => fetchJSON(`${API_BASE}/admin/results`, { headers: authHeaders(token) }),

    // Voter flow
    verifyPin: (voter_id, voter_pin) => fetchJSON(`${API_BASE}/auth/verify-pin`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ voter_id, voter_pin }),
    }),
    verifyFace: (pin_token, selfie) => fetchJSON(`${API_BASE}/auth/verify-face`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pin_token, selfie }),
    }),
    castVote: (data) => fetchJSON(`${API_BASE}/auth/vote`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    }),
};