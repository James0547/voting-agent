// src/App.jsx
import React from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import './App.css';
import Navbar from './components/Navbar';
import VoterPage from './components/VoterPage';
import AdminPage from './components/AdminPage';

function App() {
    return (
        <BrowserRouter>
            <div className="app">
                <Navbar />
                <main className="container">
                    <Routes>
                        <Route path="/" element={<VoterPage />} />
                        <Route path="/admin" element={<AdminPage />} />
                    </Routes>
                </main>
                <footer className="footer">
                    <p>© 2026 School Voting System — Secure. Transparent. Reliable.</p>
                </footer>
            </div>
        </BrowserRouter>
    );
}

export default App;