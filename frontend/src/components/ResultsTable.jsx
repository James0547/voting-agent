// src/components/ResultsTable.jsx
import React from 'react';

export default function ResultsTable({ results, totalBallots }) {
    if (!results || results.length === 0) {
        return (
            <div className="text-muted" style={{ padding: '2rem', textAlign: 'center' }}>
                <span style={{ fontSize: '3rem', display: 'block' }}>📭</span>
                <p>No results available yet</p>
                <p style={{ fontSize: '0.85rem', color: '#a0aec0' }}>Votes will appear here once cast</p>
            </div>
        );
    }

    // Find winner (highest votes)
    const maxVotes = Math.max(...results.map(r => r.votes));
    const winners = results.filter(r => r.votes === maxVotes);

    return (
        <div>
            {/* Winner Announcement */}
            {maxVotes > 0 && (
                <div className="winner-announcement">
                    <h3>🏆 Winner{winners.length > 1 ? 's' : ''}</h3>
                    {winners.map((w, i) => (
                        <div key={i} className="winner-name">
                            {w.candidate} ({w.role}) - {w.votes} votes
                        </div>
                    ))}
                    {winners.length === 1 && (
                        <p style={{ color: '#38a169', fontWeight: '500' }}>
                            Congratulations to the winner!
                        </p>
                    )}
                </div>
            )}

            {/* Results Table */}
            <table className="results-table">
                <thead>
                    <tr>
                        <th>#</th>
                        <th>Candidate</th>
                        <th>Role</th>
                        <th style={{ textAlign: 'right' }}>Votes</th>
                        <th style={{ textAlign: 'right' }}>Percentage</th>
                        <th style={{ textAlign: 'center' }}>Status</th>
                    </tr>
                </thead>
                <tbody>
                    {results.map((r, i) => {
                        const isWinner = r.votes === maxVotes && maxVotes > 0;
                        return (
                            <tr key={i} className={isWinner ? 'winner-row' : ''}>
                                <td>{i + 1}</td>
                                <td>
                                    <strong>{r.candidate}</strong>
                                    {isWinner && <span className="crown"> 👑</span>}
                                </td>
                                <td>{r.role}</td>
                                <td style={{ textAlign: 'right', fontWeight: '600' }}>
                                    {r.votes}
                                </td>
                                <td style={{ textAlign: 'right' }}>
                                    <span className="percentage-badge">
                                        {r.percentage}%
                                    </span>
                                </td>
                                <td style={{ textAlign: 'center' }}>
                                    {isWinner ? (
                                        <span style={{ color: '#38a169', fontWeight: 'bold' }}>✅ Winner</span>
                                    ) : (
                                        <span style={{ color: '#718096' }}>—</span>
                                    )}
                                </td>
                            </tr>
                        );
                    })}
                </tbody>
                <tfoot>
                    <tr style={{ background: '#f7fafc', fontWeight: '600' }}>
                        <td colSpan="3" style={{ padding: '0.75rem 1rem' }}>
                            Total Ballots Cast
                        </td>
                        <td style={{ textAlign: 'right', padding: '0.75rem 1rem' }}>
                            {totalBallots || results.reduce((sum, r) => sum + r.votes, 0)}
                        </td>
                        <td colSpan="2" style={{ padding: '0.75rem 1rem' }}>
                            100%
                        </td>
                    </tr>
                </tfoot>
            </table>

            {/* Progress Bars */}
            <div style={{ marginTop: '1.5rem' }}>
                <h4 style={{ marginBottom: '0.5rem', fontSize: '0.9rem', color: '#4a5568' }}>
                    Vote Distribution
                </h4>
                {results.map((r, i) => {
                    const percentage = r.percentage || 0;
                    return (
                        <div key={i} style={{ marginBottom: '0.5rem' }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85rem' }}>
                                <span>{r.candidate}</span>
                                <span>{percentage}%</span>
                            </div>
                            <div style={{
                                width: '100%',
                                height: '8px',
                                background: '#edf2f7',
                                borderRadius: '4px',
                                overflow: 'hidden'
                            }}>
                                <div style={{
                                    width: `${percentage}%`,
                                    height: '100%',
                                    background: percentage === Math.max(...results.map(r => r.percentage || 0)) && percentage > 0
                                        ? 'linear-gradient(90deg, #38a169, #48bb78)'
                                        : 'linear-gradient(90deg, #3182ce, #63b3ed)',
                                    borderRadius: '4px',
                                    transition: 'width 0.5s ease'
                                }} />
                            </div>
                        </div>
                    );
                })}
            </div>

            {/* Print Button */}
            <button 
                className="btn btn-secondary mt-2"
                onClick={() => window.print()}
                style={{ marginTop: '1.5rem' }}
            >
                🖨️ Print Results / Export PDF
            </button>
        </div>
    );
}