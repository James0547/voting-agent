// src/components/Navbar.jsx
import React from 'react';
import { Link, useLocation } from 'react-router-dom';

export default function Navbar() {
    const location = useLocation();
    const isActive = (path) => location.pathname === path;

    return (
        <nav className="navbar">
            <div className="nav-container">
                <div className="nav-brand">
                    <img 
                        src="/vt.png" 
                        alt="Voting System Logo" 
                        className="brand-logo"
                        onError={(e) => {
                            // If logo fails to load, show emoji fallback
                            e.target.style.display = 'none';
                            const fallback = e.target.nextSibling;
                            if (fallback) fallback.style.display = 'inline';
                        }}
                    />
                    <span className="brand-icon" style={{ display: 'none' }}>🏫</span>
                    <span className="brand-text">School Voting</span>
                </div>
                <div className="nav-links">
                    <Link to="/" className={`nav-link ${isActive('/') ? 'active' : ''}`}>
                        🗳️ Vote Now
                    </Link>
                    <Link to="/admin" className={`nav-link ${isActive('/admin') ? 'active' : ''}`}>
                        ⚙️ Admin Panel
                    </Link>
                </div>
            </div>
        </nav>
    );
}